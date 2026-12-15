"""Browser acceptance from a saved notice, using the original blank commission in an isolated app."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import insert_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    started = perf_counter()
    with httpx.Client(base_url=base, headers=c.HEADERS, trust_env=False, timeout=240) as client:
        ctx = c.new_station(client)
    times = {"upstream": round(perf_counter() - started, 3)}
    print("station", times, flush=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(62000)
    expect.set_options(timeout=61000)
    errors = []
    clicks = {}
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""window.addEventListener('click',e=>{
      if(e.isTrusted) sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    },true)""")

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def mark(name):
        times[name] = round(perf_counter() - start, 3)
        clicks[name] = page.evaluate("Number(sessionStorage.steps||0)")
        print(name, times[name], clicks[name], flush=True)

    def shot(name):
        page.wait_for_timeout(300)
        assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth+1 &&
        [...document.querySelectorAll('.ri-shell header,.ri-caption,.ri-steps,.wc-scroll,.wc-panel,.wc-switch')].every(n=>n.scrollWidth<=n.clientWidth+1)"""), (
            name
        )
        page.screenshot(path=out / (name + ".png"))

    def field(name):
        return page.get_by_label(name, exact=True)

    def enter(note):
        r = ctx["meter"]["ref"]
        n = note["ref"]
        page.goto(
            base
            + "/?practice=1&records=&takeover="
            + r["id"]
            + "&basis="
            + r["seal"]
            + "&notice="
            + n["id"]
            + "&stamp="
            + n["seal"]
            + ("&cpu" if cpu else "")
        )
        page.get_by_role("link", name="核对大轴支承改型").click()
        expect(page.locator(".ri-shell .pr-key")).to_contain_text("CPU" if cpu else "WebGL")

    def preview(height, obstacle=False):
        field("允许大轴单独使用 120°，不改小轴及公共接口").check()
        b(str(height)).click()
        if obstacle:
            field("试放一件只影响退出中途的邻件").check()
        b("重建大轴支承").click()
        expect(b("撤回试改")).to_be_enabled()
        expect(field("实体复核")).to_contain_text(str(height))

    def issue(name, no):
        accept = b("保存支承版本")
        expect(accept).to_be_disabled()
        if no == 2:
            field("改型依据").fill("人工指定 41.53 mm，保留安装面和小轴。")
        field("已核对分角、安装接口、退出路径与测头限制").check()
        accept.click()
        expect(b("下载工程包")).to_be_enabled()
        expect(page.locator(".ri-message")).to_contain_text(f"已保存支承第 {no} 版")
        key = parse_qs(urlparse(page.url).query)["edition"][0]
        with page.expect_download(timeout=90000) as dl:
            b("下载工程包").click()
        dl.value.save_as(out / (name + ".zip"))
        mark(name)
        return key, page.url

    start = perf_counter()
    enter(ctx["locked"])
    expect(b("重建大轴支承")).to_have_count(0)
    expect(field("支承变更")).to_contain_text("共角锁定")
    shot("locked")
    mark("locked")
    enter(ctx["notice"])
    expect(b("重建大轴支承")).to_be_disabled()
    shot("before")
    mark("read")
    preview(41.52, True)
    expect(b("保存支承版本")).to_have_count(0)
    for key, name in [
        ("退出起点", "start"),
        ("首次接触", "contact"),
        ("中途", "collision"),
        ("退出终点", "end"),
    ]:
        b(key).click()
        if key == "中途":
            expect(page.locator(".ri-shell .pr-probe")).to_contain_text("中途干涉")
            expect(page.locator(".ri-caption")).to_contain_text("干涉")
        shot(name)
    b("撤回试改").click()
    expect(b("下载工程包")).to_have_count(0)
    mark("counterexample")
    preview(41.52)
    b("支承").click()
    shot("seat")
    b("落座").click()
    shot("fit")
    b("总装").click()
    b("Ø20 保留").click()
    shot("small")
    expect(b("保存支承版本")).to_be_disabled()
    b("Ø32 候选").click()
    shot("candidate")
    for width in [320, 390, 820]:
        page.set_viewport_size({"width": width, "height": 844})
        field("支承变更").scroll_into_view_if_needed()
        shot("width-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    first, original = issue("first", 1)
    shot("saved")
    preview(41.53)
    second, manual = issue("manual", 2)
    page.reload()
    expect(b("下载工程包")).to_be_enabled()
    expect(field("支承变更")).to_contain_text("人工指定 41.53")
    shot("reopen")
    mark("reopened")
    preview(41.52)
    third, _ = issue("return", 3)
    page.goto(manual)
    expect(b("打开最新改型")).to_be_enabled()
    expect(b("重建大轴支承")).to_have_count(0)
    shot("historical")
    b("打开最新改型").click()
    expect(b("Ø32 第 3 版")).to_be_visible()
    page.goto(original)
    expect(b("下载工程包")).to_be_enabled()
    with page.expect_download(timeout=90000) as dl:
        b("下载工程包").click()
    assert dl.value.path().read_bytes() == (out / "first.zip").read_bytes()
    mark("prior")
    assert not errors, errors
    page.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "seconds": times,
        "clicks": clicks,
        "ids": [first, second, third],
        "series": ctx["series"],
        "priorUnchanged": True,
    }


if __name__ == "__main__":
    main(run)
