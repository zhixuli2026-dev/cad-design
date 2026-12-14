"""Operate the retainer from the existing fence, including dismantling and stale proposals."""

import base64
import json
import os
from io import BytesIO
from zipfile import ZipFile

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from server.engine import digest


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_retainer(workbench):
    page, base, shots, btn, snap, _ = workbench
    page.set_default_timeout(90000)

    def snapshot():
        return [
            page.request.get(base + "/api/projects/" + p).json()
            for p in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    original = snapshot()
    posts = []
    page.on(
        "request",
        lambda r: posts.append(r.url.split("/api/practice/")[-1]) if r.method == "POST" else None,
    )
    url = base + "/?practice=1&review=1&changeover&stepped&fence"
    page.goto(url)
    expect(btn("验证固定")).to_be_enabled(timeout=90000)
    btn("验证固定").click()
    panel = page.locator(".sr-answer")
    title = panel.locator("h2")
    send = page.get_by_label("固定试改指令")
    build = btn("导出固定件")
    expect(title).to_have_text("可试装固定件", timeout=45000)
    expect(panel).to_contain_text("9.9 至 12.7 mm")
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(page.locator(".rt-path")).to_contain_text("A · 平端贴底")
    snap("retainer-web")
    page.mouse.click(425, 408)
    expect(panel).to_contain_text("套筒 A · 接口依据", timeout=10000)
    snap("retainer-tool")
    page.mouse.click(545, 385)
    expect(panel).to_contain_text("螺钉 B · 接口依据")
    snap("retainer-screw")
    btn("拆卸").click()
    btn("总装").click()
    expect(page.locator(".rt-path")).to_contain_text("先移开工件")
    snap("retainer-work")
    btn("下一步").click()
    expect(page.locator(".rt-path")).to_contain_text("准备松开")
    btn("下一步").click()
    expect(page.locator(".rt-path")).to_contain_text("B · 引入套筒")
    slider = page.get_by_label("装卸步骤")
    slider.press("End")
    expect(page.locator(".rt-path")).to_contain_text("止挡取出")
    snap("retainer-off")
    btn("装入").click()
    slider.press("Home")
    expect(page.locator(".rt-path")).to_contain_text("夹口退开")
    btn("下方接口").click()
    before = list(posts)
    send.fill("同时操作，顺便修改原基座")
    send.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("未执行")
    expect(build).to_be_disabled()
    assert posts == before
    send.fill("两处同时操作")
    send.press("Enter")
    expect(panel).to_contain_text("重叠 1 mm", timeout=30000)
    expect(build).to_be_disabled()
    snap("retainer-conflict")
    btn("试用套筒外径 11.5 mm").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    expect(page.get_by_label("套筒外径", exact=True)).to_have_value("11.5")
    expect(btn("同时操作")).to_have_attribute("aria-pressed", "true")
    snap("retainer-both")
    btn("撤销试改").click()
    expect(panel).to_contain_text("重叠 1 mm", timeout=30000)
    btn("撤销试改").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    length = page.get_by_label("杆长", exact=True)
    length.fill("16.1")
    expect(btn("复算")).to_be_disabled()
    expect(build).to_be_disabled()
    length.fill("9")
    btn("复算").click()
    expect(title).to_contain_text("杆长不足", timeout=30000)
    btn("试用杆长 11 mm").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    send.fill("台面退让改为 10 mm")
    send.press("Enter")
    expect(title).to_contain_text("被台面挡住", timeout=30000)
    expect(build).to_be_disabled()
    snap("retainer-table")
    btn("撤销试改").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    panel.locator(".fe-budget summary").click()
    page.get_by_label("单端无效段", exact=True).fill("1")
    btn("复算").click()
    expect(title).to_contain_text("有效接合长度不足", timeout=30000)
    expect(panel).to_contain_text("杆长上下限没有交集")
    expect(build).to_be_disabled()
    snap("retainer-thread")
    btn("撤销试改").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    page.get_by_label("副本孔型").select_option("pilot")
    expect(title).to_contain_text("底孔", timeout=30000)
    expect(build).to_be_disabled()
    btn("撤销试改").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    page.get_by_label("下方净深", exact=True).fill("30")
    btn("复算").click()
    expect(title).to_contain_text("退出空间", timeout=30000)
    snap("retainer-floor")
    btn("撤销试改").click()
    expect(build).to_be_enabled(timeout=30000)
    page.get_by_label("下方净深", exact=True).fill("30.201")
    btn("复算").click()
    btn("试用杆长 9.9 mm").click()
    expect(title).to_have_text("可试装固定件", timeout=30000)
    expect(length).to_have_value("9.9")
    expect(build).to_be_enabled()
    snap("retainer-micron")
    btn("撤销试改").click()
    expect(title).to_contain_text("退出空间", timeout=30000)
    btn("撤销试改").click()
    expect(build).to_be_enabled(timeout=30000)
    expect(length).to_have_value("11")
    panel.locator(".fe-budget summary").click()
    with (
        page.expect_download(timeout=180000) as dl,
        page.expect_response("**/retainer/generate", timeout=180000) as response,
    ):
        build.click()
    target = shots / "browser-retainer.zip"
    dl.value.save_as(target)
    raw = target.read_bytes()
    pack = response.value.json()
    assert digest(raw) == pack["sha256"] and raw == base64.b64decode(pack["archive"])
    with ZipFile(BytesIO(raw)) as z:
        assert json.loads(z.read("manifest.json"))["stem"] == 11
        assert json.loads(z.read("checks.json"))["screws"][1]["xyz"] == [6, -19.5, 9]
    expect(panel).to_contain_text("已核对并导出")
    snap("retainer-built")

    def stale(route):
        result = route.fetch()
        data = result.json()
        data["report"]["request"]["parent"]["expected"] = "0" * 64
        route.fulfill(response=result, json=data)

    page.route("**/retainer/plan", stale)
    length.fill("12")
    btn("复算").click()
    expect(page.get_by_role("alert")).to_contain_text("固定条件与当前止挡不符", timeout=40000)
    expect(build).to_be_disabled()
    page.unroute("**/retainer/plan")
    btn("返回止挡").click()
    btn("+Y 端 F4").click()
    expect(page.get_by_label("止挡外伸量", exact=True)).to_have_value("16.925", timeout=40000)
    btn("验证固定").click()
    expect(panel).to_contain_text("按 F4 定位", timeout=30000)
    snap("retainer-right")
    btn("返回止挡").click()
    page.get_by_label("止挡外伸量", exact=True).fill("13.5")
    btn("试改并复算").click()
    expect(title).to_contain_text("极限测错段", timeout=30000)
    expect(btn("验证固定")).to_be_disabled()
    assert posts.count("retainer/generate") == 1
    assert set(posts) == {
        "assessment",
        "changeover",
        "shaft/read",
        "shaft/solve",
        "fence/plan",
        "retainer/plan",
        "retainer/generate",
    }
    cpu = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    cpu.goto(url + "&hold&cpu")
    expect(cpu.locator(".rt-path")).to_be_visible(timeout=90000)
    expect(cpu.locator(".pr-key")).to_contain_text("CPU")
    cpu.mouse.click(425, 408)
    expect(cpu.locator(".sr-answer")).to_contain_text("套筒 A · 接口依据", timeout=15000)
    cpu.set_viewport_size({"width": 1024, "height": 740})
    cpu.get_by_role("button", name="仰视", exact=True).click()
    cpu.wait_for_timeout(450)
    cpu.screenshot(path=shots / "retainer-cpu.png", full_page=True)
    cpu.set_viewport_size({"width": 390, "height": 844})
    cpu.get_by_role("button", name="下方接口", exact=True).click()
    cpu.get_by_role("button", name="同时操作", exact=True).click()
    expect(cpu.locator(".sr-answer")).to_contain_text("重叠 1 mm", timeout=30000)
    assert cpu.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    cpu.wait_for_timeout(450)
    cpu.screenshot(path=shots / "retainer-narrow.png", full_page=True)
    cpu.close()
    assert snapshot() == original
