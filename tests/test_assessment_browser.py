"""Reuse the isolated synthetic workbench. Cross-browser review must not import an approval."""

import json
import os
from time import perf_counter

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from server import assessment
from server.engine import encoded


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_station_review(workbench, monkeypatch, tmp_path):
    page, base, shots, btn, snap, _ = workbench
    times = {}
    requests = []
    page.on(
        "request",
        lambda r: (
            requests.append(r.url.split("/practice")[-1]) if "/api/practice" in r.url else None
        ),
    )

    def state():
        return [
            page.request.get(base + "/api/projects/" + route).json()
            for route in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    before = state()
    started = perf_counter()
    page.goto(base + "/?practice=1")
    btn("整站评审").click()
    panel = page.locator(".sr-panel")
    answer = panel.locator(".sr-answer")
    field = page.get_by_label("查询工位")

    def query(q):
        field.fill(q)
        field.press("Enter")

    expect(answer).to_contain_text("两种轴件都满足", timeout=60000)
    times["entry"] = perf_counter() - started
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(answer).to_contain_text("3.740 μm")
    expect(answer).to_contain_text("1.776 μm")
    snap("review-station")
    query("这台工位两种规格分别能满足哪些要求，固定孔距改了要重查什么？")
    expect(answer).to_contain_text("560.05")
    query("孔距改了要重查什么？再把头挪开")
    expect(panel.get_by_role("alert")).to_contain_text("未执行操作")
    btn("规格覆盖").click()
    page.wait_for_timeout(300)
    start = perf_counter()
    page.mouse.click(406, 361)
    expect(answer.locator("h2")).to_have_text("Ø32 轴件")
    times["pick"] = perf_counter() - start
    expect(answer).to_contain_text("59.906598")
    query("改它会影响什么？")
    expect(answer).to_contain_text("工件是输入边界")
    expect(page.locator(".pr-legend")).to_contain_text("已选 · Ø32 轴件")
    snap("review-pick")
    page.mouse.click(566, 515)
    expect(answer.locator("h2")).to_have_text("紧固件 −Y")
    expect(answer).to_contain_text("Y = -11")
    query("这个位置改了要重查什么")
    expect(answer).to_contain_text("对应总装 Y = -11")
    page.mouse.click(603, 500)
    expect(answer.locator("h2")).to_have_text("紧固件 +Y")
    expect(answer).to_contain_text("Y = 11")
    page.get_by_label("按零件查依据").select_option("driver0")
    expect(page.locator(".pr-legend")).to_contain_text("装入工具 −Y")
    expect(answer).to_contain_text("起点侵入 2 mm")
    query("P02 量程够吗？")
    expect(btn("P02").first).to_have_attribute("aria-pressed", "true")
    expect(answer).to_contain_text("0.1833")
    expect(answer).to_contain_text("检测方案 Q09")
    snap("review-ray")
    btn("±32 μm").click()
    query("Ø20 能检测吗？")
    expect(panel).to_contain_text("Ø32 轴高超出 0.224 μm")
    expect(answer).to_contain_text("Ø20 缺对应工位")
    with page.expect_popup() as other:
        page.get_by_role("link", name="打开 Ø20 截面试算").click()
    cut = other.value
    expect(cut.locator(".band.picked")).to_contain_text("Ø20")
    expect(cut.locator("input[type=range]")).to_have_value("32")
    cut.close()
    query("Ø32 轴高合格吗")
    expect(answer).to_contain_text("60.100224")
    expect(answer).to_contain_text("120°")
    snap("review-section")
    query("材料和工艺定了吗")
    expect(answer).to_contain_text("实际负责人及会签状态未提供")
    start = perf_counter()
    btn("孔距 21").click()
    expect(answer).to_contain_text("126.785")
    expect(page.locator(".pr-strip")).to_contain_text("Y ±10.5")
    times["switch"] = perf_counter() - start
    snap("review-pitch")
    with page.expect_download() as saved:
        btn("导出评审").click()
    path = shots / "review.json"
    saved.value.save_as(path)
    raw = json.loads(path.read_bytes())
    assert raw["pitch"] == 21 and raw["microns"] == 32 and "confirmed" not in raw
    assert requests == ["", "/assessment"]
    start = perf_counter()
    btn("转到装入复验").click()
    accept = btn("确认重建并核查 · 孔距 21，工具 13 mm")
    expect(accept).to_be_visible()
    times["toPlan"] = perf_counter() - start
    assert requests[-1] == "/plan" and "/check" not in requests
    expect(page.locator(".pr-foot")).to_contain_text("Ø32 轴高仍超限")
    snap("review-handoff")
    start = perf_counter()
    accept.click()
    expect(page.locator(".pr-proof")).to_contain_text("本次限定核查通过", timeout=180000)
    times["check"] = perf_counter() - start
    assert requests.count("/check") == 1
    expect(page.locator(".pr-foot")).to_contain_text("Ø32 轴高仍超限")
    btn("整站评审").click()
    expect(panel).to_contain_text("本次重建与留样一致")
    expect(panel).to_contain_text("超出 0.224 μm")
    snap("review-rechecked")
    btn("孔距 22").click()
    expect(panel).not_to_contain_text("本次重建与留样一致")
    btn("孔距 21").click()
    expect(panel).to_contain_text("历史结果 · 待复验")
    # Entirely new context with no access to the earlier localStorage.
    cpu = page.context.browser.new_page(viewport={"width": 1024, "height": 740})
    cpu.on("pageerror", lambda exc: pytest.fail(str(exc)))
    cpu.goto(base + "/?practice=1&review=1&cpu")
    expect(cpu.locator(".pr-key")).to_contain_text("CPU")
    assert cpu.evaluate("localStorage.length") == 0
    upload = cpu.get_by_label("选择工位评审记录")
    start = perf_counter()
    upload.set_input_files(path)
    expect(cpu.locator(".sr-foot")).to_contain_text("已重开评审条件")
    times["restore"] = perf_counter() - start
    expect(cpu.locator(".sr-panel")).to_contain_text("超出 0.224 μm")
    expect(cpu.locator(".sr-foot")).to_contain_text("历史结果 · 待复验")
    assert cpu.evaluate("document.documentElement.scrollWidth<=innerWidth")
    cpu.set_viewport_size({"width": 390, "height": 844})
    cpu.wait_for_timeout(350)
    cpu.screenshot(path=shots / "review-cpu.png", full_page=True)
    assert cpu.evaluate("document.documentElement.scrollWidth<=innerWidth")
    upload.set_input_files(
        {
            "name": "wrong.json",
            "mimeType": "application/json",
            "buffer": encoded({**raw, "pitch": 22}),
        }
    )
    expect(cpu.get_by_role("alert")).to_contain_text("原评审未替换")
    expect(cpu.get_by_role("button", name="导出评审")).to_be_disabled()
    cpu.get_by_role("button", name="回到原评审").click()
    expect(cpu.locator(".sr-foot")).to_contain_text("孔距 21 mm")
    upload.set_input_files(path)
    expect(cpu.locator(".sr-foot")).to_contain_text("已重开评审条件")
    cpu.close()
    # Render degraded evidence without deleting or touching any actual fixture.
    monkeypatch.setattr(assessment, "ROOT", tmp_path / "absent")
    page.reload()
    btn("整站评审").click()
    expect(panel.get_by_role("alert")).to_contain_text("暂停导出")
    expect(btn("导出评审")).to_be_disabled()
    expect(answer).to_contain_text("缺记录")
    btn("孔距影响").click()
    expect(answer).not_to_contain_text("126.785")
    assert state() == before
    (shots / "review-browser.json").write_bytes(
        encoded({"seconds": times, "requests": requests}) + b"\n"
    )
