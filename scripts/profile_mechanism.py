"""Exercise a saved review, its assembly and the versioned handoff from the browser."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import mechanism_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    clicks = {}
    seconds = {}
    saved = []
    with httpx.Client(
        base_url=base, headers=c.pair.HEADERS, trust_env=False, timeout=240
    ) as client:
        first = c.parent(client, declined=cpu, extension=0 if cpu else 5.645)
        origin = (
            first
            if cpu
            else c.parent(client, first["ref"], split=True, reverse=True, extension=5.645)
        )
    p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    p.set_default_timeout(180000)
    expect.set_options(timeout=180000)
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.add_init_script("""window.addEventListener('click',e=>{
      if(e.isTrusted) sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    },true)""")

    def b(label):
        return p.get_by_role("button", name=label, exact=True)

    def field(label):
        return p.get_by_label(label, exact=True)

    def shot(name):
        p.wait_for_timeout(300)
        p.screenshot(path=out / (name + ".png"))
        bad = p.evaluate("""()=>[document.documentElement,...document.querySelectorAll(
        '.me-shell header,.wc-scroll,.wc-panel,.me-control,.me-rows,.rt-slider,.rt-path,.wc-switch'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)

    def mark(name):
        seconds[name] = round(perf_counter() - t, 4)
        clicks[name] = p.evaluate("Number(sessionStorage.steps||0)")
        print(name, seconds[name], clicks[name], flush=True)

    def settled():
        expect(field("机械装配")).to_have_attribute("aria-busy", "false")
        expect(p.locator(".wc-panel [role=alert]:not(.me-conflict)")).to_have_count(0)

    def commit(index):
        b("保存机械版").click()
        field("交接说明").fill(c.NOTE + f" 核对第 {index} 版。")
        shot("confirm-" + str(index))
        with p.expect_response("**/api/practice/mechanisms/save") as reply:
            b("确认保存").click()
        response = reply.value
        assert response.ok, response.status
        item = response.json()["record"]
        assert item["revision"] == index
        saved.append(item)
        expect(b("下载装配包")).to_be_enabled()
        assert parse_qs(urlparse(p.url).query)["mechanism"][0] == item["ref"]["id"]

    def deliver(name):
        with p.expect_download(timeout=240000) as download:
            b("下载装配包").click()
        download.value.save_as(out / (name + ".zip"))
        settled()

    url = base + "/?practice=1&records=&batches=" + origin["ref"]["id"] + ("&cpu" if cpu else "")
    p.goto(url)
    expect(b("机械详设")).to_be_enabled()
    shot("review")
    t = perf_counter()
    b("机械详设").click()
    expect(b("保存机械版")).to_be_enabled()
    expect(p.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("assembly")
    shot("assembly")
    b("Ø32 · L2").click()
    expect(field("止挡外伸")).to_have_value("6.675")
    b("Ø20 · " + ("L1" if cpu else "L4")).click()
    expect(field("止挡外伸")).to_have_value("6.675" if cpu else "16.925")
    b("拆卸").click()
    expect(b("上一步")).to_be_disabled()
    b("下一步").click()
    b("装入").click()
    b("下一步").click()
    b("看旋进位置").click()
    shot("tools")
    b("回工作位").click()
    mark("inspect")
    commit(1)
    mark("first")
    field("止挡外伸").fill("9" if cpu else "7")
    expect(b("重建装配")).to_be_disabled()
    expect(b("下载装配包")).to_have_count(0)
    shot("invalid")
    field("止挡外伸").fill("7" if cpu else "16.75")
    expect(p.locator(".me-impact")).to_contain_text("轴向尺寸链预估")
    shot("prediction")
    b("重建装配").click()
    expect(b("保存机械版")).to_be_enabled()
    expect(field("两批的联动结果")).to_contain_text("1.35" if cpu else "2.5")
    mark("changed")
    shot("changed")
    expect(p.locator(".me-impact")).to_contain_text("受P02限制" if cpu else "受P01限制")
    b("查看 Ø32 两条测线" if cpu else "查看 Ø20 两条测线").click()
    expect(field("名义测线与两处首点")).to_be_visible()
    shot("focus")
    if cpu:
        b("同时操作").click()
        expect(p.locator(".me-conflict")).to_contain_text("两轴相距")
        expect(b("保存机械版")).to_be_disabled()
        shot("blocked")
        b("试用 Ø11.5").click()
        expect(p.locator(".wc-panel")).to_contain_text("恰在界限")
        expect(b("保存机械版")).to_be_enabled()
        shot("limit")
        mark("limit")
        b("恢复评审尺寸与默认工具").click()
        expect(b("下载装配包")).to_be_enabled()
        expect(field("止挡外伸")).to_have_value("6.675")
        mark("restored")
        shot("restored")
        field("止挡外伸").fill("7")
        b("重建装配").click()
        expect(b("保存机械版")).to_be_enabled()
    else:
        b("核对 Ø32 的定位").click()
        expect(field("止挡外伸")).to_have_value("6.675")
        shot("unaffected")
    for width in (320, 390, 820):
        p.set_viewport_size({"width": width, "height": 844})
        p.evaluate("window.scrollTo(0,0)")
        shot("width-" + str(width))
        p.locator(".wc-panel").evaluate("(v)=>v.scrollIntoView({block:'start'})")
        shot("edit-" + str(width))
    p.set_viewport_size({"width": 1440, "height": 900})
    commit(2)
    mark("second")
    p.reload()
    expect(b("上一机械版")).to_be_enabled()
    settled()
    mark("reopened")
    shot("reopened")
    deliver("second")
    mark("download")
    b("上一机械版").click()
    expect(b("最新机械版 2")).to_be_enabled()
    expect(field("止挡外伸")).to_be_disabled()
    shot("history")
    deliver("first")
    mark("history")
    b("返回评审").click()
    expect(b("机械详设")).to_be_enabled()
    assert not errors, errors
    p.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "clicks": clicks,
        "seconds": seconds,
        "first": saved[0],
        "second": saved[1],
        "original": origin,
        "reopened": True,
    }


if __name__ == "__main__":
    main(run)
