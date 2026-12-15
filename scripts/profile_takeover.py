"""Open the actual saved pair, inspect both impacts and only then save a range trial."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import takeover_cases as h
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    with httpx.Client(base_url=base, headers=h.HEADERS, trust_env=False, timeout=300) as client:
        context = h.upstream(client, "common" if cpu else "mixed")
    url = base + "/?practice=1&records=&takeover=" + ("&cpu" if cpu else "")
    p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    p.set_default_timeout(240000)
    expect.set_options(timeout=240000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    stamps = {}
    clicks = {}
    saved = {}
    p.add_init_script(
        "window.addEventListener('click',e=>{if(e.isTrusted)sessionStorage.rangeClicks=String(Number(sessionStorage.rangeClicks||0)+1)})"
    )

    def b(name):
        return p.get_by_role("button", name=name, exact=True)

    def field(name):
        return p.get_by_label(name, exact=True)

    panel = p.locator(".wc-panel")
    p.on("response", lambda r: print(r.status, r.url, flush=True) if r.status >= 400 else None)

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
        '.mt-shell header,.wc-scroll,.wc-panel,.mr-strip,.mr-scale,.tk-form,.tk-effect,.mr-select,.tk-card,.tk-list,.mt-shell footer'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)
        labels_outside = p.evaluate("""()=>[...document.querySelectorAll('.mr-cut text')].filter(t=>{
            const b=t.getBBox(),v=t.ownerSVGElement.viewBox.baseVal
            return b.x<v.x||b.y<v.y||b.x+b.width>v.width||b.y+b.height>v.height
        }).map(t=>t.textContent)""")
        assert not labels_outside, (name, labels_outside)

    tests = {}

    def trial(name, line, kind):
        field("变更通知").fill(line)
        stamp = perf_counter()
        with p.expect_response("**/api/practice/takeover/analyze") as reply:
            b("分析影响").click()
        assert reply.value.ok
        response = reply.value.json()
        assert response["kind"] == kind, response["kind"]
        ready()
        assert not p.locator(".ba-warn").count(), panel.inner_text()[:240]
        if response["analysis"]:
            expect(p.locator(".tk-quote")).to_contain_text(line)
            expect(b("保存分析")).to_be_enabled()
        else:
            expect(panel).to_contain_text(response["reply"])
            assert b("带入试算").count() == 0
        tests[name] = {"intent": line, "outcome": response, "s": round(perf_counter() - stamp, 4)}
        mark(name)

    def download(name, record):
        with p.expect_download() as artifact:
            b("下载本版" if name == "second" else "下载影响包").click()
        path = out / (name + ".zip")
        artifact.value.save_as(path)
        assert h.digest(path.read_bytes()) == record["sha256"]
        ready()

    def keep(name):
        with p.expect_response("**/api/practice/takeover/save") as r:
            b("保存分析").click()
        assert r.value.ok
        rec = r.value.json()["note"]
        ready()
        assert parse_qs(urlparse(p.url).query)["notice"] == [rec["ref"]["id"]]
        download(name, rec)
        saved[name] = rec
        mark("kept-" + name)

    def loaded(k):
        expect(p.locator(".pr-probe polyline,.ba-warn").first).to_be_visible(timeout=60000)
        assert not p.locator(".ba-warn").count(), p.locator("body").inner_text()[:230]
        expect(p.locator(".pr-probe polyline")).to_have_count(2)
        expect(p.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
        p.evaluate(
            "()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))"
        )
        mark(k + "-model")
        ready()
        expect(field("变更通知")).to_be_enabled()
        b("P02").click()
        expect(b("P02")).to_have_attribute("aria-pressed", "true")
        mark(k + "-action")
        b("P01").click()

    p.goto(url)
    entry = p.locator(".tk-list .tk-card")
    expect(entry).to_have_count(1)
    shot("list")
    start = perf_counter()
    entry.click()
    loaded("cold")
    shot("installed")
    mark("before-reload")
    p.reload()
    loaded("warm")
    shot("restored")
    host = p.locator(".model-view")
    pos = host.bounding_box()
    # The change of axial datum puts the upright on the opposite side of the screen.
    side = context["review"]["proof"]["report"]["states"][0]["end"]["name"]
    x, y = {"F1": (0.64, 0.5), "F4": (0.35, 0.39)}[side]
    host.click(position={"x": pos["width"] * x, "y": pos["height"] * y})
    expect(p.locator(".tk-top")).to_contain_text("端架", timeout=6000)
    shot("picked")
    field("测线三维装配，方向键旋转，按 0 复位").press("ArrowRight")
    b("止挡").click()
    expect(p.locator(".tk-focus")).to_contain_text("止挡")
    b("基座").click()
    expect(p.locator(".tk-focus")).to_contain_text("基座")
    shot("base")
    b("工件").click()
    trial("move", "把测头前移 5 mm", "guard")
    shot("guard")
    trial("unsure", "交线偏差 32 微米", "clarify")
    trial("keep", h.HARDWARE, "original")
    expect(panel).to_contain_text("工作距离仍不足")
    shot("hardware")
    trial("root", h.ROOT, "root")
    expect(panel).to_contain_text("Ø32 轴心超差")
    expect(panel).to_contain_text("120°")
    shot("root")
    keep("root")
    b("影响 Ø32 P02").click()
    b("截面").click()
    expect(p.locator(".mr-cut")).to_contain_text("Y = 2 mm")
    p.locator(".tk-answer details summary").first.click()
    shot("alternative")
    root_url = p.url
    p.reload()
    ready()
    expect(b("下载影响包")).to_be_enabled()
    expect(b("截面")).to_have_attribute("aria-pressed", "true")
    expect(b("P02")).to_have_attribute("aria-pressed", "true")
    expect(p.locator(".tk-top")).to_contain_text("Ø32 · 测头")
    mark("restored-note")
    shot("note")
    b("带入试算").click()
    ready()
    expect(panel).to_contain_text("临时试算")
    expect(b("撤回试算")).to_be_enabled()
    shot("height")
    b("撤回试算").click()
    expect(panel).to_contain_text("已存工位")
    mark("undo")
    b("影响 Ø20 P01").click()
    trial("line", h.LINE, "window")
    expect(panel).to_contain_text("两批都要复核")
    shot("line")
    keep("line")
    original = p.locator(".mr-values").inner_text()
    b("带入试算").click()
    ready()
    expect(p.locator(".mr-values")).to_contain_text("12.5")
    assert original != p.locator(".mr-values").inner_text()
    shot("trial")
    b("撤回试算").click()
    assert original == p.locator(".mr-values").inner_text()
    b("带入试算").click()
    ready()
    for width in (320, 390, 820):
        p.set_viewport_size({"width": width, "height": 844})
        b("影响 Ø20 P01").click()
        b("截面").click()
        p.evaluate("window.scrollTo(0,0)")
        shot("width-" + str(width))
        panel.evaluate("n=>n.scrollIntoView({block:'start'})")
        shot("panel-" + str(width))
    p.set_viewport_size({"width": 1440, "height": 900})
    b("总装").click()
    b("保存试案").click()
    field("另存说明").fill("仅试 P01 远端，仍须解决小轴距离不足。")
    shot("confirm")
    with p.expect_response("**/api/practice/metrology/save") as reply:
        b("确认另存").click()
    assert reply.value.ok
    second = reply.value.json()["record"]
    ready()
    expect(p.locator(".tk-top")).to_contain_text("量程 2")
    mark("second")
    shot("second")
    download("second", second)
    p.goto(root_url)
    ready()
    expect(panel).to_contain_text("历史 · 只读")
    assert b("带入试算").count() == 0 and field("变更通知").count() == 0
    expect(panel).to_contain_text(h.ROOT)
    shot("history")
    p.get_by_text("查看最新量程", exact=True).click()
    ready()
    expect(p.locator(".tk-top")).to_contain_text("量程 2")
    p.get_by_text("工位列表", exact=True).click()
    expect(entry).to_have_count(2)
    shot("versions")
    mark("latest")
    assert not errors, errors
    p.close()
    return (
        context
        | saved
        | {
            "browser": browser.version,
            "cpu": cpu,
            "second": second,
            "cases": tests,
            "seconds": stamps,
            "clicks": clicks,
            "undo": True,
            "readonly": True,
            "restored": True,
        }
    )


if __name__ == "__main__":
    main(run)
