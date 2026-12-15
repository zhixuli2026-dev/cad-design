"""Measure selection, refusal, a conditional result and reopening for two actual STEP files."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from . import batch_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    clicks = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(120000)
    expect.set_options(timeout=90000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""window.addEventListener('click',e=>{
      if(e.isTrusted) sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    },true)""")

    def field(name):
        return page.get_by_label(name, exact=True)

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def shot(name):
        page.wait_for_timeout(320)
        assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth &&
            [...document.querySelectorAll('.ba-entry,.wc-scroll,.wc-panel,.ba-tune,.ba-range,.ba-lines,.ba-shell header')].every(n=>n.scrollWidth<=n.clientWidth+1)"""), (
            name
        )
        assert not page.locator("input[type=file]:visible").count()
        page.screenshot(path=out / (name + ".png"))

    def mark(k):
        times[k] = round(perf_counter() - t, 4)
        clicks[k] = page.evaluate("Number(sessionStorage.steps||0)")
        print(k, times[k], clicks[k], flush=True)

    def current():
        identity = parse_qs(urlparse(page.url).query)["batches"][0]
        return page.request.get(base + c.URL + "/" + identity).json()

    def commit(rev):
        b("核对并保存").click()
        expect(b("保存评审")).to_be_disabled()
        field("已核对两件的轴向、测量段和定位端").check()
        shot("confirm-" + str(rev))
        b("保存评审").click()
        expect(b("下载交接包")).to_be_enabled(timeout=160000)
        assert current()["revision"] == rev
        return current()

    def upload(index, data):
        field(f"工件 {index} STEP").set_input_files(
            {
                "name": "source-" + str(index) + ".step",
                "mimeType": "application/octet-stream",
                "buffer": data,
            }
        )

    page.goto(base + "/?practice=1&records=" + ("&cpu" if cpu else ""))
    page.get_by_role("link", name="双规格评审").click()
    expect(b("试用两份样件")).to_be_enabled()
    shot("entry")
    t = perf_counter()
    if cpu:
        b("试用两份样件").click()
    else:
        for j, data in enumerate(c.files()[::-1], 1):
            upload(j, data)
            expect(page.get_by_text("source-" + str(j) + ".step", exact=False)).to_be_visible()
        b("读入并评审").click()
    expect(b("测 L1")).to_be_enabled()
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    expect(b("核对并保存")).to_be_disabled()
    mark("loaded")
    shot("choose")
    if cpu:
        page.mouse.click(405, 370)
    else:
        b("选择外圆 L1").click()
    expect(b("测 L2")).to_be_enabled(timeout=65000)
    expect(b("核对并保存")).to_be_disabled()
    mark("one")
    b("选择外圆 L2").click()
    expect(b("试扩 5.645 mm")).to_be_enabled()
    expect(field("共用判断")).to_contain_text("6.675 mm")
    mark("baseline")
    shot("range")
    b("Ø32 · L2").click()
    expect(field("当前工况")).to_contain_text("Ø32")
    shot("large")
    b("Ø20 · P01 · 定位检测头").click()
    expect(field("当前工况")).to_contain_text("Ø20")
    if cpu:
        b("保留原量程").click()
        expect(field("共用判断")).to_contain_text("已保留原量程", timeout=90000)
        mark("declined")
        shot("declined")
    else:
        page.locator(".ba-tune summary").click()
        field("试算增量").fill("7")
        b("按输入值试算").click()
        expect(b("核对 Ø32 · P02 近端")).to_be_enabled()
        b("核对 Ø32 · P02 近端").click()
        expect(field("当前工况")).to_contain_text("Ø32")
        mark("other-limit")
        shot("near")
    b("试扩 5.645 mm").click()
    expect(field("共用判断")).to_contain_text("不足 1 μm", timeout=90000)
    expect(b("恢复原量程")).to_be_enabled()
    mark("trial")
    shot("trial")
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        field("分批检测方案").scroll_into_view_if_needed()
        shot("width-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    first = commit(1)
    mark("saved")
    assert first["outcome"] == "conditional"
    page.reload()
    expect(b("修订这版")).to_be_enabled()
    assert current() == first
    shot("reopen")
    mark("reopened")
    b("修订这版").click()
    if cpu:
        page.locator(".ba-tune summary").click()
        # The controlled checkbox reflects the displayed solution until the next proof arrives.
        field("加入试挡片").click()
        expect(field("共用判断")).to_contain_text("先碰到挡片", timeout=90000)
        expect(field("加入试挡片")).to_be_checked()
        expect(b("试扩 5.645 mm")).to_have_count(0)
        shot("blocked")
    else:
        upload(2, c.example(20, "revision"))
        expect(b("测 L4")).to_be_enabled()
        expect(b("核对并保存")).to_be_disabled()
        b("测 L4").click()
        expect(field("共用判断")).to_contain_text("还需换止挡", timeout=90000)
        expect(b("试扩 5.645 mm")).to_be_enabled()
        shot("separate")
    mark("revised")
    second = commit(2)
    assert second["outcome"] == ("blocked" if cpu else "range")
    assert second["form"]["base"] == first["ref"]
    with page.expect_download(timeout=180000) as dl:
        b("下载交接包").click()
    dl.value.save_as(out / "second.zip")
    mark("delivery")
    b("上一版").click()
    expect(b("最新第 2 版")).to_be_enabled()
    expect(b("修订这版")).to_have_count(0)
    prior = current()
    assert prior["proof"] == first["proof"] and prior["latest"]["id"] == second["ref"]["id"]
    shot("prior")
    with page.expect_download(timeout=180000) as dl:
        b("下载交接包").click()
    dl.value.save_as(out / "first.zip")
    mark("history")
    assert not errors, errors
    page.close()
    return {
        "cpu": cpu,
        "browser": browser.version,
        "seconds": times,
        "clicks": clicks,
        "first": first,
        "second": second,
        "prior": prior,
    }


if __name__ == "__main__":
    main(run)
