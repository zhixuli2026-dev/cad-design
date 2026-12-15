"""Check the same intent before and after a 3D face pick, down to real delivery."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from httpx import Client
from playwright.sync_api import expect

from . import duty_cases as d
from . import duty_change_cases as c
from . import export_cases as jobs
from .goal_cases import BRIEF
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    clicks = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(90000)
    page.add_init_script("""window.addEventListener('click', e=>{
        if(e.isTrusted)sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    }, true)""")

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def field(name):
        return page.get_by_label(name, exact=True)

    def current():
        key = parse_qs(urlparse(page.url).query)["duties"][0]
        return page.request.get(base + d.URL + "/" + key).json()

    def shot(name):
        page.wait_for_timeout(260)
        assert page.evaluate("""() => document.documentElement.scrollWidth<=innerWidth &&
            [...document.querySelectorAll('.wc-scroll,.wc-panel,.pg-edit,.pg-answer')].every(s=>s.scrollWidth<=s.clientWidth+1)"""), (
            name
        )
        page.screenshot(path=out / (name + ".png"))

    def mark(k):
        times[k] = round(perf_counter() - start, 4)
        clicks[k] = page.evaluate("Number(sessionStorage.steps||0)")
        print(k, times[k], clicks[k], flush=True)

    parts = c.parts()
    label = "E" if cpu else "D"
    reach = 6.6 if cpu else 7.1
    with Client(base_url=base, timeout=180, headers=jobs.HEADERS, trust_env=False) as client:
        old = c.installed(client)
    page.goto(base + "/?practice=1&records=&duties=" + old["ref"]["id"] + ("&cpu" if cpu else ""))
    expect(b("复核两项换件")).to_be_visible(timeout=60000)
    start = perf_counter()
    b("复核两项换件").click()
    field("换件 STEP").set_input_files(
        {"name": label + ".step", "mimeType": "application/octet-stream", "buffer": parts[label]}
    )
    expect(b("对应 L2")).to_be_enabled(timeout=130000)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("read")
    if cpu:
        b("按定位余量反求止挡").click()
        field("定位委托").fill(BRIEF)
        expect(b("按余量试算")).to_be_disabled()
    page.wait_for_timeout(400)
    page.mouse.click(477, 339)
    expect(b("对应 L2")).to_have_attribute("aria-pressed", "true", timeout=7000)
    shot("pick")
    b("复核任务 2").click()
    b("选择外圆 L4").click()
    if not cpu:
        b("按原位复核").click()
        expect(page.locator(".wc-scroll h1")).to_contain_text("两站原挡均可沿用", timeout=150000)
        shot("kept")
        b("按定位余量反求止挡").click()
        field("定位委托").fill(BRIEF)
    expect(field("求解工位")).to_have_value("0")
    shot("request")
    mark("intent")
    answer = field("余量试算结果")

    def solve():
        b("按余量试算").click()
        expect(answer).to_contain_text("实得余量 0.5 mm", timeout=145000)
        expect(b("选定方案")).to_have_attribute("aria-pressed", "true")
        expect(answer).to_contain_text("7.3 → " + str(reach))

    solve()
    mark("solved")
    shot("selected")
    b("新件原位").click()
    expect(page.locator(".dc-edge")).to_contain_text("0.3 mm" if cpu else "0.8 mm")
    shot("original")
    b("选定方案").click()
    answer.locator("summary").click()
    expect(answer).to_contain_text("可留")
    shot("why")
    answer.locator("summary").click()
    b("复核任务 2").click()
    expect(page.locator(".pg-hold")).to_contain_text("B")
    shot("protected")
    b("复核任务 1").click()
    if cpu:
        b("修改委托").click()
        expect(b("核对换件范围")).to_have_count(0)
        field("求解工位").select_option("1")
        b("按余量试算").click()
        expect(page.get_by_role("alert")).to_contain_text("冲突", timeout=130000)
        shot("mismatch")
        field("求解工位").select_option("0")
        field("定位委托").fill("A 定位余量至少留 1.1 mm")
        b("按余量试算").click()
        expect(answer).to_contain_text("最多可留 1.05", timeout=130000)
        expect(b("核对换件范围")).to_have_count(0)
        shot("impossible")
        b("撤销委托，返回手动").click()
        expect(field("定位委托")).to_have_count(0)
        assert current() == old
        b("按定位余量反求止挡").click()
        field("定位委托").fill(BRIEF)
        solve()
        mark("corrected")
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        answer.scroll_into_view_if_needed()
        shot("width-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    b("核对换件范围").click()
    expect(b("保存换件分工")).to_be_disabled()
    expect(field("L2 硬点变更依据")).to_be_visible()
    field("换件依据").fill("Q48 复核外圆测量分工")
    expect(page.get_by_label("确认装配方向", exact=False)).to_be_disabled()
    field("L2 硬点变更依据").fill("Q48 合成演练已核对定位接口")
    page.get_by_label("核准 L2", exact=False).check()
    page.get_by_label("确认装配方向", exact=False).check()
    shot("approve")
    mark("confirmed")
    b("保存换件分工").click()
    expect(field("已采用的定位委托")).to_contain_text(BRIEF, timeout=180000)
    mark("saved")
    page.reload()
    expect(field("已采用的定位委托")).to_contain_text(BRIEF, timeout=90000)
    board = current()
    assert board["change"]["command"]["query"]["goal"]["text"] == BRIEF
    assert [s["item"]["report"]["reach"] for s in board["stations"]] == [reach, 17.425]
    assert [s["item"]["revision"] for s in board["stations"]] == [3, 3]
    shot("reopen")
    b("工装改动清单").click()
    dialog = field("工装改动清单")
    expect(dialog.locator(".pl-panel")).to_contain_text("定位余量 ≥ 0.5 mm", timeout=120000)
    expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
    shot("manifest")
    b("关闭清单").click()
    mark("reopened")
    for land in ("L2", "L4"):
        group = field("职责 " + land)
        group.get_by_role("button", name="后台出件").click()
        expect(group.get_by_role("button", name="取消出件")).to_be_visible(timeout=30000)
    mark("submitted")
    for land in ("L2", "L4"):
        take = b("下载 " + land + " · 第 3 版")
        expect(take).to_be_enabled(timeout=360000)
        with page.expect_download(timeout=180000) as dl:
            take.click()
        dl.value.save_as(out / (land + ".zip"))
        mark(land)
    assert len(page.request.get(base + d.RECORDS).json()["items"]) == 6
    history = page.request.get(base + d.URL + "/" + old["ref"]["id"]).json()
    assert not errors, errors
    page.close()
    return {
        "cpu": cpu,
        "browser": browser.version,
        "before": old,
        "board": board,
        "history": history,
        "seconds": times,
        "clicks": clicks,
    }


if __name__ == "__main__":
    main(run)
