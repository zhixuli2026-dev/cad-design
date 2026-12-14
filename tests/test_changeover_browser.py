"""Interactive changeover, including edits with no persisted acceptance or inherited approval."""

import json
import os
from time import perf_counter

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from server.engine import digest, encoded


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_changeover(workbench):
    page, base, shots, btn, snap, _ = workbench
    changes, seconds = [], {}

    def inspect(request):
        if request.method == "POST" and "/api/practice/" in request.url:
            changes.append(request.url.split("/practice/")[-1])

    def snapshot():
        return [
            page.request.get(base + "/api/projects/" + path).json()
            for path in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    page.on("request", inspect)
    original = snapshot()
    page.goto(base + "/?practice=1&review=1")
    query = page.get_by_label("查询工位")
    query.fill("检查 Ø20 换型，再把头挪开")
    query.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("未执行操作")
    assert changes == ["assessment"]
    query.fill("支承截面合格，为什么小轴还不能测？保留检测头和基座，能先做什么？")
    start = perf_counter()
    query.press("Enter")
    panel = page.locator(".sr-answer")
    expect(panel.locator("h2")).to_have_text("测线到达，量程不足", timeout=60000)
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(panel).to_contain_text("11.85 mm")
    expect(panel).to_contain_text("5.64401")
    expect(page.locator(".pr-strip")).to_contain_text("外圆 12.461")
    expect(btn("定位 P02")).to_be_visible()
    seconds["entry"] = perf_counter() - start
    snap("small")
    start = perf_counter()
    page.mouse.click(596, 245)
    expect(panel).to_contain_text("发射面 X 22")
    seconds["pick"] = perf_counter() - start
    snap("head")
    btn("定位 P02").click()
    expect(panel).to_contain_text("P02 · Q09")
    expect(page.locator(".pr-strip")).to_contain_text("量程 6 – 10 mm")
    expect(panel).not_to_contain_text("选中件")
    value = page.get_by_label("试算增量")
    value.fill("-6")
    expect(btn("试算")).to_be_disabled()
    assert changes == ["assessment", "changeover"]
    value.fill("5.64401")
    btn("试算").click()
    expect(panel).to_contain_text("超出 0.000004")
    value.fill("5.644014")
    btn("试算").click()
    expect(panel).to_contain_text("临界待核")
    value.fill("5.645")
    start = perf_counter()
    btn("试算").click()
    expect(panel).to_contain_text("试算覆盖")
    seconds["apply"] = perf_counter() - start
    foot = page.locator(".co-adjust")
    expect(foot).to_contain_text("Ø20 覆盖，Ø32 覆盖")
    with page.expect_download() as dl:
        btn("导出试算").click()
    path = shots / "window.json"
    dl.value.save_as(path)
    export = json.loads(path.read_bytes())
    assert digest(encoded(export["trial"])) == export["checksum"]
    assert export["trial"]["provisional"] and "receipt" not in export["trial"]
    snap("expanded")
    btn("整体平移").click()
    expect(foot).to_contain_text("Ø32 未覆盖")
    start = perf_counter()
    btn("Ø32").click()
    expect(page.locator(".pr-strip")).to_contain_text("外圆 6.283")
    expect(panel).to_contain_text("过近")
    seconds["swap"] = perf_counter() - start
    snap("large")
    btn("撤销").click()
    expect(panel).to_contain_text("当前截面与距离均满足")
    btn("±32 μm").click()
    expect(panel).to_contain_text("超出 0.224 μm")
    expect(panel).to_contain_text("量程覆盖，轴高仍超限")
    btn("Ø20").click()
    expect(panel).to_contain_text("12.645")
    page.get_by_label("加入试挡片").check()
    expect(panel).to_contain_text("P02 被挡片遮住")
    expect(page.locator(".pr-strip")).to_contain_text("挡片 3.000")
    btn("试算").click()
    expect(foot).to_contain_text("Ø20 覆盖，Ø32 覆盖")
    expect(panel).to_contain_text("P02 被挡片遮住")
    snap("blocked")
    page.get_by_label("加入试挡片").uncheck()
    expect(panel).to_contain_text("试算覆盖")
    page.get_by_label("假设轴长 72 mm").uncheck()
    expect(panel).to_contain_text("缺轴向依据")
    expect(page.locator(".pr-legend")).to_contain_text("未绘轴件")
    expect(page.locator(".co-table")).not_to_contain_text("12.461")
    btn("撤销").click()
    expect(panel).to_contain_text("仍能排除原量程")
    snap("missing")
    btn("返回整站").click()
    expect(btn("±30 μm")).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".sr-foot")).to_contain_text("Ø32 · 孔距 22 mm")
    btn("孔距 21").click()
    btn("未决事项").click()
    btn("检查 Ø20 换型").click()
    expect(panel).to_contain_text("量程不足")
    expect(page.locator(".pr-sub")).to_contain_text("孔距 21 mm")
    expect(page.get_by_label("假设轴长 72 mm")).to_be_checked()

    def stale(route):
        response = route.fetch()
        content = response.json()
        content["trial"]["conditions"]["diameter"] = 20
        route.fulfill(response=response, json=content)

    page.route("**/api/practice/changeover", stale)
    btn("Ø32").click()
    expect(page.get_by_role("alert")).to_contain_text("条件与当前试算不符")
    expect(btn("导出试算")).to_be_disabled()
    page.unroute("**/api/practice/changeover")
    btn("重读上次条件").click()
    expect(btn("Ø20")).to_have_attribute("aria-pressed", "true")
    expect(panel).to_contain_text("12.461")
    assert set(changes) == {"assessment", "changeover"}
    cpu = page.context.browser.new_page(viewport={"width": 1024, "height": 740})
    cpu.goto(base + "/?practice=1&review=1&changeover&cpu")
    expect(cpu.locator(".pr-key")).to_contain_text("CPU", timeout=30000)
    cpu.get_by_role("button", name="定位 P02").click()
    expect(cpu.locator(".co-scale")).to_contain_text("P02")
    cpu.get_by_role("button", name="总装", exact=True).click()
    cpu.wait_for_timeout(250)
    cpu.screenshot(path=shots / "cpu.png", full_page=True)
    cpu.set_viewport_size({"width": 390, "height": 844})
    cpu.get_by_label("加入试挡片").check()
    expect(cpu.locator(".sr-answer")).to_contain_text("P02 被挡片遮住")
    expect(cpu.locator(".pr-strip")).to_contain_text("挡片 3.000")
    cpu.screenshot(path=shots / "mobile.png", full_page=True)
    assert cpu.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not cpu.evaluate("localStorage.length")
    cpu.close()
    assert snapshot() == original
    (shots / "gestures.json").write_bytes(encoded({"seconds": seconds, "posts": changes}) + b"\n")
