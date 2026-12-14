"""Reject late responses, unrelated geometry, and stale constraints in a new design."""

import os
from time import perf_counter

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts.station_cases import URL, digest, emit, samples


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_from_empty_with_delayed_file(workbench):
    page, base, shots, btn, snap, _ = workbench
    page.set_default_timeout(90000)
    parts = samples()
    page.goto(base + "/?practice=1&records=")
    expect(btn("从 STEP 新建")).to_be_enabled(timeout=90000)
    btn("从 STEP 新建").click()
    page.locator("#st-brief").fill("测 L4，左端定位")
    page.evaluate("""()=>{
      const call=window.fetch
      let first=true
      window.fetch=async (url,options)=>{
        if(!url.endsWith('/records/files/plan')) return call(url,options)
        if(!first){window.actual=options.body; return call(url,options)}
        first=false
        const reply=await call(url,{...options,signal:undefined})
        await new Promise(res=>window.releaseFirst=res)
        window.didReturn=true
        return reply
      }
    }""")

    def load(key):
        page.locator('input[type="file"]').set_input_files(
            {"name": "shaft.step", "mimeType": "application/octet-stream", "buffer": parts[key]}
        )

    load("D")
    page.wait_for_function("()=>!!window.releaseFirst")
    expect(page.get_by_role("status")).to_contain_text("核对测线", timeout=30000)
    with page.expect_request("**/records/files/plan") as signal:
        started = perf_counter()
        load("C")
    sent = perf_counter()
    assert "shaft.step" not in signal.value.headers["x-cad-placement"]
    assert (
        bytes(
            page.evaluate("async()=>Array.from(new Uint8Array(await window.actual.arrayBuffer()))")
        )
        == parts["C"]
    )
    expect(btn("采纳为首版")).to_be_enabled(timeout=90000)
    shown = perf_counter()
    page.evaluate("()=>window.releaseFirst()")
    page.wait_for_function("()=>window.didReturn")
    page.evaluate(
        "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(0))))"
    )
    expect(page.locator(".wc-scroll")).to_contain_text(digest(parts["C"])[:12])
    expect(page.locator(".st-decision")).to_contain_text("17.425 mm")
    expect(btn("测量段 L4")).to_have_attribute("aria-pressed", "true")
    snap("delayed")
    btn("测量段 L2").click()
    assert not btn("采纳为首版").count()
    btn("试算工位").click()
    expect(page.get_by_role("alert")).to_contain_text("冲突", timeout=90000)
    snap("conflict")
    btn("撤销试改").click()
    expect(btn("采纳为首版")).to_be_enabled()

    def wrong(response):
        body = response.fetch(timeout=120000).json()
        body["placed"]["placement"]["center"][1] = 3.25
        response.fulfill(json=body)

    page.route("**/records/files/plan", wrong)
    page.get_by_label("锁定外伸").fill("17.3")
    btn("试算工位").click()
    expect(page.get_by_role("alert")).to_contain_text("不一致", timeout=90000)
    assert not btn("采纳为首版").count()
    snap("mismatch")
    page.unroute("**/records/files/plan")
    btn("放弃试算").click()
    expect(page.locator("#st-brief")).to_have_value("")
    load("short")
    expect(page.locator(".st-decision")).to_contain_text("放不下", timeout=90000)
    assert not btn("采纳为首版").count()
    snap("short")
    load("clash")
    expect(page.locator(".st-decision")).to_contain_text("台肩", timeout=90000)
    assert not btn("采纳为首版").count()
    snap("shoulder")
    btn("工位方案").click()
    expect(btn("新建检测工位")).to_be_enabled(timeout=90000)
    assert page.request.get(base + URL).json()["items"] == []
    emit(
        shots,
        "delay.json",
        {
            "selectToRequest": round(sent - started, 4),
            "requestToVisible": round(shown - sent, 4),
            "deferred": digest(parts["D"]),
            "retained": digest(parts["C"]),
            "records": 0,
        },
    )


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_geometry_first_then_pick_end(workbench):
    """Start by dropping a file with an empty brief. Pin the actual opposite face after a proposal."""
    page, base, shots, btn, snap, _ = workbench
    page.set_default_timeout(90000)
    page.goto(base + "/?practice=1&records=")
    btn("新建检测工位").click()
    area = btn("选择本机 STEP")
    source = samples()["C"]

    def drop(times):
        area.evaluate(
            """(node, [bytes, count])=>{
          const data=new DataTransfer()
          for (let i=0;i<count;i++)
            data.items.add(new File([new Uint8Array(bytes)], "blank"+i+".stp"))
          node.dispatchEvent(new DragEvent("drop",{dataTransfer:data,bubbles:true,cancelable:true}))
        }""",
            [list(source), times],
        )

    drop(2)
    expect(page.get_by_role("alert")).to_contain_text("一次选择一个")
    drop(1)
    expect(btn("测量段 L2")).to_be_enabled(timeout=90000)
    expect(btn("试算工位")).to_be_disabled()
    expect(page.locator("#st-brief")).to_have_value("")
    page.wait_for_timeout(450)
    page.mouse.click(450, 334)
    expect(btn("测量段 L2")).to_have_attribute("aria-pressed", "true")

    def compute():
        with page.expect_response("**/records/files/plan") as response:
            btn("试算工位").click()
        result = response.value
        assert result.ok
        expect(btn("采纳为首版")).to_be_enabled(timeout=90000)
        return result.json()["report"]

    proposal = compute()
    assert proposal["requirements"] == {"land": "L2"}
    assert proposal["chosen"]["end"]["name"] == "F5" and proposal["chosen"]["slack"] == 2.55
    snap("free-end")
    btn("初始位置").click()
    page.wait_for_timeout(450)
    page.mouse.click(342, 395)
    expect(page.get_by_label("定位侧")).to_have_value("left")
    assert not btn("采纳为首版").count()
    forced = compute()
    assert forced["requirements"] == {"land": "L2", "side": "left"}
    assert forced["chosen"]["end"]["name"] == "F1" and forced["chosen"]["slack"] == 2.3
    snap("pin-left")
    btn("撤销试改").click()
    expect(page.locator(".st-decision")).to_contain_text("右端定位")
    expect(page.get_by_label("定位侧")).to_have_value("")
    btn("采纳为首版").click()
    btn("返回试算").click()
    btn("放弃试算").click()
    expect(area).to_be_enabled()
    assert page.request.get(base + URL).json()["items"] == []
    emit(shots, "faces.json", {"before": proposal, "pinned": forced, "records": 0})
