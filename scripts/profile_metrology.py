"""Exercise the two head rays, extreme poses and locked editions in Chromium."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import metrology_cases as h
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    with httpx.Client(base_url=base, headers=h.HEADERS, trust_env=False, timeout=300) as client:
        parent, mount, mech, review = h.upstream(client, "common" if cpu else "mixed")
    url = (
        base
        + "/?practice=1&records=&batches="
        + review["ref"]["id"]
        + "&mechanism="
        + mech["ref"]["id"]
        + "&mount="
        + mount["ref"]["id"]
        + "&hold="
        + parent["ref"]["id"]
        + ("&cpu" if cpu else "")
    )
    p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    p.set_default_timeout(240000)
    expect.set_options(timeout=240000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    stamps = {}
    clicks = {}
    saved = []
    p.add_init_script(
        "window.addEventListener('click',e=>{if(e.isTrusted)sessionStorage.rangeClicks=String(Number(sessionStorage.rangeClicks||0)+1)})"
    )

    def b(name):
        return p.get_by_role("button", name=name, exact=True)

    def field(name):
        return p.get_by_label(name, exact=True)

    panel = field("量程试算")

    def ready():
        expect(panel).to_have_attribute("aria-busy", "false")

    def mark(name):
        stamps[name] = round(perf_counter() - start, 4)
        clicks[name] = p.evaluate("Number(sessionStorage.rangeClicks||0)")
        print(name, stamps[name], clicks[name], flush=True)

    def shot(name):
        p.wait_for_timeout(220)
        p.screenshot(path=out / (name + ".png"))
        bad = p.evaluate("""()=>[document.documentElement,...document.querySelectorAll(
        '.mt-shell header,.wc-scroll,.wc-panel,.mr-strip,.mr-scale,.mr-form,.mr-cells,.mr-select,.mr-quick,.mt-shell footer'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)
        labels_outside = p.evaluate("""()=>[...document.querySelectorAll('.mr-cut text')].filter(t=>{
            const b=t.getBBox(),v=t.ownerSVGElement.viewBox.baseVal
            return b.x<v.x||b.y<v.y||b.x+b.width>v.width||b.y+b.height>v.height
        }).map(t=>t.textContent)""")
        assert not labels_outside, (name, labels_outside)

    def commit(index):
        b("保存量程版").click()
        field("量程交接说明").fill("测头固定，第 " + str(index) + " 版需量测组复核量程和重复性。")
        with p.expect_response("**/api/practice/metrology/save") as reply:
            b("确认保存").click()
        assert reply.value.ok
        saved.append(reply.value.json()["record"])
        expect(b("下载量程包")).to_be_enabled()
        assert parse_qs(urlparse(p.url).query)["meter"] == [saved[-1]["ref"]["id"]]
        mark("commit" + str(index))

    def download(name):
        with p.expect_download(timeout=220000) as artifact:
            b("下载量程包").click()
        path = out / (name + ".zip")
        artifact.value.save_as(path)
        assert h.digest(path.read_bytes()) == saved[0 if name == "first" else 1]["sha256"]
        ready()

    p.goto(url)
    expect(b("量程评审")).to_be_enabled()
    shot("before")
    start = perf_counter()
    b("量程评审").click()
    expect(b("保存量程版")).to_be_enabled()
    mark("open")
    expect(p.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    expect(p.locator(".pr-probe polyline")).to_have_count(2)
    shot("initial")
    commit(1)
    tests = {}

    def trial(name, line, kind, direct=False):
        with p.expect_response("**/api/practice/metrology/preview") as reply:
            if direct:
                b("复算两批").click()
            elif line in ("按两批反求量程", "试名义量程", "只平移量程", "恢复上游条件"):
                b(line).click()
            else:
                field("试算意图").fill(line)
                b("执行试算").click()
        assert reply.value.ok
        res = reply.value.json()
        assert res["advice"]["kind"] == kind
        tests[name] = {"intent": line, "advice": res["advice"], "proof": res["preview"]}
        ready()
        expect(p.locator(".ba-status")).to_contain_text(res["advice"]["reply"])
        mark(name)

    trial("nominal", "试名义量程", "nominal")
    expect(panel).to_contain_text("Ø20 · P01 远端不足")
    expect(panel).to_contain_text("名义 12.461317，覆盖")
    b("总装").click()
    shot("installed")
    b("测线").click()
    field("测线三维装配，方向键旋转，按 0 复位").press("ArrowRight")
    b("名义").click()
    expect(p.locator(".mr-strip")).to_contain_text("12.461317")
    shot("nominal")
    b("最远").click()
    b("截面").click()
    expect(p.locator(".mr-strip")).to_contain_text("12.644014")
    shot("far")
    b("P02").click()
    expect(p.locator(".mr-cut")).to_contain_text("Y = 2 mm")
    b("核对 Ø32 P02").click()
    b("最近").click()
    expect(p.locator(".mr-strip")).to_contain_text("6.114494")
    shot("near")
    trial("shift", "只平移量程", "translate")
    expect(panel).to_contain_text("Ø32 · P02 近端不足")
    shot("shift")
    trial("restore", "恢复上游条件", "inherited")
    expect(b("下载量程包")).to_be_enabled()
    trial("one", "P01 远端改到 12.5 mm", "window")
    expect(field("P01 远端")).to_have_value("12.5")
    shot("one")
    trial("move", "测头前移 5 mm", "guard")
    shot("guard")
    trial("ambiguous", "改到12.5", "clarify")
    trial("sign", "直接放行", "guard")
    trial("height", "大轴交线总偏差 ±32 μm", "root")
    expect(panel).to_contain_text("Ø32 轴心高度越界")
    b("测线").click()
    shot("height")
    b("撤销试改").click()
    expect(b("下载量程包")).to_be_enabled()
    mark("undo")
    field("P01 远端").fill("")
    expect(b("复算两批")).to_be_disabled()
    expect(b("保存量程版")).to_be_disabled()
    shot("invalid")
    field("P01 远端").fill("12.644014")
    field("P02 远端").fill("12.645")
    trial("edge", "", "edit", True)
    expect(panel).to_contain_text("Ø20 · P01 远端临界")
    shot("edge")
    trial("range", "按两批反求量程", "plan")
    expect(panel).to_contain_text("两批距离均覆盖")
    shot("range")
    trial("reserve", "两批各留 0.2 mm", "plan")
    expect(field("P02 近端")).to_have_value("5.914")
    expect(field("P01 远端")).to_have_value("12.845")
    shot("reserve")
    for width in (320, 390, 820):
        p.set_viewport_size({"width": width, "height": 844})
        b("核对 Ø20 P02").click()
        b("截面").click()
        p.evaluate("window.scrollTo(0,0)")
        shot("width-" + str(width))
        panel.evaluate("n=>n.scrollIntoView({block:'start'})")
        shot("panel-" + str(width))
    p.set_viewport_size({"width": 1440, "height": 900})
    b("测线").click()
    commit(2)
    p.reload()
    expect(b("上一量程版")).to_be_enabled()
    expect(field("两端预留")).to_have_value("0.2")
    mark("reopened")
    shot("reopened")
    download("second")
    b("上一量程版").click()
    expect(b("最新量程版 2")).to_be_enabled()
    expect(field("P01 近端")).to_be_disabled()
    shot("history")
    download("first")
    b("最新量程版 2").click()
    expect(b("上一量程版")).to_be_enabled()
    b("返回保持版").click()
    expect(b("下载保持包")).to_be_enabled()
    assert "meter=" not in p.url and "hold=" in p.url
    mark("returned")
    assert not errors, errors
    p.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "parent": parent,
        "mount": mount,
        "mechanical": mech,
        "review": review,
        "first": saved[0],
        "second": saved[1],
        "tests": tests,
        "seconds": stamps,
        "clicks": clicks,
        "reopened": True,
    }


if __name__ == "__main__":
    main(run)
