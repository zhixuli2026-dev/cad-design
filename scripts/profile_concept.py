"""Exercise one blank brief, three counterexamples and a later edit through the browser."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import expect

from . import concept_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    clicks = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(48000)
    expect.set_options(timeout=40000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script("""window.addEventListener('click',e=>{
      if(e.isTrusted) sessionStorage.steps=String(Number(sessionStorage.steps||0)+1)
    },true)""")

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def link(name):
        return page.get_by_role("link", name=name, exact=True)

    def field(name):
        return page.get_by_label(name, exact=True)

    def shot(name):
        page.wait_for_timeout(280)
        assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth &&
        [...document.querySelectorAll('.cn-shell header,.cn-desk,.cn-layout,.cn-drawing,.wc-scroll,.wc-panel')].every(n=>n.scrollWidth<=n.clientWidth+1)"""), (
            name
        )
        page.screenshot(path=out / (name + ".png"))

    def mark(name):
        times[name] = round(perf_counter() - start, 4)
        clicks[name] = page.evaluate("Number(sessionStorage.steps||0)")
        print(name, times[name], clicks[name], flush=True)

    suffix = "&cpu" if cpu else ""
    page.goto(base + "/?practice=1&records=" + suffix)
    link("总体方案").click()
    expect(b("带入样件和图纸条件")).to_be_enabled()
    expect(field("设计委托")).to_have_value("")
    shot("start")
    b("带入样件和图纸条件").click()
    expect(field("设计委托")).to_have_value(c.BRIEF)
    for reason, change, expected in [
        ("top", c.BRIEF.replace("轴心", "上母线"), "无可用组合"),
        ("missing", c.BRIEF, "直径半公差"),
        ("clash", c.BRIEF + "把测头上移。", "要求改动硬点"),
    ]:
        field("设计委托").fill(change)
        field("直径偏差 ±").fill("" if reason == "missing" else "0.1")
        b("比较总体方案").click()
        expect(page.locator(".cn-assess")).to_contain_text(expected)
        expect(b("选换座方案，核对三维")).to_have_count(0)
        shot(reason)
        b("修改委托").click()
    assert not page.request.get(base + c.URL).json()["items"]
    assert not page.request.get(base + c.b.URL).json()["items"]
    b("清空草稿").click()
    page.evaluate("sessionStorage.steps='0'")
    start = perf_counter()
    if cpu:
        b("带入样件和图纸条件").click()
        expect(field("设计委托")).to_have_value(c.BRIEF)
    else:
        field("设计委托").fill(c.BRIEF.replace("轴心", "上母线"))
        page.get_by_role("combobox", name="高度对象", exact=True).select_option("axis")
        field("目标高度 Z").fill("60")
        field("高度偏差 ±").fill("0.1")
        field("直径偏差 ±").fill("0.1")
        page.get_by_role("combobox", name="装入交线总偏差", exact=True).select_option("30")
        page.get_by_role("combobox", name="基座安装孔距", exact=True).select_option("22")
        field("保留工件、测头、基座及他组接口，顶部留空").check()
        for i, file in enumerate(c.b.files()[::-1], 1):
            name = f"part-{i}.step"
            field(f"工件 {i} STEP").set_input_files(
                {"name": name, "mimeType": "application/octet-stream", "buffer": file}
            )
            expect(page.get_by_text(name, exact=False)).to_be_visible()
            field(f"工件 {i} 测段和定位端").fill(c.b.TEXT[2 - i] if i == 2 else "左端定位")
    shot("input")
    mark("filled")
    b("比较总体方案").click()
    go = b("选换座方案，核对三维" if cpu else "在三维中核对选面")
    expect(go).to_be_enabled()
    mark("compared")
    if not cpu:
        expect(page.locator(".cn-assess")).to_contain_text("已按人工选择改用轴心")
    shot("principles")
    page.locator("summary").filter(has_text="从来料到退出").click()
    expect(page.locator(".cn-assess")).to_contain_text("落座")
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        shot("plan-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    go.click()
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    if not cpu:
        expect(b("建立项目")).to_be_disabled()
        b("选择外圆 L2").click()
    checked = field("已核对两批的轴向、测段、定位端与量程缺口")
    expect(checked).to_be_enabled()
    expect(b("建立项目")).to_be_disabled()
    b("Ø32 · L2").click()
    shot("large")
    b("Ø20 · L1").click()
    shot("small")
    for width in (320, 390, 820):
        page.set_viewport_size({"width": width, "height": 844})
        field("方案核对").scroll_into_view_if_needed()
        shot("scene-" + str(width))
    page.set_viewport_size({"width": 1440, "height": 900})
    mark("reviewed")
    checked.check()
    b("建立项目").click()
    expect(link("继续编辑第 1 版")).to_be_visible()
    mark("created")
    shot("saved")
    url = page.url
    key = parse_qs(urlparse(url).query)["concept"][0]
    first = page.request.get(base + c.b.URL + "/" + key).json()
    assert first["outcome"] == "range"
    page.reload()
    expect(b("查看首版三维")).to_be_enabled()
    mark("reopened")
    shot("reopened")
    with page.expect_download(timeout=125000) as dl:
        b("下载首版依据").click()
    dl.value.save_as(out / "concept.zip")
    mark("downloaded")
    link("继续编辑第 1 版").click()
    expect(b("修订这版")).to_be_enabled()
    shot("editable")
    b("机械详设").click()
    expect(b("保存机械版")).to_be_enabled(timeout=145000)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    expect(field("止挡外伸")).to_have_value("6.675")
    mark("assembly")
    shot("assembly")
    b("返回评审").click()
    b("修订这版").click()
    b("试扩 5.645 mm").click()
    expect(b("核对并保存")).to_be_enabled()
    b("核对并保存").click()
    expect(b("保存评审")).to_be_disabled()
    field("已核对两件的轴向、测量段和定位端").check()
    b("保存评审").click()
    expect(b("下载交接包")).to_be_enabled()
    second = page.request.get(
        base + c.b.URL + "/" + parse_qs(urlparse(page.url).query)["batches"][0]
    ).json()
    assert (
        second["revision"] == 2
        and second["outcome"] == "conditional"
        and second["form"]["base"] == first["ref"]
    )
    mark("revised")
    with page.expect_download(timeout=125000) as dl:
        b("下载交接包").click()
    dl.value.save_as(out / "second.zip")
    page.goto(url)
    expect(link("继续编辑第 2 版")).to_be_visible()
    shot("prior")
    mark("prior")
    assert not errors, errors
    page.close()
    return {
        "cpu": cpu,
        "browser": browser.version,
        "seconds": times,
        "clicks": clicks,
        "first": first,
        "second": second,
    }


if __name__ == "__main__":
    main(run)
