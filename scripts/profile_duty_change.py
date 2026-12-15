"""Drive a real two-duty changeover, including checks and file downloads."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from httpx import Client
from playwright.sync_api import expect

from . import duty_cases as d
from . import duty_change_cases as c
from . import export_cases as jobs
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(120000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def field(name):
        return page.get_by_label(name, exact=True)

    def current():
        key = parse_qs(urlparse(page.url).query)["duties"][0]
        return page.request.get(base + d.URL + "/" + key).json()

    def shot(name):
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name
        page.screenshot(path=out / (name + ".png"), full_page=True)

    def mark(key):
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)

    def upload(label):
        field("换件 STEP").set_input_files(
            {
                "name": "输入 " + label + ".step",
                "mimeType": "application/octet-stream",
                "buffer": parts[label],
            }
        )
        expect(button("对应 L2")).to_be_enabled(timeout=100000)

    def map_both():
        button("对应 L2").click()
        button("复核任务 2").click()
        button("选择外圆 L4").click()
        expect(button("按原位复核")).to_be_enabled()
        button("按原位复核").click()
        expect(button("重新选段")).to_be_visible(timeout=120000)

    parts = c.parts()
    with Client(base_url=base, timeout=180, headers=jobs.HEADERS, trust_env=False) as api:
        original = c.installed(api)
    page.goto(
        base + "/?practice=1&records=&duties=" + original["ref"]["id"] + ("&cpu" if cpu else "")
    )
    button("复核两项换件").click()
    start = perf_counter()
    upload("D")
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("read")
    shot("choose")
    button("原件").click()
    expect(button("对应 L2")).to_be_disabled()
    button("新件原位").click()
    map_both()
    expect(page.locator(".wc-scroll h1")).to_contain_text("两站原挡均可沿用")
    mark("retain")
    shot("both")
    if cpu:
        button("放弃复核").click()
        expect(button("复核两项换件")).to_be_visible(timeout=30000)
        assert current() == original
        button("复核两项换件").click()
        upload("E")
        button("对应 L2").click()
        button("复核任务 2").click()
        button("对应 L2").click()
        expect(page.get_by_role("alert")).to_contain_text("不能共用")
        expect(button("按原位复核")).to_be_disabled()
        button("清除选择").click()
        map_both()
        expect(page.locator(".dc-edge")).to_contain_text("0.3 mm")
        button("定位 P02").click()
        expect(button("核对 P02")).to_have_attribute("aria-pressed", "true")
        mark("conflict")
        shot("conflict")
        button("L2 最小调整").click()
        expect(button("选定方案")).to_have_attribute("aria-pressed", "true")
        expect(button("L2 最小调整")).to_contain_text("余量 0 mm")
        shot("least")
        button("L2 优先余量").click()
        shot("margin")
        button("核对另一项").click()
        button("L4 沿用原挡").click()
    else:
        button("L2 沿用原挡").click()
        button("核对另一项").click()
        button("L4 沿用原挡").click()
    button("核对换件范围").click()
    shot("before")
    expect(button("保存换件分工")).to_be_disabled()
    if cpu:
        field("L2 硬点变更依据").fill("Q22 已协调安装接口，批准新外伸")
        page.get_by_label("核准 L2", exact=False).check()
    field("换件依据").fill("Q22 已核对定位和测量分工")
    page.get_by_label("确认装配方向", exact=False).check()
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(240)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        if width == 390:
            shot("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(button("保存换件分工")).to_be_enabled()
    mark("confirmed")
    button("保存换件分工").click()
    expect(page.locator(".du-state")).to_contain_text("设计已匹配 2 / 2", timeout=180000)
    mark("saved")
    page.reload()
    expect(button("复核两项换件")).to_be_enabled(timeout=60000)
    board = current()
    raw = parts["E" if cpu else "D"]
    assert board["source"] == c.sha(raw) and board["revision"] == 3
    assert [s["item"]["report"]["reach"] for s in board["stations"]] == [
        6.05 if cpu else 7.3,
        17.425,
    ]
    assert [s["item"]["revision"] for s in board["stations"]] == [3, 3]
    shot("board")
    for name in ("L2", "L4"):
        group = field("职责 " + name)
        group.get_by_role("button", name="后台出件").click()
        expect(group.get_by_role("button", name="取消出件")).to_be_visible(timeout=40000)
    mark("submitted")
    page.reload()
    histories = []
    files = {}
    for name in ("L2", "L4"):
        take = button("下载 " + name + " · 第 3 版")
        expect(take).to_be_enabled(timeout=360000)
        with page.expect_download(timeout=160000) as dl:
            take.click()
        dl.value.save_as(out / (name + ".zip"))
        files[name] = dl.value.suggested_filename
        mark(name)
    status = [
        page.request.get(base + jobs.URL + "/" + link["id"]).json() for link in board["links"]
    ]
    shot("delivered")
    button("调整分工或换件").click()
    expect(button("核对分工")).to_be_enabled(timeout=100000)
    expect(page.locator(".du-assign")).to_contain_text("沿用")
    assert page.locator(".du-assign a").count() == 2
    shot("resume")
    button("放弃试算").click()
    button("查看上一版分工").click()
    expect(page.locator(".du-state")).to_contain_text("历史记录", timeout=30000)
    histories.append(current())
    assert histories[-1]["ref"] == original["ref"]
    expect(button("后台出件")).to_have_count(0)
    assert len(page.request.get(base + d.RECORDS).json()["items"]) == 6
    assert not errors, errors
    mark("history")
    page.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "before": original,
        "board": board,
        "history": histories[-1],
        "status": status,
        "files": files,
        "archives": d.outputs(out, board, raw),
        "seconds": times,
    }


if __name__ == "__main__":
    main(run)
