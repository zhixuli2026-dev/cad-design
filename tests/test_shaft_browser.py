"""Pick actual STEP faces and preserve the station's state on both renderers."""

import json
import os
from pathlib import Path

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from server.engine import digest, encoded


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_step_position(workbench):
    page, base, shots, btn, snap, _ = workbench

    def snapshot():
        return [
            page.request.get(base + "/api/projects/" + path).json()
            for path in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    initial = snapshot()
    posts = []

    def capture(request):
        if request.method == "POST":
            posts.append(request.url.split("/api/practice/")[-1])

    page.on("request", capture)
    page.goto(base + "/?practice=1&review=1")
    query = page.get_by_label("查询工位")
    query.fill("轴径一样，测到的是同一段吗？")
    query.press("Enter")
    title = page.locator(".sr-answer h2")
    panel = page.locator(".sr-answer")
    expect(title).to_have_text("先选图样要求的外圆", timeout=60000)
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(panel).to_contain_text("7.303")
    snap("shaft-unassigned")
    page.mouse.click(385, 355)
    expect(title).to_have_text("量程内，P02 测错段", timeout=15000)
    expect(panel).to_contain_text("1.5 至 8 mm")
    expect(panel).to_contain_text("Y 向仍自由")
    page.mouse.click(269, 397)
    expect(panel).to_contain_text("F1 端面 Y -34.5 至 -28 mm", timeout=15000)
    snap("shaft-wrong")
    field = page.get_by_label("试定位 Y", exact=True)
    expect(field).to_have_value("-36")
    field.fill("-44.1")
    expect(btn("试算位置")).to_be_disabled()
    field.fill("-36.75")
    btn("试算位置").click()
    expect(panel).to_contain_text("L3 · Ø32")
    expect(title).to_have_text("量程内，P02 测错段")
    expect(page.get_by_text("6.283", exact=True)).to_have_count(2)
    snap("shaft-same")
    field.fill("-35")
    btn("试算位置").click()
    expect(title).to_have_text("测线贴着台阶或端部")
    page.locator(".sh-try").click()
    expect(title).to_have_text("两束均落在目标段")
    expect(field).to_have_value("-31.25")
    expect(panel).to_contain_text("+3.75")
    btn("核对 P01").click()
    expect(panel).to_contain_text("P01 沿 −X")
    snap("shaft-moved")
    with page.expect_download() as dl:
        btn("导出试算").click()
    path = shots / "reading.json"
    dl.value.save_as(path)
    out = json.loads(path.read_bytes())
    assert digest(encoded(out["study"])) == out["checksum"]
    assert out["study"]["provisional"] and "receipt" not in out["study"]
    assert out["study"]["request"]["offset"] == 4.75
    btn("撤销定位").click()
    expect(title).to_have_text("量程内，P02 测错段")
    expect(field).to_have_value("-36")
    btn("选择外圆 L3").click()
    expect(panel).to_contain_text("-8 至 -3 mm")
    sample = page.get_by_label("来件", exact=True)
    sample.select_option("revision")
    expect(panel).to_contain_text("旧定位失效", timeout=45000)
    expect(page.get_by_label("目标外圆", exact=True)).to_have_value("")
    expect(page.get_by_label("轴向基准", exact=True)).to_have_value("")
    expect(field).to_have_value("0")
    expect(panel).to_contain_text("缺支承")
    snap("shaft-reset")
    btn("选择外圆 L2").click()
    expect(panel).to_contain_text("3 至 8 mm")
    upload = page.get_by_label("选择阶梯轴 STEP")
    source = Path("server/studies/shaft-32-shoulder.step")
    upload.set_input_files(source)
    expect(panel).to_contain_text("旧定位失效", timeout=45000)
    btn("选择外圆 L2").click()
    expect(panel).to_contain_text("-7.5 至 0.5 mm")
    field.fill("2")
    btn("试算位置").click()
    expect(title).to_have_text("台肩侵入支承")
    btn("总装").click()
    snap("shaft-interference")
    upload.set_input_files(
        {"name": "bad.step", "mimeType": "application/octet-stream", "buffer": b"BAD"}
    )
    expect(page.get_by_role("alert")).to_contain_text("旧选择和定位已清空", timeout=30000)
    expect(btn("导出试算")).to_be_disabled()
    btn("重新读取样件").click()
    expect(title).to_have_text("先选图样要求的外圆", timeout=45000)

    def stale(route):
        response = route.fetch()
        content = response.json()
        content["study"]["request"]["basis"] = "1" * 64
        route.fulfill(response=response, json=content)

    page.route("**/api/practice/shaft/solve", stale)
    btn("选择外圆 L1").click()
    expect(page.get_by_role("alert")).to_contain_text("试算依据有变")
    expect(btn("导出试算")).to_be_disabled()
    page.unroute("**/api/practice/shaft/solve")
    btn("返回换型").click()
    expect(btn("Ø32")).to_have_attribute("aria-pressed", "true")
    btn("Ø20").click()
    expect(panel).to_contain_text("量程不足")
    btn("试算").click()
    expect(panel).to_contain_text("试算覆盖")
    page.get_by_label("加入试挡片").check()
    expect(panel).to_contain_text("P02 被挡片遮住")
    btn("接手 STEP 轴").click()
    expect(title).to_have_text("P02 先碰到挡片", timeout=45000)
    expect(panel).to_contain_text("6–15.645")
    btn("选择外圆 L1").click()
    expect(panel).to_contain_text("1.5 至 8 mm")
    expect(page.locator(".sh-try")).to_have_count(0)
    assert set(posts) == {"assessment", "changeover", "shaft/read", "shaft/solve"}
    cpu = page.context.browser.new_page(viewport={"width": 1440, "height": 900})
    cpu.goto(base + "/?practice=1&review=1&changeover&stepped&cpu")
    expect(cpu.locator(".pr-key")).to_contain_text("CPU", timeout=60000)
    cpu.mouse.click(385, 355)
    expect(cpu.locator(".sr-answer h2")).to_contain_text("P02 测错段", timeout=15000)
    cpu.mouse.click(269, 397)
    expect(cpu.locator(".sr-answer")).to_contain_text("F1 端面 Y -34.5 至 -28 mm")
    cpu.locator(".sh-try").click()
    expect(cpu.locator(".sr-answer h2")).to_have_text("两束均落在目标段")
    cpu.get_by_role("button", name="总装", exact=True).click()
    cpu.set_viewport_size({"width": 1024, "height": 740})
    cpu.wait_for_timeout(350)
    cpu.screenshot(path=shots / "shaft-cpu.png", full_page=True)
    cpu.set_viewport_size({"width": 390, "height": 844})
    cpu.get_by_label("来件", exact=True).select_option("narrow")
    expect(cpu.locator(".sr-answer")).to_contain_text("旧定位失效", timeout=45000)
    cpu.get_by_label("目标外圆", exact=True).select_option(index=2)
    expect(cpu.locator(".sr-answer")).to_contain_text("至少需要 3 mm")
    cpu.screenshot(path=shots / "shaft-narrow.png", full_page=True)
    assert cpu.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not cpu.evaluate("localStorage.length")
    cpu.close()
    assert snapshot() == initial
