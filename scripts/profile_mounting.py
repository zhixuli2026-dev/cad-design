"""Drive a saved edition through layout changes, a real path conflict, revision and reload."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import mounting_cases as m
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    with httpx.Client(
        base_url=base, headers=m.c.pair.HEADERS, trust_env=False, timeout=300
    ) as client:
        parent, review = m.upstream(client, "common" if cpu else "mixed")
    url = (
        base
        + "/?practice=1&records=&batches="
        + review["ref"]["id"]
        + "&mechanism="
        + parent["ref"]["id"]
        + ("&cpu" if cpu else "")
    )
    p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    p.set_default_timeout(180000)
    expect.set_options(timeout=180000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    stamps = {}
    clicks = {}
    saved = []
    p.add_init_script(
        "window.addEventListener('click',e=>{if(e.isTrusted)sessionStorage.mountClicks=String(Number(sessionStorage.mountClicks||0)+1)})"
    )

    def b(name):
        return p.get_by_role("button", name=name, exact=True)

    def field(name):
        return p.get_by_label(name, exact=True)

    panel = field("支承安装方案")

    def ready():
        expect(panel).to_have_attribute("aria-busy", "false")

    def mark(name):
        stamps[name] = round(perf_counter() - start, 4)
        clicks[name] = p.evaluate("Number(sessionStorage.mountClicks||0)")
        print(name, stamps[name], clicks[name], flush=True)

    def shot(name):
        p.wait_for_timeout(220)
        p.screenshot(path=out / (name + ".png"))
        bad = p.evaluate("""()=>[document.documentElement,...document.querySelectorAll(
        '.mt-shell header,.wc-scroll,.wc-panel,.mt-group,.mt-track,.rt-slider,.mt-line,.mt-strip,.mt-results,.mt-shell footer'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)
        if name not in ("before",):
            assert p.locator(".mt-results").evaluate("""n=>n.children.length===3 &&
             [...n.children].every((r,i)=>r.clientWidth===n.clientWidth &&
             (!i || r.offsetTop>n.children[i-1].offsetTop))"""), name

    def commit(index):
        b("保存安装版").click()
        field("安装交接说明").fill("按两翼原孔定位，第 " + str(index) + " 版复核重复装夹。")
        with p.expect_response("**/api/practice/mounts/save") as reply:
            b("确认保存").click()
        assert reply.value.ok
        saved.append(reply.value.json()["record"])
        expect(b("下载安装包")).to_be_enabled()
        assert parse_qs(urlparse(p.url).query)["mount"] == [saved[-1]["ref"]["id"]]
        mark("commit" + str(index))

    def download(name):
        with p.expect_download(timeout=220000) as artifact:
            b("下载安装包").click()
        path = out / (name + ".zip")
        artifact.value.save_as(path)
        assert m.digest(path.read_bytes()) == saved[0 if name == "first" else 1]["sha256"]
        ready()

    p.goto(url)
    expect(b("支承安装")).to_be_enabled()
    shot("before")
    start = perf_counter()
    b("支承安装").click()
    expect(b("保存安装版")).to_be_enabled()
    expect(p.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("entry")
    shot("work")
    b("Ø32 · L2").click()
    b("压架").click()
    expect(p.locator(".pr-legend")).to_contain_text("已选压架")
    shot("seat32")
    b("Ø20 · L1").click()
    b("看定位点").click()
    expect(b("定位面")).to_have_attribute("aria-pressed", "true")
    shot("datum")
    if cpu:
        b("单圆销").click()
        b("重建安装").click()
        expect(panel).to_contain_text("还缺一个定向点")
        expect(b("保存安装版")).to_be_disabled()
        shot("single")
        b("双圆销").click()
        b("重建安装").click()
        expect(panel).to_contain_text("两圆销重复约束孔距")
        shot("rounds")
        b("改用削边销").click()
        ready()
    expect(b("保存安装版")).to_be_enabled()
    commit(1)
    field("压架抬高").fill("25")
    expect(b("重建安装")).to_be_disabled()
    expect(b("保存安装版")).to_be_disabled()
    b("取消输入").click()
    if cpu:
        b("试低位 12 mm").click()
    else:
        field("压架抬高").fill("12")
        b("重建安装").click()
    expect(panel).to_contain_text("两端都有间隙")
    expect(b("保存安装版")).to_be_disabled()
    expect(field("压架水平行程")).to_have_value("25")
    mark("collision")
    shot("inside")
    b("看首次接触").click()
    expect(field("压架水平行程")).to_have_value("24")
    shot("contact")
    b("起点").click()
    expect(field("压架水平行程")).to_have_value("0")
    shot("start")
    b("水平终点").click()
    expect(field("压架水平行程")).to_have_value("74")
    shot("end")
    for width in (320, 390, 820):
        p.set_viewport_size({"width": width, "height": 844})
        b("看途中位置").click()
        expect(field("压架水平行程")).to_have_value("25")
        p.evaluate("window.scrollTo(0,0)")
        shot("width-" + str(width))
        panel.evaluate("(n)=>n.scrollIntoView({block:'start'})")
        shot("panel-" + str(width))
    p.set_viewport_size({"width": 1440, "height": 900})
    b("试用抬高 16.5 mm").click()
    expect(b("保存安装版")).to_be_enabled()
    expect(field("压架抬高")).to_have_value("16.5")
    shot("recovered")
    b("撤销试改").click()
    expect(b("下载安装包")).to_be_enabled()
    expect(field("压架抬高")).to_have_value("16")
    mark("undo")
    if not cpu:
        field("压架抬高").fill("20")
        b("重建安装").click()
        expect(panel).to_contain_text("会碰检测头")
        shot("sensor")
        b("撤销试改").click()
        expect(b("下载安装包")).to_be_enabled()
    field("压架板厚").select_option("6")
    b("同侧同时").click()
    b("应用输入并重建").click()
    expect(panel).to_contain_text("两把工具无法同时操作")
    shot("drivers")
    field("手柄外径").select_option("44")
    b("应用输入并重建").click()
    expect(b("保存安装版")).to_be_enabled()
    b("工具").click()
    expect(p.locator(".mt-caption")).to_contain_text("双工具净距 2 mm")
    shot("adjusted")
    commit(2)
    p.reload()
    expect(b("上一安装版")).to_be_enabled()
    expect(field("压架板厚")).to_have_value("6")
    mark("reopened")
    shot("reopened")
    download("second")
    b("上一安装版").click()
    expect(b("最新安装版 2")).to_be_enabled()
    expect(field("压架抬高")).to_be_disabled()
    shot("history")
    download("first")
    b("最新安装版 2").click()
    expect(b("上一安装版")).to_be_enabled()
    b("返回机械版").click()
    expect(b("下载装配包")).to_be_enabled()
    assert "mount=" not in p.url
    mark("returned")
    assert not errors, errors
    p.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "parent": parent,
        "review": review,
        "first": saved[0],
        "second": saved[1],
        "seconds": stamps,
        "clicks": clicks,
        "reopened": True,
        "collision": 24,
        "inside": 25,
        "undo": 16,
        "adjusted": 44,
    }


if __name__ == "__main__":
    main(run)
