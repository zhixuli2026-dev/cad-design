"""Chromium. Begin without saved projects, select in 3D and hand the new design over."""

import json
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect

from .profile_workpiece import main
from .station_cases import BRIEF, REASON, TITLE, URL, digest, samples


def run(browser, base, out, cpu, *, full=True):
    raw = samples()
    errors = []
    times = {}
    route = base + "/?practice=1&records=" + ("&cpu" if cpu else "")

    def fresh():
        p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p.on("pageerror", lambda exc: errors.append(str(exc)))
        p.set_default_timeout(90000)
        return p

    page = fresh()

    def btn(label):
        return page.get_by_role("button", name=label, exact=True)

    def field(text):
        return page.get_by_label(text, exact=True)

    def image(key):
        page.wait_for_timeout(350)
        page.screenshot(path=out / ("first-" + key + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), key

    def elapsed(label, t):
        page.evaluate(
            "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(1))))"
        )
        times[label] = round(perf_counter() - t, 4)
        print(label, times[label], flush=True)

    def load(source, name="选择本机 STEP"):
        with page.expect_file_chooser() as opened:
            btn(name).click()
        opened.value.set_files(
            {
                "name": "研发样件 · 轴类零件 04001 · 上游输入.step",
                "mimeType": "application/octet-stream",
                "buffer": source,
            }
        )

    def list_items():
        return page.request.get(base + URL).json()["items"]

    page.goto(route)
    expect(btn("新建检测工位")).to_be_enabled()
    assert list_items() == []
    image("empty")
    for width in (390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), width
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("新建检测工位").click()
    image("intake")
    text = page.locator("#st-brief")
    if full:
        text.fill("测L4，不许改止挡")
        load(raw["C"])
        expect(page.get_by_role("alert")).to_contain_text("未能完整理解", timeout=15000)
        image("unknown")
    text.fill(BRIEF)
    t = perf_counter()
    load(raw["C"], "重新选择 STEP" if full else "选择本机 STEP")
    expect(btn("测量段 L4")).to_be_enabled(timeout=35000)
    elapsed("file", t)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    assert not btn("采纳为首版").count()
    image("choose")
    t = perf_counter()
    page.mouse.click(620, 327)
    expect(btn("测量段 L4")).to_have_attribute("aria-pressed", "true", timeout=4500)
    elapsed("select", t)
    t = perf_counter()
    btn("试算工位").click()
    expect(btn("采纳为首版")).to_be_enabled(timeout=35000)
    expect(page.locator(".st-decision")).to_contain_text("17.425")
    elapsed("proposal", t)
    image("proposal")
    if full:
        field("指定套筒外径").fill("13")
        btn("试算工位").click()
        expect(page.locator(".st-decision")).to_contain_text("工具空间")
        assert not btn("采纳为首版").count()
        image("tools")
        btn("撤销试改").click()
        expect(btn("采纳为首版")).to_be_enabled()
        field("锁定外伸").fill("7")
        btn("试算工位").click()
        expect(page.locator(".st-decision")).to_contain_text("超出了可用范围")
        assert not btn("采纳为首版").count()
        image("hardpoint")
        btn("撤销试改").click()
    field("锁定外伸").fill("17.2")
    t = perf_counter()
    btn("试算工位").click()
    expect(btn("采纳为首版")).to_be_enabled()
    expect(page.locator(".st-decision")).to_contain_text("1.95 mm")
    elapsed("edit", t)
    image("edited")
    assert list_items() == []
    for width in (820, 390, 320):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), width
        assert btn("采纳为首版").evaluate("el=>el.getBoundingClientRect().right<=window.innerWidth")
        if width == 390:
            image("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("采纳为首版").click()
    field("方案名").fill(TITLE)
    field("设计依据").fill(REASON)
    field("待确认").fill("核实靠紧效果与量具重复性")
    expect(btn("确认采纳并保存")).to_be_disabled()
    page.get_by_role("checkbox").check()
    image("confirm")
    if full:

        def lose(reply):
            res = reply.fetch(timeout=180000)
            assert res.ok and not res.json()["replayed"]
            reply.fulfill(status=503, json={"detail": "回执丢失。"})

        page.route("**/records/files/create", lose)
        btn("确认采纳并保存").click()
        expect(page.get_by_role("alert")).to_contain_text("原样重试", timeout=180000)
        image("retry")
        page.unroute("**/records/files/create")
    t = perf_counter()
    btn("原样重试" if full else "确认采纳并保存").click()
    expect(page.locator(".wc-note")).to_contain_text("首版委托与来件", timeout=90000)
    elapsed("retry" if full else "save", t)
    image("saved")
    assert len(list_items()) == 1 and list_items()[0]["revision"] == 1
    record = page.request.get(base + URL + "/" + list_items()[0]["ref"]["id"]).json()
    assert record["start"]["report"]["query"]["brief"] == BRIEF
    assert record["dependencies"]["files"]["workpiece.step"] == digest(raw["C"])
    assert "研发样件" not in json.dumps(record, ensure_ascii=False)
    link = page.url
    page.close()
    page = fresh()
    page.goto(link)
    expect(btn("复核并继续设计")).to_be_enabled()
    t = perf_counter()
    btn("复核并继续设计").click()
    expect(btn("导出固定件")).to_be_enabled()
    elapsed("reopen", t)
    image("reopen")
    t = perf_counter()
    with page.expect_download(timeout=210000) as dl:
        btn("导出固定件").click()
    dl.value.save_as(out / "first.zip")
    elapsed("download", t)
    with ZipFile(out / "first.zip") as z:
        assert json.loads(z.read("study.json")) == record["report"]
    page.close()
    page = fresh()
    page.goto(link)
    expect(btn("评估工件换版")).to_be_enabled()
    btn("评估工件换版").click()
    expect(btn("选择本机 STEP")).to_be_enabled()
    load(raw["D"])
    expect(btn("选择新版 L2")).to_be_enabled(timeout=90000)
    page.get_by_role("checkbox", name="确认此安装方向与图样相符").check()
    btn("选择新版 L2").click()
    btn("确认 L2 与 F1，复算").click()
    expect(page.locator(".wc-panel h1")).to_have_text("需重建止挡", timeout=90000)
    expect(page.locator(".wc-panel")).to_contain_text("首版指定外伸")
    expect(page.locator(".wc-panel")).to_contain_text("6.3")
    image("change")
    btn("采纳换件…").click()
    consent = page.get_by_role("checkbox", name="确认新版允许改变首版指定的外伸尺寸")
    expect(consent).not_to_be_checked()
    assert consent.evaluate("e=>e.required && !e.checkValidity()")
    btn("取消").click()
    btn("不采纳").click()
    expect(btn("评估工件换版")).to_be_enabled()
    assert not errors and len(list_items()) == 1
    page.close()
    return {"version": browser.version, "cpu": cpu, "seconds": times, "first": record}


if __name__ == "__main__":
    main(run)
