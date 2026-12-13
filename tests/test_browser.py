"""Full browser acceptance checks on isolated, disposable storage, never on the user's database."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from threading import Thread

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dev import find_cli, isolated, unused_port
from server.api import UI, create_app


def usable_space(page):
    # Conservative area. Count every overlay's bounding rectangle, including
    # transparent parts and any overlap between two leaders, against the view.
    return page.evaluate("""() => {
      const canvas = document.querySelector('.model-view canvas').getBoundingClientRect()
      const overlays = document.querySelectorAll(
        '.compass,.view-tools,.view-control,.zoom-control,.leader svg,.leader span,.prompt-area,.preview-badge,.hover-hint'
      )
      let visible = canvas.width * canvas.height
      for (const el of overlays) {
        const rect = el.getBoundingClientRect()
        const w = Math.max(0,Math.min(rect.right,canvas.right)-Math.max(rect.left,canvas.left))
        const h = Math.max(0,Math.min(rect.bottom,canvas.bottom)-Math.max(rect.top,canvas.top))
        visible -= w*h
      }
      return visible/(innerWidth*innerHeight)
    }""")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1",
    reason="Set CAD_BROWSER_TEST=1 after building the frontend",
)
def test_fixture_journey(tmp_path, monkeypatch):
    assert (UI / "index.html").is_file()
    find_cli()
    monkeypatch.delenv("CAD_ENABLE_DEEPSEEK", raising=False)
    port = unused_port()
    base = f"http://127.0.0.1:{port}"
    shots = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path / "screenshots"))
    shots.mkdir(parents=True, exist_ok=True)
    with isolated(tmp_path / "db", temporary=True) as settings:
        app = create_app(settings)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
        )
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.25)
        assert server.started
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
                page = browser.new_page(viewport={"width": 1600, "height": 960})
                page.set_default_timeout(30000)
                page_errors = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                def btn(name):
                    return page.get_by_role("button", name=name, exact=True)

                def screenshot(name):
                    page.wait_for_timeout(200)
                    page.screenshot(path=str(shots / f"{name}.png"))

                def revision(n):
                    expect(page.locator(".version")).to_have_text(f"V{n:02d}", timeout=25000)

                def thickness(n):
                    expect(page.get_by_label("底板厚度", exact=True)).to_have_value(
                        str(n), timeout=25000
                    )

                def manual(n):
                    page.locator("#base-size").fill(str(n))
                    btn("试算").click()
                    btn("采用修改").wait_for()
                    thickness(n)

                page.goto(base)
                revision(1)
                thickness(6)
                expect(page.locator(".model-view canvas")).to_be_visible()
                screenshot("baseline")
                btn("通孔 1").click()
                page.get_by_label("设计指令", exact=True).fill("加厚到 8 mm")
                btn("发送设计指令").click()
                expect(page.locator(".notice")).to_contain_text("请选安装面")
                revision(1)
                btn("正对安装面查看").click()
                # The camera shortcut selects the datum itself. Clear that selection
                # before clicking so a missed ray cannot look like a successful hit.
                btn("通孔 1").click()
                expect(page.locator(".part-heading small")).to_contain_text("通孔 1")
                canvas = page.locator(".model-view canvas")
                page.wait_for_timeout(300)
                canvas.click()
                expect(page.locator(".part-heading small")).to_contain_text("安装面")
                btn("复位到轴测视图 (0)").click()
                page.get_by_label("设计指令", exact=True).fill("加厚到 8 mm，安装面和两通孔不动")
                with page.expect_request("**/preview") as submitted:
                    btn("发送设计指令").click()
                picked = submitted.value.post_data_json
                assert picked["face"] == "mount" and isinstance(picked["face_index"], int)
                btn("采用修改").wait_for()
                print("Verified preview")
                revision(1)
                thickness(8)
                screenshot("proposal")
                btn("原版 V01").click()
                expect(btn("采用修改")).to_be_disabled()
                btn("候选").click()
                # Lose the HTTP acknowledgment after the service has already
                # committed. The second click must replay the same operation.
                page.evaluate("""() => {
                  const real=window.fetch.bind(window)
                  window.fetch=async (url,options)=>{
                    if(!String(url).endsWith('/commit')) return real(url,options)
                    window.fetch=real
                    const reply=await real(url,options)
                    if(reply.status===200)throw new TypeError('simulated dropped acknowledgment')
                    return reply
                  }
                }""")
                btn("采用修改").click()
                btn("原操作重试").click()
                revision(2)
                page.reload()
                revision(2)
                thickness(8)
                page.set_viewport_size({"width": 1366, "height": 768})
                for size in [7, 9]:
                    manual(size)
                    btn("取消").click()
                    thickness(8)
                    revision(2)
                print("Verified branches")
                btn("导出").click()
                with page.expect_download() as download:
                    page.get_by_role("link", name="可编辑原件 .sc").click()
                assert download.value.suggested_filename == "bracket-single-v02.sc"
                assert Path(download.value.path()).stat().st_size > 10000
                download.value.save_as(shots / "bracket-8.sc")
                btn("导出").click()
                with page.expect_download() as step:
                    page.locator('a[href$="design.step"]').click()
                step.value.save_as(shots / "bracket-8.step")
                assert (shots / "bracket-8.step").read_bytes().startswith(b"ISO-10303-21;")
                btn("导出").click()
                with page.expect_download() as handoff:
                    page.get_by_role("link", name="工程交接包 .zip").click()
                handoff.value.save_as(shots / "bracket-v02-handoff.zip")
                from scripts.verify_handoff import verify

                assert verify(shots / "bracket-v02-handoff.zip", [8])["revision"] == 2
                btn("撤销上次采用").click()
                btn("确认恢复").click()
                revision(3)
                thickness(6)
                # Hold a real HTTP reply even after local cancellation. Epoch checks in
                # the component must still protect the operator's newer manual edit.
                page.evaluate("""() => {
                  const real = window.fetch.bind(window)
                  window.fetch = async (url,options) => {
                    if (!String(url).endsWith('/preview')) return real(url,options)
                    const response = await real(url,{...options,signal:undefined})
                    const data = await response.text()
                    if (response.status!==200) throw Error('bad test preview')
                    await new Promise(done=>{window.deliverOld=done})
                    window.fetch=real
                    window.delivered=true
                    return new Response(data,{status:200})
                  }
                }""")
                btn("正对安装面查看").click()
                page.get_by_label("设计指令", exact=True).fill("加厚到 8 mm，安装面和两通孔不动")
                btn("发送设计指令").click()
                page.wait_for_function("typeof window.deliverOld==='function'")
                with page.expect_response("**/interrupt") as interruption:
                    page.locator("#base-size").fill("7")
                assert interruption.value.status == 204
                page.evaluate("window.deliverOld()")
                page.wait_for_function("window.delivered")
                page.wait_for_timeout(200)
                thickness(7)
                revision(3)
                expect(btn("采用修改")).to_have_count(0)
                btn("试算").click()
                btn("采用修改").wait_for()
                thickness(7)
                btn("取消").click()
                thickness(6)
                btn("L 形安装支架").click()
                btn("双支架装配").click()
                revision(1)
                btn("正对安装面查看").click()
                btn("复位到轴测视图 (0)").click()
                page.get_by_label("设计指令", exact=True).fill(
                    "只把右侧支架底板加厚到 9 mm，安装面和两通孔不动"
                )
                btn("发送设计指令").click()
                btn("采用修改").wait_for()
                thickness(9)
                screenshot("pair")
                btn("采用修改").click()
                revision(2)
                page.reload()
                revision(2)
                thickness(9)
                page.get_by_label("设计指令", exact=True).fill("右支架能拆出来吗？")
                btn("发送设计指令").click()
                expect(page.locator(".notice")).to_contain_text("合成邻件交叠 540 mm³")
                expect(btn("采用修改")).to_have_count(0)
                page.locator(".inspector .segmented").get_by_role("button", name="左支架").click()
                thickness(6)
                page.get_by_role("link", name="检查右支架拆出路径").click()
                expect(page.get_by_text("当前路径存在干涉")).to_be_visible()
                expect(page.locator(".position-facts")).to_contain_text("间隙 12.00 mm")
                btn("查看干涉位置").click()
                expect(page.locator(".position-facts")).to_contain_text("交叠 540.00 mm³")
                screenshot("withdrawal")
                btn("64 mm").click()
                expect(page.locator(".position-facts")).to_contain_text("间隙 16.00 mm")
                btn("孔内圆销").click()
                expect(page.locator(".pin-note")).to_contain_text("包围盒相交，实体分离")
                expect(page.locator(".position-facts")).to_contain_text("间隙 1.00 mm")
                screenshot("pin")
                btn("中途横挡").click()
                expect(page.get_by_text("当前路径存在干涉")).to_be_visible()
                page.get_by_role("link", name="返回双支架装配").click()
                revision(2)
                thickness(9)
                page.goto(base + "/?cpu#bracket")
                revision(3)
                expect(page.locator("footer")).to_contain_text("CPU 显示")
                screenshot("cpu")
                btn("L 形安装支架").click()
                page.get_by_role("link", name="两规格检测工位").click()
                expect(page.locator(".judgment")).to_contain_text("两种规格均满足截面条件")
                btn("变更 ±0.032").click()
                expect(page.locator(".judgment")).to_contain_text("Ø32 需复核")
                expect(page.locator(".judgment")).to_contain_text("41.52 mm")
                expect(page.locator(".band.fail")).to_contain_text("60.100224")
                screenshot("station")
                btn("锁定共角").click()
                expect(page.locator(".judgment")).to_contain_text("没有满足两规格的共角方案")
                page.locator(".band").first.click()
                expect(page.locator(".analysis h2").last).to_contain_text("Ø20 支承座")
                page.get_by_role("link", name="返回三维工作台").click()
                revision(3)
                thickness(6)
                expect(page.locator("footer")).to_contain_text("CPU 显示")
                viewport_report = {}
                for width, height in [(1366, 768), (1920, 1080)]:
                    page.set_viewport_size({"width": width, "height": height})
                    page.reload()
                    revision(3)
                    page.mouse.move(6, 6)
                    page.wait_for_timeout(400)
                    expanded = usable_space(page)
                    btn("收起设计面板").click()
                    page.wait_for_timeout(400)
                    collapsed = usable_space(page)
                    viewport_report[str(width)] = [expanded, collapsed]
                (shots / "viewport.json").write_text(json.dumps(viewport_report), encoding="ascii")
                for expanded, collapsed in viewport_report.values():
                    assert expanded >= 0.60 and collapsed >= 0.78, viewport_report
                page.set_viewport_size({"width": 390, "height": 844})
                page.reload()
                revision(3)
                assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
                screenshot("narrow")
                assert not page_errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
