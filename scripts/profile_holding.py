"""Drive a saved edition through layout changes, a real path conflict, revision and reload."""

import sys
from functools import partial
from time import perf_counter
from urllib.parse import parse_qs, urlparse

import httpx
from playwright.sync_api import expect

from . import holding_cases as h
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True, stepped=False):
    with httpx.Client(base_url=base, headers=h.HEADERS, trust_env=False, timeout=300) as client:
        parent, mech, review = h.upstream(
            client, "right" if stepped else "common" if cpu else "mixed"
        )
    url = (
        base
        + "/?practice=1&records=&batches="
        + review["ref"]["id"]
        + "&mechanism="
        + mech["ref"]["id"]
        + "&mount="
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
        "window.addEventListener('click',e=>{if(e.isTrusted)sessionStorage.holdClicks=String(Number(sessionStorage.holdClicks||0)+1)})"
    )

    def b(name):
        return p.get_by_role("button", name=name, exact=True)

    def field(name):
        return p.get_by_label(name, exact=True)

    panel = field("工件保持方案")

    def ready():
        expect(panel).to_have_attribute("aria-busy", "false")

    def mark(name):
        stamps[name] = round(perf_counter() - start, 4)
        clicks[name] = p.evaluate("Number(sessionStorage.holdClicks||0)")
        print(name, stamps[name], clicks[name], flush=True)

    def shot(name):
        p.wait_for_timeout(220)
        p.screenshot(path=out / (name + ".png"))
        bad = p.evaluate("""()=>[document.documentElement,...document.querySelectorAll(
        '.mt-shell header,.wc-scroll,.wc-panel,.mt-group,.mt-track,.rt-slider,.mt-line,.mt-strip,.hd-row,.mt-shell footer'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)

    def commit(index):
        b("保存保持版").click()
        field("保持交接说明").fill("先撤桥再沿轴取件，第 " + str(index) + " 版复核端杆预紧。")
        with p.expect_response("**/api/practice/holds/save") as reply:
            b("确认保存").click()
        assert reply.value.ok
        saved.append(reply.value.json()["record"])
        expect(b("下载保持包")).to_be_enabled()
        assert parse_qs(urlparse(p.url).query)["hold"] == [saved[-1]["ref"]["id"]]
        mark("commit" + str(index))

    def download(name):
        with p.expect_download(timeout=220000) as artifact:
            b("下载保持包").click()
        path = out / (name + ".zip")
        artifact.value.save_as(path)
        assert h.digest(path.read_bytes()) == saved[0 if name == "first" else 1]["sha256"]
        ready()

    p.goto(url)
    expect(b("工件保持")).to_be_enabled()
    shot("before")
    start = perf_counter()
    blocked = {}
    if stepped:
        with p.expect_response("**/api/practice/holds/open") as started:
            b("工件保持").click()
        blocked = started.value.json()["preview"]
        blocked.pop("views")
        blocked.pop("reused")
        expect(panel).to_contain_text("悬空 1 mm")
        expect(b("保存保持版")).to_be_disabled()
        mark("miss")
        expect(p.get_by_text("工作位 · 上压未贴合", exact=True)).to_be_visible()
        shot("missing")
        b("压头局部").click()
        expect(p.locator(".pr-legend")).to_contain_text("仅看压头和轴")
        shot("gap")
        b("试压 Ø30 台阶").click()
        expect(panel).to_contain_text("距大径段 0.675 mm")
        expect(panel).to_contain_text("Ø20 沿用")
        expect(p.get_by_text("工作位 · 名义贴合", exact=True)).to_be_visible()
        shot("touch")
        b("返回整套").click()
        shot("reduced")
        b("恢复按 Ø32 定位").click()
        expect(b("试压 Ø30 台阶")).to_be_enabled()
        expect(b("保存保持版")).to_be_disabled()
        b("试压 Ø30 台阶").click()
    else:
        b("工件保持").click()
    expect(b("保存保持版")).to_be_enabled()
    expect(p.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("entry")
    shot("work")
    b("Ø32 · L2").click()
    b("端杆").click()
    expect(p.locator(".pr-legend")).to_contain_text("已选端杆")
    shot("seat32")
    b("看两条测线").click()
    expect(p.locator("svg.pr-probe text")).to_have_count(2)
    shot("beam")
    b("Ø20 · L1").click()
    b("松开").click()
    shot("released")
    if cpu and not stepped:
        b("只推端面").click()
        b("重建保持").click()
        expect(panel).to_contain_text("上方仍能抬起")
        expect(b("保存保持版")).to_be_disabled()
        shot("end")
        b("只压外圆").click()
        b("重建保持").click()
        expect(panel).to_contain_text("缺少轴向保持")
        shot("top")
        b("改为端推＋上压").click()
        ready()
    commit(1)
    field("小轴退距").fill("2.52")
    expect(b("重建保持")).to_be_disabled()
    expect(b("保存保持版")).to_be_disabled()
    b("取消输入").click()
    b("试退 3 mm").click()
    expect(panel).to_contain_text("起点和终点都有间隙")
    expect(b("保存保持版")).to_be_disabled()
    expect(field("取件行程")).to_have_value("4")
    expect(field("大轴退距")).to_have_value("8")
    mark("collision")
    shot("inside")
    b("接触局部").click()
    expect(p.locator(".pr-legend")).to_contain_text("隐去端架与支承")
    shot("local")
    b("完整装配").click()
    b("看首次接触").click()
    expect(field("取件行程")).to_have_value("3")
    shot("contact")
    b("起点").click()
    expect(field("取件行程")).to_have_value("1")
    shot("start")
    b("取件终点").click()
    expect(field("取件行程")).to_have_value("54")
    shot("out")
    b("Ø32 · L2").click()
    expect(panel).to_contain_text("去看 Ø20 的问题")
    b("去看 Ø20 的问题").click()
    for width in (320, 390, 820):
        p.set_viewport_size({"width": width, "height": 844})
        b("看检查位置").click()
        expect(field("取件行程")).to_have_value("4")
        p.evaluate("window.scrollTo(0,0)")
        shot("width-" + str(width))
        panel.evaluate("(n)=>n.scrollIntoView({block:'start'})")
        shot("panel-" + str(width))
    p.set_viewport_size({"width": 1440, "height": 900})
    b("只改 Ø20 退距至 8 mm").click()
    expect(b("下载保持包")).to_be_enabled()
    expect(field("小轴退距")).to_have_value("8")
    mark("restored")
    shot("restored")
    b("只松上压杆").click()
    b("应用输入并重建").click()
    expect(panel).to_contain_text("只松上压杆，轴仍抬不出")
    expect(field("取件行程")).to_have_value("2")
    shot("loose")
    b("撤销试改").click()
    expect(b("下载保持包")).to_be_enabled()
    mark("undo")
    field("拆桥工具").select_option("14")
    b("重建保持").click()
    expect(panel).to_contain_text("拆桥工具会碰测头")
    shot("driver")
    b("改用 Ø10 工具").click()
    expect(b("下载保持包")).to_be_enabled()
    field("端杆直径").select_option("6")
    field("小轴退距").fill("9")
    field("沿轴离挡").select_option("7")
    b("重建保持").click()
    expect(b("保存保持版")).to_be_enabled()
    b("取件").click()
    b("转向上提").click()
    expect(field("取件行程")).to_have_value("7")
    shot("adjusted")
    commit(2)
    p.reload()
    expect(b("上一保持版")).to_be_enabled()
    expect(field("小轴退距")).to_have_value("9")
    mark("reopened")
    shot("reopened")
    download("second")
    b("上一保持版").click()
    expect(b("最新保持版 2")).to_be_enabled()
    expect(field("小轴退距")).to_be_disabled()
    shot("history")
    download("first")
    b("最新保持版 2").click()
    expect(b("上一保持版")).to_be_enabled()
    b("返回安装版").click()
    expect(b("下载安装包")).to_be_enabled()
    assert "hold=" not in p.url and "mount=" in p.url
    mark("returned")
    assert not errors, errors
    p.close()
    return {
        **({"blocked": blocked} if stepped else {}),
        "browser": browser.version,
        "cpu": cpu,
        "parent": parent,
        "mechanical": mech,
        "review": review,
        "first": saved[0],
        "second": saved[1],
        "seconds": stamps,
        "clicks": clicks,
        "reopened": True,
        "firstContact": 3,
        "witness": 4,
        "restore": 8,
        "withdraw": 7,
    }


if __name__ == "__main__":
    if "--step" in sys.argv:
        sys.argv.remove("--step")
        main(partial(run, stepped=True))
    else:
        main(run)
