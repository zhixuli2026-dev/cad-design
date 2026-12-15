"""Measure the third workpiece with and without a newly changed hard point."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from httpx import Client
from playwright.sync_api import expect

from . import duty_cases as d
from . import duty_change_cases as c
from . import export_cases as jobs
from .precedent_cases import TEXT, seed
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
            [...document.querySelectorAll('.wc-scroll,.wc-panel,.pg-edit,.pg-answer,.pd-note')].every(s=>s.scrollWidth<=s.clientWidth+1)"""), (
            name
        )
        page.screenshot(path=out / (name + ".png"))

    def mark(k):
        times[k] = round(perf_counter() - start, 4)
        clicks[k] = page.evaluate("Number(sessionStorage.steps||0)")
        print(k, times[k], clicks[k], flush=True)

    parts = c.parts()
    label = "E" if cpu else "D"
    reach = 6.6
    with Client(base_url=base, timeout=180, headers=jobs.HEADERS, trust_env=False) as client:
        old, prior = seed(client, "D" if cpu else "E")
    page.goto(base + "/?practice=1&records=&duties=" + prior["ref"]["id"] + ("&cpu" if cpu else ""))
    expect(b("复核两项换件")).to_be_visible(timeout=60000)
    start = perf_counter()
    b("复核两项换件").click()
    field("换件 STEP").set_input_files(
        {"name": label + ".step", "mimeType": "application/octet-stream", "buffer": parts[label]}
    )
    expect(b("对应 L2")).to_be_enabled(timeout=130000)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    note = field("上次设计依据")
    delta = field("本次与先例对照")
    answer = field("余量试算结果")
    expect(note).to_contain_text("实得 0.5 mm")
    expect(note).to_contain_text("7.3 → 7.1" if cpu else "7.3 → 6.6")
    use = b("按上次目标试算")
    expect(use).to_be_disabled()
    mark("read")
    shot("notice")
    if not cpu:
        b("忽略先例").click()
        expect(note).to_have_count(0)
        expect(b("按定位余量反求止挡")).to_be_enabled()
        shot("ignored")
        b("放弃复核").click()
        assert current() == prior
        b("复核两项换件").click()
        field("换件 STEP").set_input_files(
            {
                "name": label + ".step",
                "mimeType": "application/octet-stream",
                "buffer": parts[label],
            }
        )
        expect(note).to_be_visible(timeout=130000)
    page.wait_for_timeout(400)
    page.mouse.click(477, 339)
    expect(b("对应 L2")).to_have_attribute("aria-pressed", "true", timeout=7000)
    expect(use).to_be_disabled()
    shot("pick")
    b("复核任务 2").click()
    b("选择外圆 L4").click()
    mark("selected")
    expect(use).to_be_enabled()
    use.click()
    expect(delta).to_contain_text("原位余量不足" if cpu else "已有位置达标", timeout=150000)
    expect(answer).to_contain_text("7.1 → 6.6" if cpu else "6.6 → 6.6")
    expect(answer).to_contain_text("实得余量 0.5 mm" if cpu else "实得余量 1 mm")
    expect(b("选定方案")).to_have_attribute("aria-pressed", "true")
    mark("solved")
    shot("comparison")
    delta.locator("summary").click()
    shot("bounds")
    with page.expect_popup() as previous:
        delta.get_by_role("link", name="查看第 3 版依据").click()
    tab = previous.value
    expect(tab.get_by_label("已采用的定位委托")).to_contain_text("0.5 mm", timeout=90000)
    assert parse_qs(urlparse(tab.url).query)["duties"][0] == prior["ref"]["id"]
    tab.screenshot(path=out / "source.png")
    tab.close()
    if cpu:
        b("撤销委托，返回手动").click()
        expect(delta).to_have_count(0)
        b("改目标再算").click()
        expect(field("定位委托")).to_have_value(TEXT)
        field("定位委托").fill(TEXT.replace("0.5", "0.8"))
        b("按余量试算").click()
        expect(delta).to_contain_text("0.5 → 0.8", timeout=150000)
        expect(answer).to_contain_text("7.1 → 6.3")
        shot("adjusted")
        b("修改委托").click()
        expect(delta).to_have_count(0)
        field("定位委托").fill(TEXT)
        b("按余量试算").click()
        expect(answer).to_contain_text("7.1 → 6.6", timeout=150000)
        assert current() == prior
        mark("revised")
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        delta.scroll_into_view_if_needed()
        shot("width-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    b("核对换件范围").click()
    expect(b("保存换件分工")).to_be_disabled()
    field("换件依据").fill("Q49 合成换件，按本次条件复算")
    if cpu:
        expect(page.get_by_label("确认装配方向", exact=False)).to_be_disabled()
        field("L2 硬点变更依据").fill("Q49 演练已重新核准新件定位")
        page.get_by_label("核准 L2", exact=False).check()
    else:
        expect(field("L2 硬点变更依据")).to_have_count(0)
    page.get_by_label("确认装配方向", exact=False).check()
    shot("approve")
    mark("confirmed")
    b("保存换件分工").click()
    expect(field("已采用的定位委托")).to_contain_text(TEXT, timeout=180000)
    mark("saved")
    page.reload()
    expect(field("已采用的定位委托")).to_contain_text(TEXT, timeout=90000)
    board = current()
    assert board["change"]["command"]["query"]["goal"]["text"] == TEXT
    assert [s["item"]["report"]["reach"] for s in board["stations"]] == [reach, 17.425]
    assert [s["item"]["revision"] for s in board["stations"]] == [4, 4]
    expect(delta).to_contain_text("第 3 版")
    assert board["change"]["command"]["query"]["precedent"] == prior["ref"]
    shot("reopen")
    b("工装改动清单").click()
    dialog = field("工装改动清单")
    expect(dialog.locator(".pl-panel")).to_contain_text("定位余量 ≥ 0.5 mm", timeout=120000)
    expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
    expect(dialog.locator(".pl-panel")).to_contain_text("参考分工第 3 版")
    shot("manifest")
    b("关闭清单").click()
    mark("reopened")
    for land in ("L2", "L4"):
        group = field("职责 " + land)
        group.get_by_role("button", name="后台出件").click()
        expect(group.get_by_role("button", name="取消出件")).to_be_visible(timeout=30000)
    mark("submitted")
    for land in ("L2", "L4"):
        take = b("下载 " + land + " · 第 4 版")
        expect(take).to_be_enabled(timeout=360000)
        with page.expect_download(timeout=180000) as dl:
            take.click()
        dl.value.save_as(out / (land + ".zip"))
        mark(land)
    assert len(page.request.get(base + d.RECORDS).json()["items"]) == 8
    history = page.request.get(base + d.URL + "/" + prior["ref"]["id"]).json()
    assert not errors, errors
    page.close()
    return {
        "cpu": cpu,
        "browser": browser.version,
        "old": old,
        "prior": prior,
        "board": board,
        "history": history,
        "seconds": times,
        "clicks": clicks,
    }


if __name__ == "__main__":
    main(run)
