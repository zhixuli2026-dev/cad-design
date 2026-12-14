"""A picked end face, opposite-end proposal, missed land and physical candidate export."""

import base64
import json
import os
from io import BytesIO
from zipfile import ZipFile

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from server.engine import digest


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_propose_end_fence(workbench):
    page, base, shots, btn, snap, _ = workbench

    def snapshot():
        return [
            page.request.get(base + "/api/projects/" + p).json()
            for p in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    original = snapshot()
    page.set_default_timeout(90000)
    posts = []

    def observe(r):
        if r.method == "POST":
            posts.append(r.url.split("/api/practice/")[-1])

    page.on("request", observe)
    url = base + "/?practice=1&review=1&changeover&stepped"
    page.goto(url)
    expect(page.locator(".sh-profile")).to_be_visible(timeout=90000)
    expect(btn("设计止挡")).to_be_disabled()
    page.mouse.click(385, 355)
    panel = page.locator(".sr-answer")
    expect(panel).to_contain_text("量程内，P02 测错段", timeout=15000)
    page.mouse.click(269, 397)
    expect(panel).to_contain_text("F1 端面 Y -34.5 至 -28 mm", timeout=15000)
    btn("设计止挡").click()
    title = panel.locator("h2")
    expect(title).to_have_text("可重建止挡候选", timeout=30000)
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(panel).to_contain_text("2.15 至 7 mm")
    field = page.get_by_label("止挡外伸量", exact=True)
    send = page.get_by_label("止挡试改指令")
    build = btn("重建并导出")
    expect(field).to_have_value("7.425")
    expect(page.locator(".pr-probe text")).to_have_text("F1 · 接触")
    snap("fence-web")
    page.mouse.click(338, 407)
    expect(panel).to_contain_text("止挡 · 接口依据")
    expect(panel).to_contain_text("Ø4.2")
    snap("fence-pick")
    btn("止挡单件").click()
    snap("fence-part")
    btn("定位区").click()
    before = posts.copy()
    send.fill("外伸改为 9 mm，顺便修改基座")
    send.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("未执行")
    expect(build).to_be_disabled()
    assert posts == before
    send.fill("外伸改为 10.5 mm")
    send.press("Enter")
    expect(title).to_have_text("公称命中，极限测错段", timeout=20000)
    expect(panel).to_contain_text("还差 0.65 mm")
    expect(build).to_be_disabled()
    btn("−Y 极限").click()
    expect(panel).to_contain_text("L2 · Ø30")
    expect(panel).to_contain_text("-0.15")
    snap("fence-wrong")
    btn("+Y 极限").click()
    expect(page.locator(".pr-probe text")).to_have_text("F1 · 离挡")
    btn("试用区间中点 · 7.425 mm").click()
    expect(field).to_have_value("7.425", timeout=20000)
    field.fill("20.01")
    expect(btn("试改并复算")).to_be_disabled()
    expect(build).to_be_disabled()
    btn("取消输入").click()
    panel.locator(".fe-budget summary").click()
    page.get_by_label("安装残差", exact=True).fill("200")
    expect(build).to_be_disabled()
    btn("试改并复算").click()
    expect(panel).to_contain_text("2.25 至 6.9 mm", timeout=20000)
    btn("撤销试改").click()
    expect(panel).to_contain_text("2.15 至 7 mm", timeout=20000)
    btn("+Y 端 F4").click()
    expect(field).to_have_value("16.925", timeout=20000)
    expect(panel).to_contain_text("保留当前选端")
    btn("总装").click()
    snap("fence-right")
    page.get_by_label("安装空间", exact=True).select_option("none")
    expect(panel).to_contain_text("这一端没有安装条件", timeout=20000)
    expect(build).to_be_disabled()
    expect(btn("止挡单件")).to_be_disabled()
    btn("撤销试改").click()
    expect(field).to_have_value("16.925")
    expect(title).to_have_text("可重建止挡候选", timeout=20000)
    btn("−Y 端 F1").click()
    expect(field).to_have_value("7.425", timeout=20000)
    with (
        page.expect_download(timeout=140000) as dl,
        page.expect_response("**/fence/generate", timeout=140000) as response,
    ):
        build.click()
    target = shots / "browser-fence.zip"
    dl.value.save_as(target)
    returned = response.value.json()
    assert base64.b64decode(returned["archive"]) == target.read_bytes()
    assert digest(target.read_bytes()) == returned["sha256"]
    with ZipFile(BytesIO(target.read_bytes())) as z:
        assert json.loads(z.read("checks.json"))["placement"]["rotateZ"] == 180
        assert json.loads(z.read("study.json"))["reach"] == 7.425
    expect(panel).to_contain_text("顶面接触 216 mm²")
    snap("fence-built")

    def stale(route):
        result = route.fetch()
        data = result.json()
        data["report"]["request"]["trial"]["sha256"] = "b" * 64
        route.fulfill(response=result, json=data)

    page.route("**/fence/plan", stale)
    field.fill("8")
    btn("试改并复算").click()
    expect(page.get_by_role("alert")).to_contain_text("试算条件不一致", timeout=20000)
    expect(build).to_be_disabled()
    page.unroute("**/fence/plan")
    btn("返回轴段").click()
    expect(panel).to_contain_text("F1 端面 Y -34.5 至 -28 mm")
    page.get_by_label("来件", exact=True).select_option("shoulder")
    expect(panel).to_contain_text("旧定位失效", timeout=45000)
    expect(btn("设计止挡")).to_be_disabled()
    btn("选择外圆 L2").click()
    expect(panel).to_contain_text("-7.5 至 0.5 mm", timeout=15000)
    page.get_by_label("轴向基准", exact=True).select_option(index=1)
    expect(panel).to_contain_text("F1 端面 Y", timeout=15000)
    btn("设计止挡").click()
    expect(title).to_have_text("装入时台肩干涉", timeout=20000)
    btn("落座前").click()
    expect(panel).to_contain_text("台肩侵入支承")
    snap("fence-entry")
    assert set(posts) == {
        "assessment",
        "changeover",
        "shaft/read",
        "shaft/solve",
        "fence/plan",
        "fence/generate",
    }
    assert posts.count("fence/generate") == 1
    cpu = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    cpu.goto(url + "&fence&cpu")
    expect(cpu.locator(".fe-axis")).to_be_visible(timeout=90000)
    expect(cpu.locator(".pr-key")).to_contain_text("CPU")
    cpu.mouse.click(338, 407)
    expect(cpu.locator(".sr-answer")).to_contain_text("止挡 · 接口依据")
    cpu.set_viewport_size({"width": 1024, "height": 740})
    cpu.get_by_role("button", name="总装", exact=True).click()
    cpu.wait_for_timeout(350)
    cpu.screenshot(path=shots / "fence-cpu.png", full_page=True)
    cpu.set_viewport_size({"width": 390, "height": 844})
    cpu.get_by_label("止挡外伸量", exact=True).fill("10.5")
    cpu.get_by_role("button", name="试改并复算").click()
    expect(cpu.locator(".sr-answer")).to_contain_text("极限测错段", timeout=20000)
    cpu.get_by_role("button", name="−Y 极限", exact=True).click()
    cpu.wait_for_timeout(350)
    cpu.screenshot(path=shots / "fence-narrow.png", full_page=True)
    assert cpu.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not cpu.evaluate("localStorage.length")
    cpu.close()
    assert original == snapshot()
