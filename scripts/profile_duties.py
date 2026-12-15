"""Exercise real STEP selection, assignment changes and two independent file downloads."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from . import duty_cases as cases
from . import export_cases as jobs
from .check_reach import samples
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    parts = samples()
    errors = []
    times = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(90000)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def field(label):
        return page.get_by_label(label, exact=True)

    def job(name):
        return field("职责 " + name)

    def current():
        identity = parse_qs(urlparse(page.url).query)["duties"][0]
        return page.request.get(base + cases.URL + "/" + identity).json()

    def snapshot(name):
        page.wait_for_timeout(300)
        page.screenshot(path=out / (name + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name

    def mark(key):
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)

    def load(key):
        field("分工的 STEP").set_input_files(
            {
                "name": "轴类测量 " + key + ".step",
                "mimeType": "application/octet-stream",
                "buffer": parts[key],
            }
        )

    def approve(reason):
        button("核对分工").click()
        field("分工依据").fill(reason)
        page.get_by_role("checkbox").check()
        button("确认保存分工").click()

    page.goto(base + "/?practice=1&records=" + ("&cpu" if cpu else ""))
    page.get_by_role("link", name="测量分工").click()
    button("新建分工").click()
    brief = page.locator("#du-brief")
    brief.fill("测 Ø32，左端定位")
    start = perf_counter()
    load("C")
    expect(button("选择 L4")).to_be_enabled(timeout=50000)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    mark("read")
    snapshot("choose")
    button("选择 L2").click()
    button("查看任务 2").click()
    page.mouse.click(620, 327)
    expect(button("选择 L4")).to_have_attribute("aria-pressed", "true", timeout=6000)
    button("试算两项").click()
    expect(button("核对分工")).to_be_enabled(timeout=60000)
    expect(page.locator(".du-reason")).to_contain_text("5.65")
    assert page.request.get(base + cases.URL).json()["items"] == []
    mark("preview")
    snapshot("proposal")
    field("L4 的工位").select_option("A")
    expect(page.locator(".du-assign")).to_contain_text("同站两次靠挡")
    snapshot("relocate")
    field("L4 的工位").select_option("")
    approve("Q17 先确认第一项，另一项待定")
    expect(job("L4")).to_contain_text("尚无工位", timeout=120000)
    one = current()
    assert one["decision"] == "partial" and one["links"][1] is None
    mark("partial")
    snapshot("partial")
    page.reload()
    expect(button("调整分工或换件")).to_be_enabled(timeout=60000)
    button("调整分工或换件").click()
    expect(button("核对分工")).to_be_enabled(timeout=90000)
    expect(page.locator(".du-assign")).to_contain_text("沿用")
    field("L4 的工位").select_option("B")
    approve("Q18 确认工位 B 测 L4，沿用工位 A")
    expect(job("L4")).to_contain_text("工位 B", timeout=120000)
    two = current()
    assert two["revision"] == 2 and two["links"][0] == one["links"][0]
    mark("split")
    for land in ("L2", "L4"):
        group = job(land)
        group.get_by_role("button", name="后台出件").click()
        expect(group.get_by_role("button", name="取消出件")).to_be_enabled(timeout=40000)
    mark("submitted")
    snapshot("running")
    page.reload()
    files = {}
    for land in ("L2", "L4"):
        take = job(land).get_by_role("button", name=f"下载 {land} · 第 1 版")
        expect(take).to_be_enabled(timeout=300000)
        with page.expect_download(timeout=120000) as dl:
            take.click()
        files[land] = dl.value.suggested_filename
        assert "-" + land + "-" in files[land]
        dl.value.save_as(out / (land + ".zip"))
        mark(land)
    assert len(page.request.get(base + cases.RECORDS).json()["items"]) == 2
    snapshot("delivered")
    versions = [page.request.get(base + jobs.URL + "/" + ref["id"]).json() for ref in two["links"]]
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        if width == 390:
            snapshot("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    button("调整分工或换件").click()
    expect(button("核对分工")).to_be_enabled(timeout=90000)
    load("D")
    expect(page.locator(".du-impact")).to_contain_text("来件已变", timeout=90000)
    # Explicitly reselect on the replacement. Keys from C must not survive.
    button("选择 L2").click()
    button("查看任务 2").click()
    button("选择 L4").click()
    button("试算两项").click()
    expect(button("核对分工")).to_be_enabled(timeout=90000)
    expect(page.locator(".du-reason")).to_contain_text("8.4")
    expect(page.locator(".du-assign")).not_to_contain_text("沿用")
    snapshot("changed")
    mark("changed")
    page.set_viewport_size({"width": 390, "height": 844})
    snapshot("proposal-narrow")
    button("放弃试算").click()
    expect(job("L4")).to_contain_text("工位 B", timeout=60000)
    assert current()["ref"] == two["ref"]
    assert not errors, errors
    page.close()
    return {
        "seconds": times,
        "cpu": cpu,
        "browser": browser.version,
        "boards": [one, two],
        "status": versions,
        "files": files,
        "archives": cases.outputs(out, two, parts["C"]),
    }


if __name__ == "__main__":
    main(run)
