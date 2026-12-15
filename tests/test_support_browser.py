"""Real user gestures against a private, disposable workspace."""

import json
import os
import time
from pathlib import Path
from threading import Thread
from uuid import uuid4

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dev import find_cli, isolated, unused_port
from scripts.check_task import compare
from scripts.verify_support import verify
from server.api import create_app


@pytest.fixture
def workbench(tmp_path, monkeypatch):
    find_cli()
    monkeypatch.delenv("CAD_ENABLE_DEEPSEEK", raising=False)
    port = unused_port()
    base = f"http://127.0.0.1:{port}"
    shots = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path / "screens"))
    shots.mkdir(parents=True, exist_ok=True)
    with isolated(tmp_path / "db", temporary=True) as settings:
        server = uvicorn.Server(
            uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
        )
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started or not thread.is_alive():
                    break
                time.sleep(0.25)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.set_default_timeout(45000)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))

                def btn(text):
                    return page.get_by_role("button", name=text, exact=True)

                def snap(name):
                    page.wait_for_timeout(350)
                    page.screenshot(path=str(shots / (name + ".png")), full_page=True)

                def checkrev(rev):
                    expect(page.locator(".seats code")).to_have_text(f"V{rev:02}", timeout=40000)

                yield page, base, shots, btn, snap, checkrev
                assert not errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_support_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench
    page.goto(base)
    btn("L 形安装支架").click()
    page.get_by_role("link", name="换型支承座", exact=True).click()
    checkrev(1)
    expect(page.locator(".seat-stage canvas")).to_be_visible()
    snap("support")
    page.locator(".seat-tree>button").first.click()
    expect(page.locator(".scope-text")).to_contain_text("Ø20")
    btn("显示工位").click()
    page.get_by_label("工位设计委托").fill("偏差改为 ±0.032 mm，先查影响")
    btn("发送委托").click()
    expect(page.locator(".seat-conclusion")).to_contain_text("只改 Ø32", timeout=25000)
    expect(page.locator(".seat-results")).to_contain_text("超出 0.224 μm")
    expect(btn("采用修改")).to_have_count(0)
    snap("support-impact")
    page.get_by_label("锁定共角").check()
    btn("只查影响").click()
    expect(page.locator(".seat-conclusion")).to_contain_text("均不能同时满足", timeout=20000)
    expect(btn("生成三维候选")).to_have_count(0)
    page.get_by_label("锁定共角").uncheck()
    btn("只查影响").click()
    btn("生成三维候选").click()
    btn("原版").click()
    expect(btn("采用修改")).to_be_disabled()
    btn("候选").click()
    expect(btn("采用修改")).to_be_enabled()
    snap("support-preview")
    btn("取消").click()
    checkrev(1)
    page.locator("#deviation").fill("0.032")
    btn("手动设计").click()
    page.locator("#angle").select_option("120")
    page.locator("#height").fill("41.54")
    btn("试改 Ø32").click()
    expect(page.get_by_role("alert")).to_contain_text("轴高超限", timeout=20000)
    page.locator("#height").fill("41.53")
    btn("试改 Ø32").click()
    btn("采用修改").click()
    checkrev(2)
    page.reload()
    checkrev(2)
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    btn("装卸检查").click()
    btn("1").click()
    expect(page.locator(".seat-panel")).to_contain_text("包围盒重叠，实体分离")
    page.get_by_label("加入模拟邻件").check()
    btn("32").click()
    expect(page.locator(".seat-panel")).to_contain_text("中途干涉")
    expect(page.locator(".seat-obstruction line")).to_have_count(12)
    snap("support-path")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    file = shots / "support-v02.zip"
    download.value.save_as(file)
    assert verify(file)[-1][3] == 41.53
    btn("边界件").click()
    page.get_by_label("选择登记的 STEP").set_input_files(
        {
            "name": "broken.step",
            "mimeType": "application/step",
            "buffer": b"ISO-10303-21;broken",
        }
    )
    expect(page.get_by_role("alert")).to_contain_text("未登记或已损坏")
    page.get_by_label("选择登记的 STEP").set_input_files("server/heads/head-B.step")
    btn("取消比较").wait_for()
    expect(page.locator(".seat-panel")).to_contain_text("126.663 mm³")
    expect(page.locator(".seat-panel")).to_contain_text("384 mm³")
    expect(page.locator(".seat-obstruction line")).to_have_count(12)
    expect(btn("采用检测头 B")).to_be_disabled()
    btn("当前 · 检测头 A").click()
    expect(page.locator(".seat-panel")).to_contain_text("包围盒重叠，实体分离")
    btn("发布 · B 版").click()
    btn("看背侧").click()
    snap("head-B")
    btn("选中检测头").click()
    expect(page.locator(".scope-text")).to_contain_text("检测头 B · 受保护")
    btn("取消比较").click()
    checkrev(2)
    page.get_by_label("工位设计委托").fill("先查检测头 B 版影响")
    btn("发送委托").click()
    btn("轴件抬高 0 mm").wait_for()
    btn("采用检测头 B").wait_for()
    for travel in (0, 64):
        btn(f"轴件抬高 {travel} mm").click()
        expect(page.locator(".seat-panel")).to_contain_text("检测头间隙")
    btn("轴件抬高 32 mm").click()
    page.get_by_label("仅接收边界，保持装卸受阻").check()
    btn("当前 · 检测头 A").click()
    expect(btn("采用检测头 B")).to_be_disabled()
    btn("发布 · B 版").click()
    btn("采用检测头 B").click()
    checkrev(3)
    page.reload()
    checkrev(3)
    expect(page.locator(".head-warning")).to_contain_text("Ø32 装卸受阻")
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    btn("装卸检查").click()
    btn("32").click()
    expect(page.locator(".seat-panel")).to_contain_text("126.663 mm³")
    snap("head-accepted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    handoff = shots / "boundary-v03.zip"
    download.value.save_as(handoff)
    assert verify(handoff)[-1][3] == 41.53
    btn("试算绕让").click()
    page.get_by_label("工位设计委托").fill("净空 1 mm，先查 Ø32 取轴绕让")
    btn("发送委托").click()
    expect(btn("采用绕让")).to_be_enabled(timeout=20000)
    expect(page.locator(".route-result")).to_contain_text("公称扫掠达标")
    expect(page.locator(".route-trace circle")).to_have_count(6)
    expect(page.locator(".route-progress")).to_contain_text("ΔY -10")
    snap("route-plan")
    btn("直上 · 64 mm").click()
    expect(btn("采用绕让")).to_be_disabled()
    expect(page.locator(".route-result")).to_contain_text("扫掠交叠 128 mm³")
    expect(page.locator(".route-view")).to_contain_text("触及折边")
    snap("route-direct")
    page.get_by_label("沿路径查看位置").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".route-view")).to_contain_text("触及折边")
    btn("取出").click()
    expect(page.locator(".route-touch")).to_have_count(0)
    btn("绕让 · 84 mm").click()
    btn("取出").click()
    expect(page.locator(".route-progress")).to_contain_text("ΔY 0　ΔZ 64")
    btn("落座").click()
    expect(page.locator(".route-progress")).to_contain_text("ΔY 0　ΔZ 0")
    btn("定位上提段").click()
    expect(page.locator(".route-progress")).to_contain_text("ΔY -10　ΔZ 2")
    page.get_by_label("让位 −Y").fill("8")
    expect(btn("采用绕让")).to_have_count(0)
    btn("按手改复核").click()
    expect(btn("采用绕让")).to_be_disabled()
    expect(page.locator(".route-result")).to_contain_text("非预期接触")
    snap("route-contact")
    page.get_by_label("目标净空").fill("0.5")
    page.get_by_label("让位 −Y").fill("8.3")
    btn("按手改复核").click()
    expect(page.locator(".route-result")).to_contain_text("最小间隙 0.300 mm，尚缺 0.200 mm")
    expect(btn("采用绕让")).to_be_disabled()
    btn("取消试算").click()
    checkrev(3)
    page.get_by_label("目标净空").fill("3.1")
    btn("推算绕让").click()
    expect(page.locator(".route-result")).to_contain_text("净空不足")
    expect(btn("采用绕让")).to_be_disabled()
    page.get_by_label("目标净空").fill("1")
    btn("推算绕让").click()
    btn("采用绕让").click()
    checkrev(4)
    page.goto(base + "/?support=1&route=1")
    checkrev(4)
    expect(page.locator(".head-warning")).to_contain_text("已用绕让")
    expect(page.locator(".route-result")).to_contain_text("已采用绕让")
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    page.get_by_label("沿路径查看位置").focus()
    page.keyboard.press("Home")
    expect(page.locator(".route-progress")).to_contain_text("ΔY 0　ΔZ 0")
    btn("定位折边").click()
    btn("看背侧").click()
    snap("route-adopted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    route_zip = shots / "route-v04.zip"
    download.value.save_as(route_zip)
    assert verify(route_zip)[-1][3] == 41.53
    page.goto(base + "/?support=1&route=1&cpu")
    checkrev(4)
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    expect(page.locator(".route-trace polyline")).to_have_count(2)
    snap("route-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("route-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(5)
    expect(page.locator(".head-warning")).to_contain_text("Ø32 装卸受阻")
    expect(page.locator(".route-result")).to_have_count(0)
    btn("边界件").click()
    btn("只查 A 版").click()
    btn("采用检测头 A").click()
    checkrev(6)
    expect(page.locator(".head-warning")).to_have_count(0)
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    expect(page.locator(".seat-tree")).to_contain_text("检测头 A")
    page.goto(base + "/?support=1&cpu")
    checkrev(6)
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    expect(page.locator(".seat-tree>button").nth(1)).to_contain_text("41.53 mm")
    page.set_viewport_size({"width": 1280, "height": 720})
    snap("support-cpu")
    btn("装卸检查").click()
    page.get_by_label("加入模拟邻件").check()
    btn("32").click()
    expect(page.locator(".seat-obstruction line")).to_have_count(12)
    snap("support-cpu-path")
    btn("边界件").click()
    btn("只查 B 版").click()
    expect(page.locator(".seat-obstruction line")).to_have_count(12)
    btn("看背侧").click()
    snap("head-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("head-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("support-narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(base + "/?support=1&axial=1")
    checkrev(6)
    btn("前往取轴路径").click()
    btn("先查检测头 B").click()
    page.get_by_label("仅接收边界，保持装卸受阻").check()
    btn("采用检测头 B").click()
    checkrev(7)
    btn("试算绕让").click()
    btn("推算绕让").click()
    btn("采用绕让").click()
    checkrev(8)
    page.get_by_label("工位设计委托").fill("先查轴向尺寸链")
    btn("发送委托").click()
    expect(page.locator(".ax-result")).to_contain_text("剩余可分配 1 mm")
    expect(btn("最不利态")).to_be_disabled()
    expect(btn("采用尺寸链")).to_be_disabled()
    btn("载入演练值").click()
    expect(page.locator(".ax-summary")).to_contain_text("尚缺 0.15 mm")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 0.85 mm")
    expect(page.locator(".ax-coords")).to_contain_text("轴端 Y 26.95")
    expect(btn("采用尺寸链")).to_be_disabled()
    snap("axial-min")
    btn("公称态").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 2 mm")
    snap("axial-nominal")
    btn("最不利态").click()
    btn("试查让位 10.2 mm").click()
    expect(page.locator(".route-result")).to_contain_text("84.4 mm")
    btn("取消试算").click()
    checkrev(8)
    btn("尺寸链").click()
    expect(page.get_by_label("轴件全长上偏差")).to_have_value("0.6")
    expect(page.locator(".ax-summary")).to_have_count(0)
    expect(btn("采用尺寸链")).to_be_disabled()
    page.get_by_label("定位基准").select_option("end")
    expect(page.get_by_label("轴件全长上偏差")).to_have_count(0)
    btn("载入演练值").click()
    expect(page.locator(".ax-summary")).to_contain_text("1.25 至 2.35 mm")
    expect(btn("采用尺寸链")).to_be_enabled()
    page.get_by_label("让位行程上偏差").fill("")
    expect(btn("采用尺寸链")).to_be_disabled()
    btn("只查尺寸链").click()
    expect(page.locator(".ax-form")).to_contain_text("需成对输入")
    btn("取消核对").click()
    checkrev(8)
    btn("载入演练值").click()
    btn("试填定位上限").click()
    expect(page.get_by_label("轴向定位上偏差")).to_have_value("0.15")
    expect(btn("采用尺寸链")).to_be_disabled()
    btn("只查尺寸链").click()
    expect(page.locator(".ax-summary")).to_contain_text("余量 0 mm")
    btn("公称态").click()
    expect(btn("采用尺寸链")).to_be_disabled()
    btn("最不利态").click()
    btn("采用尺寸链").click()
    checkrev(9)
    page.reload()
    checkrev(9)
    btn("尺寸链").click()
    expect(page.locator(".ax-summary")).to_contain_text("已采用")
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    btn("最不利态").click()
    btn("看背侧").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1 mm")
    snap("axial-adopted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "axial-v05.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    page.goto(base + "/?support=1&axial=1&cpu")
    checkrev(9)
    page.set_viewport_size({"width": 1280, "height": 720})
    btn("最不利态").click()
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    expect(page.locator(".ax-marker circle")).to_have_count(2)
    snap("axial-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("axial-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(10)
    expect(page.locator(".ax-summary")).to_have_count(0)
    expect(page.locator(".head-warning")).to_contain_text("已用绕让")
    btn("止挡").click()
    btn("前往尺寸链").click()
    page.get_by_label("定位基准").select_option("end")
    btn("载入演练值").click()
    btn("采用尺寸链").click()
    checkrev(11)
    expect(btn("设计端面止挡")).to_be_visible()
    page.goto(base + "/?support=1&stop=1")
    checkrev(11)
    page.get_by_label("工位设计委托").fill("先查端面止挡")
    btn("发送委托").click()
    expect(page.locator(".stop-result")).to_contain_text("最小工作间隙 2")
    expect(page.locator(".stop-coords")).to_contain_text("销端 Y 38")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 2 mm")
    btn("看销端").click()
    btn("固定对照").click()
    expect(page.locator(".ax-marker")).to_contain_text("端面滑擦")
    expect(btn("采用止挡预案")).to_be_disabled()
    snap("stop-fixed")
    btn("退让方案").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 2 mm")
    snap("stop-release")
    btn("看回装").click()
    expect(page.locator(".stop-coords")).to_contain_text("移入前")
    page.locator(".stop-steps button").last.click()
    expect(page.locator(".ax-marker")).to_contain_text("端面靠紧")
    page.get_by_label("退销行程").fill("-1")
    btn("只查止挡").click()
    expect(page.locator(".stop-result")).to_contain_text("压入体积 78.54")
    expect(btn("采用止挡预案")).to_be_disabled()
    btn("取消止挡试算").click()
    checkrev(11)
    page.get_by_label("底脚前缘 Y").fill("16")
    btn("只查止挡").click()
    expect(page.locator(".stop-result")).to_contain_text("净边距不足")
    snap("stop-edge")
    btn("试查建议值").click()
    expect(page.locator(".stop-result")).to_contain_text("几何条件满足")
    page.get_by_label("销径").fill("12")
    expect(btn("采用止挡预案")).to_be_disabled()
    btn("只查止挡").click()
    expect(page.locator(".stop-result")).to_contain_text("几何条件满足")
    expect(btn("采用止挡预案")).to_be_disabled()
    page.get_by_label("仅采用预案，紧固与驱动待确认").check()
    btn("采用止挡预案").click()
    checkrev(12)
    page.reload()
    checkrev(12)
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    expect(page.get_by_label("销径")).to_have_value("12")
    expect(page.locator(".ax-marker")).to_contain_text("端面靠紧")
    btn("看背侧").click()
    snap("stop-adopted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "stop-v06.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    page.goto(base + "/?support=1&stop=1&cpu")
    page.set_viewport_size({"width": 1280, "height": 720})
    checkrev(12)
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    page.locator(".stop-steps button").nth(2).click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 2 mm")
    snap("stop-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("stop-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(13)
    expect(page.locator(".stop-coords")).to_have_count(0)
    btn("尺寸链").click()
    expect(page.locator(".ax-summary")).to_contain_text("1.25 至 2.35 mm")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_brief_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench
    page.goto(base + "/?support=1")
    checkrev(1)
    page.locator("#deviation").fill("0.032")
    btn("手动设计").click()
    page.locator("#angle").select_option("120")
    page.locator("#height").fill("41.53")
    btn("试改 Ø32").click()
    btn("采用修改").click()
    checkrev(2)
    page.goto(base + "/?support=1&brief=1")
    btn("先核对检测头 B").click()
    page.get_by_label("仅接收边界，保持装卸受阻").check()
    btn("采用检测头 B").click()
    checkrev(3)
    page.get_by_label("工位设计委托").fill(
        "别改两只座和检测头，Ø32 端面定位，净空至少 1 mm，尽量少走，先给我比较"
    )
    btn("发送委托").click()
    result = page.locator(".brief-results")
    expect(result).to_contain_text("条件待补", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    checkrev(3)
    snap("brief-empty")
    page.get_by_label("使用端面演练偏差").check()
    btn("比较方案").click()
    expect(result).to_contain_text("考虑偏差至少让位 9.8", timeout=30000)
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm")
    snap("brief-short")
    options = page.locator("button.brief-grid")
    options.first.click()
    expect(result).to_contain_text("折边极限间隙差 0.75 mm")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 0.25 mm")
    expect(btn("采用联合预案")).to_be_disabled()
    snap("brief-shortfall")
    options.nth(2).click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.55 mm")
    btn("首抬与销").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 2 mm")
    btn("路径瓶颈").click()
    expect(page.locator(".route-trace")).to_be_visible()
    page.get_by_label("锁定让位").fill("9")
    expect(page.locator(".brief-results")).to_have_count(0)
    btn("比较方案").click()
    expect(result).to_contain_text("所试组合均不满足", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    btn("取消联合试算").click()
    checkrev(3)
    btn("试查示例").click()
    expect(result).to_contain_text("条件待补", timeout=30000)
    page.get_by_label("使用端面演练偏差").check()
    page.get_by_label("单程上限").fill("85")
    btn("比较方案").click()
    expect(options).to_have_count(3, timeout=30000)
    options.nth(2).click()
    expect(btn("采用联合预案")).to_be_disabled()
    page.get_by_label("一次采用路径、端面链和止挡预案").check()
    snap("brief-selected")
    btn("采用联合预案").click()
    checkrev(4)
    page.reload()
    checkrev(4)
    expect(page.locator(".brief-prior")).to_contain_text("已采用 · 留余量")
    expect(page.locator(".brief-prior")).to_contain_text("首选 短行程")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.55 mm")
    snap("brief-reopened")
    expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "brief-v07.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    page.goto(base + "/?support=1&brief=1&cpu")
    checkrev(4)
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    btn("沿用目标再比较").click()
    btn("比较方案").click()
    expect(result).to_contain_text("同版比较", timeout=30000)
    btn("首抬与销").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1 mm")
    snap("brief-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("brief-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("取消联合试算").click()
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(5)
    expect(page.locator(".brief-prior")).to_have_count(0)
    state = page.request.get(base + "/api/projects/support").json()
    assert all(state[k] is None for k in ("brief", "stop", "axial", "route"))
    assert state["boundary"]["pin"]["revision"] == "B"


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_allowance_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench

    def field(label):
        return page.get_by_label(label, exact=True)

    def current():
        return page.request.get(base + "/api/projects/support").json()

    def edit():
        page.locator(".allowances summary").click()

    def adopt(n):
        page.get_by_label("一次采用路径、端面链和止挡预案").check()
        btn("采用联合预案").click()
        checkrev(n)

    page.goto(base + "/?support=1")
    checkrev(1)
    page.locator("#deviation").fill("0.032")
    btn("手动设计").click()
    page.locator("#angle").select_option("120")
    page.locator("#height").fill("41.53")
    btn("试改 Ø32").click()
    btn("采用修改").click()
    checkrev(2)
    page.goto(base + "/?support=1&brief=1")
    btn("先核对检测头 B").click()
    page.get_by_label("仅接收边界，保持装卸受阻").check()
    btn("采用检测头 B").click()
    checkrev(3)
    expect(page.locator(".allowances")).to_be_visible()
    impact = page.locator(".change-impact")
    results = page.locator(".brief-results")
    marker = page.locator(".ax-marker")
    options = page.locator("button.brief-grid")
    field("目标净空").fill("1")
    edit()
    btn("录入实际让位").click()
    field("实际让位下偏差").fill("-0.95")
    field("实际让位上偏差").fill("0.15")
    btn("比较方案").click()
    assert not field("实际让位版本或会议编号").evaluate("e=>e.validity.valid")
    field("实际让位版本或会议编号").fill("CTRL-B")
    snap("allow-input")
    btn("比较方案").click()
    expect(impact).to_contain_text("待补 量测组的折边、机械组的端面定位", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    options.nth(1).click()
    expect(results).to_contain_text("尚可分配 0.05")
    snap("allow-partial")
    btn("取消联合试算").click()
    checkrev(3)
    field("目标净空").fill("1")
    field("单程上限").fill("85")
    page.get_by_label("使用端面演练偏差").check()
    btn("比较方案").click()
    options.nth(2).click()
    adopt(4)
    old = current()
    assert old["axial"]["minimum"] == 1.55 and old["route"]["offset"] == 10.3
    edit()
    btn("撤回实际让位").click()
    btn("比较方案").click()
    expect(impact).to_contain_text("还可分配 0.9 mm", timeout=30000)
    expect(btn("原动作改后")).to_be_disabled()
    expect(btn("采用联合预案")).to_be_disabled()
    btn("取消联合试算").click()
    edit()
    btn("修订实际让位").click()
    expect(field("单程上限")).to_have_value("85")
    field("实际让位下偏差").fill("-0.9")
    field("实际让位版本或会议编号").fill("CTRL-A")
    btn("比较方案").click()
    expect(impact).to_contain_text("刚好达标，余量为零", timeout=30000)
    btn("原动作改后").click()
    expect(marker).to_contain_text("ΔY 1 mm")
    snap("allow-limit")
    edit()
    field("实际让位下偏差").fill("-0.95")
    field("实际让位版本或会议编号").fill("CTRL-B")
    field("锁定让位").fill("10.3")
    btn("比较方案").click()
    expect(results).to_contain_text("所试组合均不满足", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    field("锁定让位").fill("")
    btn("比较方案").click()
    expect(impact).to_contain_text("距目标还差 0.05 mm", timeout=30000)
    expect(options).to_have_count(5)
    btn("原动作改前").click()
    expect(marker).to_contain_text("ΔY 1.55 mm")
    snap("allow-before")
    btn("原动作改后").click()
    expect(marker).to_contain_text("ΔY 0.95 mm")
    expect(btn("采用联合预案")).to_be_disabled()
    snap("allow-shortfall")
    options.filter(has_text="只改让位").click()
    expect(marker).to_contain_text("ΔY 1.05 mm")
    expect(page.locator(".brief-focus")).to_contain_text("单程增加 0.2 mm")
    assert current() == old
    snap("allow-repair")
    adopt(5)
    page.reload()
    checkrev(5)
    expect(impact).to_contain_text("CTRL-B")
    expect(marker).to_contain_text("ΔY 1.05 mm")
    expect(impact).to_contain_text("已采用方案 · 最小额外余量 0.05 mm")
    snap("allow-adopted")
    saved = current()
    assert saved["brief"]["choice"] == "repair" and saved["stop"]["spec"] == old["stop"]["spec"]
    assert saved["rows"] == old["rows"] and saved["boundary"] == old["boundary"]
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "allowance-v08.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    axial = base + "/api/projects/support/axial"
    query = {
        "base": 5,
        "client": str(uuid4()),
        "epoch": 1,
        "inputs": saved["axial"]["inputs"],
        "action": "check",
    }
    assert page.request.post(axial, data=query).status == 403
    headers = {"X-Cad-Intent": "local-workbench"}
    assert page.request.post(axial, data=query, headers=headers).ok
    entry = next(link for link in query["inputs"]["links"] if link["key"] == "travel")
    entry["reference"] = "CTRL-X"
    assert page.request.post(axial, data=query, headers=headers).status == 422
    page.goto(base + "/?support=1&brief=1&cpu")
    checkrev(5)
    page.set_viewport_size({"width": 1280, "height": 720})
    expect(page.locator("footer")).to_contain_text("CPU 显示")
    edit()
    btn("修订实际让位").click()
    expect(field("实际让位下偏差")).to_have_value("-0.95")
    field("实际让位版本或会议编号").fill("控制例会第3次")
    btn("比较方案").click()
    expect(impact).to_contain_text("控制例会第3次", timeout=30000)
    btn("原动作改后").click()
    expect(marker).to_contain_text("ΔY 1.05 mm")
    snap("allow-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("allow-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    btn("取消联合试算").click()
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(6)
    restored = current()
    for k in ("brief", "stop", "route", "axial", "rows", "boundary"):
        assert restored[k] == old[k]


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_task_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench
    url = base + "/?support=1&brief=1"
    endpoint = base + "/api/projects/support"
    browser = page.context.browser
    creator = browser.new_page(viewport={"width": 1440, "height": 900})
    writer = creator
    errors = []
    creator.on("pageerror", lambda e: errors.append(str(e)))

    def click(name):
        writer.get_by_role("button", name=name, exact=True).click()

    def fill(label, value):
        writer.get_by_label(label, exact=True).fill(value)

    def enter(key, low, high, reference):
        click("录入" + key)
        fill(key + "下偏差", low)
        fill(key + "上偏差", high)
        fill(key + "版本或会议编号", reference)

    def card(name):
        return writer.locator(".task-item").filter(has_text=name)

    def resume(name):
        click("设计任务")
        card(name).get_by_role("button", name="接手试算").click()
        expect(writer.locator(".task-save")).to_contain_text("已保存任务", timeout=30000)

    creator.goto(base + "/?support=1")
    creator.locator("#deviation").fill("0.032")
    click("手动设计")
    creator.locator("#angle").select_option("120")
    creator.locator("#height").fill("41.53")
    click("试改 Ø32")
    click("采用修改")
    expect(creator.locator(".seats code")).to_have_text("V02", timeout=30000)
    creator.goto(url)
    click("先核对检测头 B")
    creator.get_by_label("仅接收边界，保持装卸受阻").check()
    click("采用检测头 B")
    expect(creator.locator(".seats code")).to_have_text("V03", timeout=30000)
    beginning = creator.request.get(endpoint).json()
    for title, maximum in (("主线取轴", "85"), ("短程备选", "84.7")):
        fill("目标净空", "1")
        fill("单程上限", maximum)
        fill("锁定退销", "2")
        creator.locator(".allowances summary").click()
        enter("实际让位", "-0.95", "0.15", "CTRL-B")
        click("比较方案")
        fill("任务名称", title)
        click("保存为任务")
        expect(creator.locator(".task-save")).to_contain_text("已保存任务", timeout=30000)
        click("关闭任务")
    assert not errors
    creator.close()
    writer = page
    page.goto(url)
    checkrev(3)
    click("设计任务")
    expect(card("主线取轴")).to_contain_text("待补 2 项")
    expect(card("短程备选")).to_contain_text("待补 2 项")
    card("主线取轴").locator("summary").click()
    expect(card("主线取轴")).to_contain_text("控制组 · CTRL-B")
    snap("tasks-resume")
    card("主线取轴").get_by_role("button", name="接手试算").click()
    expect(page.locator(".change-impact")).to_contain_text(
        "待补 量测组的折边、机械组的端面定位", timeout=30000
    )
    expect(page.get_by_label("锁定退销", exact=True)).to_have_value("2")
    expect(page.get_by_label("单程上限", exact=True)).to_have_value("85")
    expect(btn("采用联合预案")).to_be_disabled()
    snap("tasks-partial")
    # The other browser loads the same version before this page saves its next one.
    other = browser.new_page()
    writer = other
    other.on("pageerror", lambda e: errors.append(str(e)))
    other.goto(url + "&cpu")
    resume("主线取轴")
    fill("单程上限", "84.9")
    click("比较方案")
    expect(other.get_by_role("button", name="保存任务新版")).to_be_enabled(timeout=30000)
    writer = page
    page.locator(".allowances summary").click()
    enter("折边", "-0.2", "0.1", "H01-B")
    enter("端面定位", "-0.1", "0.2", "MT-02")
    click("比较方案")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    click("保存任务新版")
    expect(page.locator(".task-save")).to_contain_text("任务第 2 版", timeout=30000)
    assert page.request.get(endpoint).json() == beginning
    snap("tasks-ready")
    other.get_by_role("button", name="保存任务新版").click()
    expect(other.get_by_role("alert")).to_contain_text("任务或工位已经更新", timeout=30000)
    other.screenshot(path=str(shots / "tasks-conflict.png"), full_page=True)
    other.close()
    assert not errors
    page.get_by_label("一次采用路径、端面链和止挡预案").check()
    click("采用联合预案")
    checkrev(4)
    page.reload()
    checkrev(4)
    expect(page.locator(".adopted-task")).to_contain_text("主线取轴 · 第 2 版")
    click("设计任务")
    expect(card("主线取轴")).to_contain_text("当前已采用")
    expect(card("短程备选")).to_contain_text("基版已变")
    expect(card("短程备选")).to_contain_text("仅带目标和锁定")
    snap("tasks-adopted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "task-v09.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    card("短程备选").get_by_role("button", name="按当前版另试").click()
    expect(page.locator(".brief-results")).to_contain_text("所试组合均不满足", timeout=30000)
    expect(btn("采用联合预案")).to_be_disabled()
    click("取消联合试算")
    click("撤销上次采用")
    click("确认恢复")
    checkrev(5)
    click("设计任务")
    expect(card("主线取轴")).to_contain_text("曾采用 · V04")
    expect(card("主线取轴")).to_contain_text("相关参数相同")
    assert page.request.get(endpoint).json()["brief"] is None
    click("手动设计")
    page.locator("#height").fill("41.52")
    click("试改 Ø32")
    click("采用修改")
    checkrev(6)
    page.goto(url + "&cpu")
    checkrev(6)
    click("设计任务")
    expect(card("主线取轴")).to_contain_text("41.53 mm → 120°，41.52 mm")
    snap("tasks-changed")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("tasks-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    card("主线取轴").get_by_role("button", name="按当前版另试").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm", timeout=30000)
    expect(page.locator(".seat-tree")).to_contain_text("41.52 mm")
    assert page.request.get(endpoint).json()["revision"] == 6
    assert len(page.request.get(endpoint + "/tasks").json()["tasks"]) == 2


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_dialogue_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench
    url = base + "/?support=1&brief=1"
    endpoint = base + "/api/projects/support"
    prompt = page.get_by_label("工位设计委托")
    reply = page.locator(".discuss-reply")
    cap = page.get_by_label("单程上限", exact=True)
    recorded = []

    def ask(text, expected, kind, control=None):
        with page.expect_response(endpoint + "/dialogue") as captured:
            if control:
                btn(control).click()
            else:
                prompt.fill(text)
                prompt.press("Enter")
        response = captured.value
        assert response.ok
        result = response.json()
        assert result["kind"] == kind and result["task"]["title"] == "主线取轴"
        expect(reply).to_contain_text(expected, timeout=20000)
        expect(prompt).to_have_value("")
        trial = result.get("trial")
        evidence = {
            key: result.get(key) for key in ("kind", "message", "details", "delta", "focus")
        }
        evidence["input"] = text
        evidence["probe"] = result.get("probe")
        if trial:
            report = trial["result"]
            evidence["conditions"] = report["context"]["requirements"]
            evidence["links"] = report["context"]["inputs"]["links"]
            evidence["best"] = report["best"]
            evidence["rows"] = [
                {
                    "id": r["id"],
                    "offset": r["route"]["offset"],
                    "stroke": r["stroke"],
                    "single": r["route"]["detour"]["length"],
                    "gap": r["gaps"].get("axial"),
                    "ok": r["ok"],
                }
                for r in report["rows"]
            ]
        recorded.append(evidence)
        return result

    page.goto(base + "/?support=1")
    page.locator("#deviation").fill("0.032")
    btn("手动设计").click()
    page.locator("#angle").select_option("120")
    page.locator("#height").fill("41.53")
    btn("试改 Ø32").click()
    btn("采用修改").click()
    checkrev(2)
    page.goto(url)
    btn("先核对检测头 B").click()
    page.get_by_label("仅接收边界，保持装卸受阻").check()
    btn("采用检测头 B").click()
    checkrev(3)
    beginning = page.request.get(endpoint).json()
    page.get_by_label("目标净空", exact=True).fill("1")
    cap.fill("85")
    page.get_by_label("锁定退销", exact=True).fill("2")
    page.locator(".allowances summary").click()
    btn("录入实际让位").click()
    page.get_by_label("实际让位下偏差").fill("-0.95")
    page.get_by_label("实际让位上偏差").fill("0.15")
    page.get_by_label("实际让位版本或会议编号").fill("CTRL-B")
    btn("比较方案").click()
    page.get_by_label("任务名称").fill("主线取轴")
    btn("保存为任务").click()
    expect(page.locator(".task-save")).to_contain_text("已保存任务", timeout=30000)
    before = page.request.get(endpoint + "/tasks").json()
    page.goto(url + "&cpu")
    btn("设计任务").click()
    btn("接手试算").click()
    expect(page.locator(".task-save")).to_contain_text("已保存任务", timeout=30000)
    ask("还差谁的条件", "量测组的折边、机械组的端面定位", "answer", "还差谁的条件")
    expect(reply).to_contain_text("CTRL-B")
    snap("talk-missing")
    ask("折边 −0.2 至 +0.1 mm", "依据是哪一版", "clarify")
    expect(page.locator(".change-impact")).to_contain_text("量测组的折边、机械组的端面定位")
    snap("talk-ask")
    ask("量测组 H01-B", "待补机械组", "trial")
    ask("机械组 MT-02 端面定位 -0.1 到 +0.2 mm", "单程 84.8 mm", "trial")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm")
    expect(btn("采用联合预案")).to_be_disabled()
    snap("talk-solved")
    ask("退销别动，上限收紧到 84.7 呢？", "超出 0.1 mm", "trial")
    expect(cap).to_have_value("84.7")
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm")
    expect(btn("采用联合预案")).to_be_disabled()
    snap("talk-shortfall")
    btn("看 10.3 mm 反例").click()
    expect(page.locator(".ax-marker")).to_contain_text("不足 · ΔY 0.95 mm")
    expect(page.locator(".discuss-counter")).to_contain_text("MT-02")
    expect(page.locator(".discuss-counter")).to_contain_text("+0.15 mm")
    expect(btn("保存任务新版")).to_be_disabled()
    expect(btn("采用联合预案")).to_be_disabled()
    snap("talk-probe")
    btn("回到所选方案").click()
    expect(page.locator(".ax-marker")).to_contain_text("ΔY 1.05 mm")
    expect(cap).to_have_value("84.7")
    ask("为什么不能用", "所试 3 项均未通过", "answer", "为什么不能用")
    expect(reply).to_contain_text("上限 84.7 mm")
    page.set_viewport_size({"width": 390, "height": 844})
    snap("talk-narrow")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    ask("更正，上限改回 85 mm", "还剩 0.2 mm", "trial")
    btn("撤回这次试改").click()
    expect(cap).to_have_value("84.7")
    expect(btn("采用联合预案")).to_be_disabled()
    ask("不要改，直接采用", "保存与采用请用", "clarify")
    ask("当前工位采用的是什么", "尚未采用取轴路径", "answer", "查采用版")
    expect(cap).to_have_value("84.7")
    # A valid response to a cancelled turn must never replace the current checked study.
    holds = []

    def hold(route):
        holds.append((route, route.fetch(timeout=40000)))

    page.route("**/support/dialogue", hold, times=1)
    prompt.fill("上限改回 85 mm")
    prompt.press("Enter")
    for _ in range(150):
        page.wait_for_timeout(100)
        if holds:
            break
    assert holds and holds[0][1].json()["kind"] == "trial"
    btn("停止试算").click()
    holds[0][0].fulfill(response=holds[0][1])
    page.wait_for_timeout(450)
    expect(cap).to_have_value("84.7")
    expect(reply).to_contain_text("尚未采用取轴路径")
    prompt.fill("")
    cap.fill("84.9")
    prompt.fill("为什么不能用")
    prompt.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("手改已保留")
    expect(cap).to_have_value("84.9")
    snap("talk-manual")
    prompt.fill("")
    btn("比较方案").click()
    expect(page.locator(".task-save")).to_contain_text("续存后可采用", timeout=30000)
    ask("依据是什么", "单程上限 84.9 mm", "answer")
    for code in ("H01-B", "MT-02", "CTRL-B"):
        expect(reply).to_contain_text(code)
    ask("更正，上限改回 85 mm", "还剩 0.2 mm", "trial")
    assert page.request.get(endpoint).json() == beginning
    assert page.request.get(endpoint + "/tasks").json() == before
    btn("保存任务新版").click()
    expect(page.locator(".task-save")).to_contain_text("任务第 2 版", timeout=30000)
    assert page.request.get(endpoint).json() == beginning
    page.get_by_label("一次采用路径、端面链和止挡预案").check()
    btn("采用联合预案").click()
    checkrev(4)
    page.reload()
    checkrev(4)
    expect(page.locator(".adopted-task")).to_contain_text("主线取轴 · 第 2 版")
    snap("talk-adopted")
    with page.expect_download(timeout=40000) as download:
        page.get_by_role("link", name="交接包").click()
    out = shots / "talk-v010.zip"
    download.value.save_as(out)
    assert verify(out)[-1][3] == 41.53
    assert compare(out)
    (shots / "turns.json").write_text(
        json.dumps(recorded, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    btn("撤销上次采用").click()
    btn("确认恢复").click()
    checkrev(5)
    assert page.request.get(endpoint).json()["brief"] is None


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_incoming_journey(workbench):
    page, base, shots, btn, snap, checkrev = workbench
    source = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011"
    endpoint = base + "/api/projects/support"
    page.goto(base + "/?support=1")
    checkrev(1)
    initial = page.request.get(endpoint).json()
    tasks = page.request.get(endpoint + "/tasks").json()
    link = page.get_by_role("link", name="STEP 评估")
    expect(link).to_be_visible()
    expect(link).to_have_attribute("target", "_blank")
    url = base + "/" + link.get_attribute("href")
    page.goto(url)
    picker = page.get_by_label("外来 STEP")
    summary = page.locator(".incoming-summary")
    view = page.locator(".incoming-view")
    picker.set_input_files(source / "bridge.step")
    btn("套用 H01 位姿").click()
    btn("检查装卸").click()
    expect(summary).to_contain_text("取轴干涉")
    expect(summary).to_contain_text("6 个离散点均分离")
    expect(view).to_contain_text("复现点 · 干涉")
    expect(page.locator('.incoming-row[aria-pressed="true"]')).to_contain_text("8 mm³")
    snap("incoming-sweep")
    revealed = page.get_by_label("外来件全部棱边投影")
    btn("透显棱边").click()
    expect(revealed).to_be_visible()
    first = revealed.locator("path").first.get_attribute("d")
    page.locator(".model-view").press("ArrowRight")
    expect(revealed.locator("path").first).not_to_have_attribute("d", first)
    btn("透显棱边").click()
    expect(revealed).to_have_count(0)
    with page.expect_download() as event:
        btn("导出复核记录").click()
    record = shots / "incoming-report.json"
    event.value.save_as(record)
    report = json.loads(record.read_text(encoding="utf-8"))
    assert report["base"] == 1 and report["axisChain"] == "unverified"
    assert report["placement"]["rz"] == 90 and report["segments"][0]["volume"] == 8
    assert not any(k in report for k in ("file", "mesh", "path", "name"))
    btn("原工位").click()
    expect(view).to_contain_text("原工位 · V01")
    btn("外来件").click()
    page.locator(".incoming-row").filter(has_text="Z +16").click()
    expect(view).to_contain_text("离散点")
    expect(view).to_contain_text("分离")
    page.locator(".incoming-meta summary").click()
    expect(page.locator(".incoming-matrix span")).to_have_count(12)
    page.locator(".incoming-meta").scroll_into_view_if_needed()
    snap("incoming-transform")
    for x, status in (("25.5", "存在接触"), ("27", "公称分离")):
        btn("修改位姿").click()
        expect(summary).to_have_count(0)
        page.get_by_label("平移X").fill(x)
        btn("检查装卸").click()
        expect(summary).to_contain_text(status)
    expect(view).to_contain_text("1.5 mm")
    snap("incoming-gap")
    page.goto(url + "&cpu")
    picker.set_input_files(source / "sleeve.step")
    page.get_by_label("平移X").fill("22")
    page.get_by_label("平移Z").fill("55")
    started = time.perf_counter()
    btn("检查装卸").click()
    clicked = time.perf_counter()
    expect(summary).to_contain_text("存在接触")
    observed = time.perf_counter()
    request_ms = page.evaluate(
        """()=>performance.getEntriesByName(location.origin+'/api/projects/support/incoming','resource')
            .map(r=>r.duration)"""
    )
    (shots / "incoming-observation.json").write_bytes(
        (
            json.dumps(
                {
                    "clickSeconds": clicked - started,
                    "untilContactSeconds": observed - clicked,
                    "requestMs": request_ms,
                },
                indent=2,
            )
            + "\n"
        ).encode()
    )
    expect(view).to_contain_text("轴件落座")
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    snap("incoming-cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    snap("incoming-narrow")
    btn("修改位姿").click()
    btn("共用总装坐标").click()
    page.get_by_label("平移Z").fill("24")
    page.get_by_label("绕X").fill("90")
    btn("检查装卸").click()
    expect(summary).to_contain_text("安装干涉")
    expect(view).to_contain_text("基座")
    expect(revealed).to_be_visible()
    snap("incoming-base")
    btn("原工位").click()
    expect(revealed).to_have_count(0)
    picker.set_input_files(
        {"name": "broken.step", "mimeType": "application/octet-stream", "buffer": b"bad"}
    )
    btn("检查装卸").click()
    expect(page.get_by_role("alert")).to_contain_text("STEP")
    expect(summary).to_have_count(0)
    delayed = []

    def hold(route):
        delayed.append((route, route.fetch(timeout=40000)))

    page.route("**/support/incoming", hold, times=1)
    picker.set_input_files(source / "bridge.step")
    btn("套用 H01 位姿").click()
    btn("检查装卸").click()
    for _ in range(100):
        if delayed:
            break
        page.wait_for_timeout(100)
    route, response = delayed[0]
    assert response.ok
    btn("取消复核").click()
    picker.set_input_files(source / "sleeve.step")
    route.fulfill(response=response)
    page.wait_for_timeout(250)
    expect(summary).to_have_count(0)
    expect(page.locator(".incoming-file")).to_contain_text("sleeve.step")
    expect(btn("检查装卸")).to_be_enabled()
    assert page.request.get(endpoint).json() == initial
    assert page.request.get(endpoint + "/tasks").json() == tasks
    page.goto(base + "/?support=1&cpu")
    expect(link).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    snap("incoming-entry")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_review_journey(workbench):
    page, base, shots, btn, snap, _ = workbench
    files = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011"
    root = base + "/api/projects/support"
    history = root + "/incoming/reviews"
    url = base + "/?support=1&incoming=1"
    page.goto(url)
    picker = page.get_by_label("外来 STEP")
    summary = page.locator(".incoming-summary")
    saved = page.locator(".review-saved")
    diff = page.locator(".review-delta")
    first = page.locator(".review-entry").filter(has_text="初始位姿")
    initial = page.request.get(root).json()

    def cards():
        return page.request.get(history).json()["items"]

    def confirm_save():
        # The POST itself re-reads STEP. Bound that request independently from
        # the normal five-second assertion for rendering the saved review.
        with page.expect_response(
            lambda r: r.url == history and r.request.method == "POST", timeout=45000
        ) as response:
            btn("确认保存").click()
        assert response.value.ok
        assert response.value.finished() is None

    def upload(name):
        picker.set_input_files(
            {
                "name": "head.step",
                "buffer": (files / name).read_bytes(),
                "mimeType": "application/octet-stream",
            }
        )

    def check():
        # Wait for the bounded OCCT request, then check presentation separately.
        with page.expect_response(
            lambda r: r.url == root + "/incoming" and r.request.method == "POST", timeout=35000
        ) as result:
            btn("检查装卸").click()
        assert result.value.ok
        expect(summary).to_be_visible()

    upload("bridge.step")
    btn("套用 H01 位姿").click()
    check()
    btn("保存评估").click()
    expect(btn("确认保存")).to_be_disabled()
    btn("返回检查结果").click()
    assert not cards()
    btn("保存评估").click()
    page.get_by_label("评估名称").fill("初始位姿")
    page.get_by_label("原件来源").fill("量测组")
    page.get_by_label("原件版次").fill("H01-A")
    snap("review-form")
    confirm_save()
    expect(saved).to_contain_text("初始位姿")
    assert len(cards()) == 1 and page.request.get(root).json() == initial
    page.reload()
    btn("评估记录").click()
    first.click()
    expect(saved).to_contain_text("已按 V01 复算核对")
    expect(summary).to_contain_text("取轴干涉")
    with page.expect_download() as original:
        page.get_by_role("link", name="下载原件").click()
    assert original.value.path().read_bytes() == (files / "bridge.step").read_bytes()
    btn("在现版复查").click()
    expect(page.get_by_label("平移X")).to_have_value("25")
    page.get_by_label("平移X").fill("27")
    check()
    expect(diff).to_contain_text("摘要相同")
    expect(diff).to_contain_text("X 25 → 27 mm")
    expect(diff).to_contain_text("干涉 8 mm³ → 分离 1.5 mm")
    snap("review-move")
    btn("另存评估").click()
    page.get_by_label("评估名称").fill("右移 2 mm")
    confirm_save()
    expect(saved).to_contain_text("右移 2 mm")
    with page.expect_download() as record:
        btn("导出复核记录").click()
    dest = shots / "review-export.json"
    record.value.save_as(dest)
    receipt = json.loads(dest.read_bytes())
    assert (
        receipt["format"] == "cad-design/review-1"
        and receipt["review"]["parent"] == receipt["start"]["ref"]
    )
    assert "mesh" not in receipt and "bucket" not in receipt and receipt["placement"]["x"] == 27
    btn("在现版复查").click()
    expect(btn("换文件")).to_be_visible()
    upload("sleeve.step")
    expect(page.get_by_label("平移X")).to_have_value("0")
    btn("沿用记录位姿").click()
    expect(page.get_by_label("平移X")).to_have_value("27")
    check()
    expect(diff).to_contain_text("摘要改变")
    expect(diff).to_contain_text("输入不变")
    btn("另存评估").click()
    expect(page.get_by_label("原件版次")).to_have_value("")
    expect(page.get_by_label("原件来源")).to_have_value("")
    page.get_by_label("原件来源").fill("量测组")
    page.get_by_label("评估名称").fill("同位换件")
    page.get_by_label("原件版次").fill("H01-B")
    confirm_save()
    expect(saved).to_contain_text("同位换件")
    snap("review-change")
    assert len(cards()) == 3 and page.request.get(root).json() == initial
    headers = {"X-Cad-Intent": "local-workbench"}
    args = {"client": str(uuid4()), "epoch": 1, "base": 1}
    result = page.request.post(
        root + "/study",
        headers=headers,
        data={
            **args,
            "dev": 0.032,
            "locked": False,
            "action": "manual",
            "manual": {"diameter": 32, "angle": 120, "height": 41.53},
        },
    ).json()
    current = page.request.post(
        root + "/commit",
        headers=headers,
        data={**args, "candidate": result["candidate"], "operation": str(uuid4())},
    )
    assert current.json()["revision"] == 2
    now = page.request.get(root).json()
    page.goto(url + "&cpu")
    btn("评估记录").click()
    expect(first).to_contain_text("历史 V01")
    expect(first).to_contain_text("取轴干涉")
    snap("review-list")
    first.click()
    expect(saved).to_contain_text("历史评估 · 按 V01 复现，工位已到 V02")
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    snap("review-stale")
    btn("在现版复查").click()
    expect(page.locator(".review-from")).to_contain_text("当前 V02")
    check()
    expect(diff).to_contain_text("V01 → V02")
    expect(diff).to_contain_text("座体原件改变")
    expect(diff).to_contain_text("23.994791")
    expect(diff).to_contain_text("输入不变")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("review-narrow")
    btn("另存评估").click()
    page.get_by_label("评估名称").fill("新座复核")
    confirm_save()
    expect(saved).to_contain_text("已按 V02 复算核对")
    page.reload()
    btn("评估记录").click()
    page.locator(".review-entry").filter(has_text="新座复核").click()
    expect(diff).to_contain_text("V01 → V02")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.locator(".review-nav").scroll_into_view_if_needed()
    snap("review-rebase")
    delayed = []

    def hold(route):
        delayed.append((route, route.fetch(timeout=40000)))

    page.route("**/incoming/reviews/" + cards()[-1]["ref"]["id"], hold, times=1)
    btn("打开起点").click()
    for _ in range(100):
        if delayed:
            break
        page.wait_for_timeout(100)
    route, reply = delayed[0]
    assert reply.ok
    btn("取消读取").click()
    route.fulfill(response=reply)
    page.wait_for_timeout(200)
    expect(saved).to_contain_text("新座复核")
    assert len(cards()) == 4 and page.request.get(root).json() == now


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_revision_journey(workbench, saved_pair):
    import httpx

    page, base, shots, btn, snap, _ = workbench
    page.goto(base + "/?support=1&incoming=1")
    link = page.get_by_role("link", name="改版比对")
    expect(link).to_be_visible(timeout=45000)
    url = base + "/" + link.get_attribute("href")
    page.goto(url)
    expect(page.locator(".cmp-choices")).to_contain_text("需要两条已保存")
    root = base + "/api/projects/support"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        c = saved_pair(api, "bridge", "B2 平移", x=27)
        updated = api.get("/api/projects/support/incoming/reviews").json()
        initial = api.get("/api/projects/support").json()
    btn("刷新列表").click()
    old = page.locator("#cmp-before")
    new = page.locator("#cmp-after")
    confirm = page.get_by_role("checkbox")
    compare = btn("比对实体与装卸")
    summary = page.locator(".cmp-summary")
    view = page.locator(".incoming-view")
    old.select_option(a["ref"]["id"])
    new.select_option(b["ref"]["id"])
    expect(compare).to_be_disabled()
    confirm.check()
    btn("调换").click()
    expect(compare).to_be_disabled()
    btn("调换").click()
    confirm.check()
    snap("compare-source")
    compare.click()
    expect(summary).to_contain_text("总体积相同", timeout=40000)
    expect(summary).to_contain_text("6 个节点均分离")
    expect(summary).to_contain_text("干涉 8 mm³")
    snap("compare-regions")
    add = page.locator(".cmp-region").filter(has_text="加料区 1")
    add.click()
    expect(add).to_contain_text("X 15.5 至 19")
    expect(page.locator("svg[aria-label='外来件全部棱边投影']")).to_be_visible()
    snap("compare-lug")
    btn("旧件").click()
    expect(view).to_contain_text("旧件")
    page.wait_for_timeout(250)
    old_pic = page.locator(".model-view canvas").screenshot()
    btn("新件").click()
    page.wait_for_timeout(250)
    assert page.locator(".model-view canvas").screenshot() != old_pic
    page.locator("button.cmp-line").filter(has_text="第 1 段").click()
    expect(view).to_contain_text("23.997607")
    expect(view).to_contain_text("7.833236 mm³")
    snap("compare-sweep")
    with page.expect_download() as event:
        btn("导出比对").click()
    output = shots / "revision-export.json"
    event.value.save_as(output)
    receipt = json.loads(output.read_bytes())
    assert receipt["format"] == "cad-design/revision-1" and receipt["result"]["added"] == 56
    assert "mesh" not in output.read_text(encoding="utf-8").lower()
    btn("重新选择").click()
    old.select_option(b["ref"]["id"])
    new.select_option(c["ref"]["id"])
    confirm.check()
    btn("以新件位姿").click()
    expect(compare).to_be_disabled()
    confirm.check()
    compare.click()
    expect(summary).to_contain_text("未检出实体差异", timeout=40000)
    expect(summary).to_contain_text("原位姿不同")
    expect(summary).to_contain_text("1.5 mm")
    snap("compare-moved")
    page.goto(url + "&cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    old.select_option(a["ref"]["id"])
    new.select_option(b["ref"]["id"])
    confirm.check()
    compare.click()
    expect(summary).to_contain_text("加料 56 mm³", timeout=40000)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("compare-cpu")
    btn("重新选择").click()
    old.select_option(a["ref"]["id"])
    new.select_option(b["ref"]["id"])
    confirm.check()
    held = []

    def hold(route):
        held.append((route, route.fetch(timeout=40000)))

    page.route("**/incoming/compare", hold, times=1)
    compare.click()
    for _ in range(100):
        if held:
            break
        page.wait_for_timeout(100)
    route, reply = held[0]
    assert reply.ok
    btn("取消比对").click()
    new.select_option(c["ref"]["id"])
    route.fulfill(response=reply)
    page.wait_for_timeout(200)
    expect(summary).to_have_count(0)
    expect(confirm).not_to_be_checked()
    assert page.request.get(root).json() == initial
    assert page.request.get(root + "/incoming/reviews").json() == updated


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_adjust_journey(workbench, saved_pair):
    import httpx

    page, base, shots, btn, snap, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        records = api.get(archive).json()

    def begin(cpu=False):
        page.goto(base + "/?support=1&compare=1" + ("&cpu" if cpu else ""))
        page.locator("#cmp-before").select_option(a["ref"]["id"])
        page.locator("#cmp-after").select_option(b["ref"]["id"])
        page.get_by_role("checkbox").check()
        btn("比对实体与装卸").click()
        btn("试算新件避让").click()
        run = btn("生成并验证位置")
        expect(run).to_be_disabled()
        page.get_by_label("设计委托").fill("取轴至少留 1 mm，看看能怎么避让")
        page.get_by_label("目标来源").fill("工位任务 T01")
        page.get_by_label("总装方向").select_option("+X")
        page.get_by_label("上限 mm").fill("2")
        page.get_by_label("步距 mm").fill("1")
        page.get_by_label("调整许可来源").fill("布置确认 M02")
        expect(run).to_be_disabled()
        page.get_by_role("checkbox").check()
        if not cpu:
            snap("adjust-input")
        run.click()
        expect(page.locator(".adj-answer")).to_contain_text("移动 2 mm", timeout=45000)

    begin()
    screen = page.locator(".incoming-view")
    expect(screen).to_contain_text("原位轮廓")
    snap("adjust-auto")
    manual = page.get_by_label("补查位移 mm")
    manual.fill("2.1")
    expect(btn("导出试算")).to_be_disabled()
    btn("重新试算").click()
    expect(page.get_by_role("alert")).to_contain_text("超过许可范围")
    manual.fill("")
    btn("补查 1.5 mm").click()
    expect(manual).to_have_value("1.5")
    expect(page.locator(".adj-answer")).to_contain_text("移动 1.5 mm", timeout=45000)
    expect(page.locator(".adj-answer")).to_contain_text("未留偏差余量")
    snap("adjust-recommended")
    with page.expect_download() as event:
        btn("导出试算").click()
    path = shots / "adjust-export.json"
    event.value.save_as(path)
    assert json.loads(path.read_bytes())["plan"]["recommended"] == 2
    assert "mesh" not in path.read_text(encoding="utf-8").lower()
    btn("局部").click()
    snap("adjust-local")
    btn("原位轮廓").click()
    expect(screen).not_to_contain_text("原位轮廓")
    page.locator(".adj-table .adj-row").first.click()
    expect(screen).to_contain_text("7.833236 mm³")
    expect(btn("另存当前评估")).to_have_count(0)
    snap("adjust-conflict")
    page.locator(".adj-checks .adj-row").filter(has_text="节点 3").click()
    expect(screen).to_contain_text("Z 16 mm")
    page.locator(".adj-table .adj-row").nth(2).click()
    btn("另存当前评估").click()
    btn("返回试算").click()
    assert page.request.get(archive).json() == records
    btn("另存当前评估").click()
    page.get_by_label("评估名称").fill("B 让位试算")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=55000)
    snap("adjust-saved")
    btn("修改条件").click()
    expect(page.get_by_role("checkbox")).not_to_be_checked()
    assert page.request.get(root).json() == original
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 让位试算").click()
    page.locator(".adj-past summary").click()
    expect(page.locator(".adj-past")).to_contain_text("布置确认 M02")
    snap("adjust-reopen")
    page.set_viewport_size({"width": 390, "height": 844})
    begin(True)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("adjust-cpu")
    held = []

    def hold(route):
        held.append((route, route.fetch(timeout=45000)))

    page.route("**/incoming/adjust", hold, times=1)
    manual.fill("1.4")
    btn("重新试算").click()
    for _ in range(150):
        if held:
            break
        page.wait_for_timeout(100)
    route, response = held[0]
    assert response.ok
    btn("取消试算").click()
    btn("修改条件").click()
    route.fulfill(response=response)
    page.wait_for_timeout(250)
    expect(page.locator(".adj-answer")).to_have_count(0)
    expect(btn("生成并验证位置")).to_be_disabled()
    assert len(page.request.get(archive).json()["items"]) == 3
    assert page.request.get(root).json() == original


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_neighbor_journey(workbench, saved_pair):
    import httpx

    page, base, shots, btn, snap, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        c = saved_pair(api, "tab", "C 固定挡块", x=19, z=88)
        records = api.get(archive).json()

    def begin(cpu=False):
        page.goto(base + "/?support=1&compare=1" + ("&cpu" if cpu else ""))
        page.locator("#cmp-before").select_option(a["ref"]["id"])
        page.locator("#cmp-after").select_option(b["ref"]["id"])
        page.get_by_role("checkbox").check()
        btn("比对实体与装卸").click()
        btn("试算新件避让").click()
        run = btn("生成并验证位置")
        expect(run).to_be_disabled()
        page.get_by_label("设计委托").fill("取轴至少留 1 mm")
        page.get_by_label("目标来源").fill("取轴委托 T01")
        page.get_by_label("总装方向").select_option("+X")
        page.get_by_label("上限 mm").fill("2")
        page.get_by_label("步距 mm").fill("0.5")
        page.get_by_label("调整许可来源").fill("布置许可 M02")
        expect(run).to_be_disabled()
        btn("加入固定邻件").click()
        listing = page.locator(".nb-edit select")
        listing.select_option(c["ref"]["id"])
        page.get_by_label("两件净空 mm").fill("1", timeout=45000)
        source = page.get_by_label("邻件净空来源")
        source.fill("邻件边界 K02")
        fixed = page.locator(".nb-edit input[type=checkbox]")
        movable = page.locator(".adj-fields:not(.nb-edit) input[type=checkbox]")
        fixed.check()
        movable.check()
        source.fill("邻件边界 K03")
        expect(fixed).not_to_be_checked()
        expect(movable).not_to_be_checked()
        expect(run).to_be_disabled()
        fixed.check()
        movable.check()
        expect(page.locator(".incoming-view")).to_contain_text("金色固定")
        if not cpu:
            snap("neighbor-input")
        run.click()
        answer = page.locator(".adj-answer")
        expect(answer).to_contain_text("移动 2 mm", timeout=65000)
        expect(answer).to_contain_text("单件原建议 1.5 mm 已排除")
        expect(answer).to_contain_text("未留偏差余量")
        expect(page.locator(".nb-result")).to_contain_text("两件净空 1 mm")
        btn("两件定位").click()
        expect(page.locator('svg[aria-label="邻件最近点"] circle')).to_have_count(2)

    begin()
    snap("neighbor-result")
    rows = page.locator(".adj-table .adj-row")
    expect(rows).to_have_count(5)
    rows.first.click()
    btn("两件定位").click()
    expect(page.locator('svg[aria-label="两件交叠范围"] line')).to_have_count(12)
    expect(page.locator(".nb-result")).to_contain_text("交叠 24 mm³")
    snap("neighbor-overlap")
    rows.nth(2).click()
    expect(page.locator(".nb-info")).to_contain_text("两件接触")
    rows.nth(3).click()
    expect(page.locator(".nb-info")).to_contain_text("两件净空 0.5 mm")
    expect(btn("另存当前评估")).to_have_count(0)
    assert page.request.get(archive).json() == records
    rows.nth(4).click()
    with page.expect_download() as event:
        btn("导出试算").click()
    target = shots / "neighbor-export.json"
    event.value.save_as(target)
    assert "mesh" not in target.read_text(encoding="utf-8").lower()
    exported = json.loads(target.read_bytes())
    assert exported["format"] == "cad-design/adjustment-2"
    assert exported["plan"]["neighbors"][0]["item"]["ref"] == c["ref"]
    btn("另存当前评估").click()
    page.get_by_label("评估名称").fill("B 避让固定挡块")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=65000)
    btn("修改条件").click()
    expect(page.locator(".nb-edit input[type=checkbox]")).not_to_be_checked()
    btn("移除邻件").click()
    expect(page.locator(".incoming-view")).not_to_contain_text("金色固定")
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 避让固定挡块").click()
    page.locator(".nb-past summary").click(timeout=65000)
    expect(page.locator(".nb-past")).to_contain_text("邻件边界 K03")
    expect(page.locator(".nb-past")).to_contain_text("两件净空 1 mm")
    expect(page.locator(".incoming-view")).to_contain_text("金色固定")
    snap("neighbor-reopen")
    page.set_viewport_size({"width": 390, "height": 844})
    begin(True)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("neighbor-cpu")
    assert page.request.get(root).json() == original
    assert len(page.request.get(archive).json()["items"]) == 4


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_fixed_veto(workbench, saved_pair):
    import httpx

    page, base, _, btn, snap, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        g = saved_pair(api, "bridge", "G 原有挡轴", x=25, y=18)
        f = saved_pair(api, "gauge", "F 孔内量销", x=25, z=67)
        records = api.get(archive).json()
    page.goto(base + "/?support=1&compare=1")
    page.locator("#cmp-before").select_option(a["ref"]["id"])
    page.locator("#cmp-after").select_option(b["ref"]["id"])
    page.get_by_role("checkbox").check()
    btn("比对实体与装卸").click()
    btn("试算新件避让").click()
    page.get_by_label("设计委托").fill("取轴至少留 1 mm")
    page.get_by_label("目标来源").fill("取轴委托 T01")
    page.get_by_label("总装方向").select_option("+X")
    page.get_by_label("上限 mm").fill("2")
    page.get_by_label("步距 mm").fill("0.5")
    page.get_by_label("调整许可来源").fill("布置许可 M02")
    btn("加入固定邻件").click()

    def change(record):
        page.locator(".nb-edit select").select_option(record["ref"]["id"])
        expect(page.get_by_label("两件净空 mm")).to_have_value("")
        page.get_by_label("两件净空 mm").fill("1")
        page.get_by_label("邻件净空来源").fill("邻件边界 K03")
        page.locator(".nb-edit input[type=checkbox]").check()
        page.locator(".adj-fields:not(.nb-edit) input[type=checkbox]").check()
        with page.expect_response("**/incoming/adjust", timeout=60000) as response:
            btn("生成并验证位置").click()
        expect(page.locator(".adj-answer")).to_be_visible()
        return response.value.json()

    assert change(g)["recommended"] is None
    expect(page.locator(".adj-answer")).to_contain_text("已查位置均未达标")
    expect(page.locator(".adj-answer")).to_contain_text("只移动新件无法解决")
    expect(page.locator(".nb-info")).to_contain_text("两件净空 6 mm")
    expect(btn("另存当前评估")).to_have_count(0)
    btn("两件定位").click()
    page.locator(".nb-result button").filter(has_text="邻件自身未通过").click()
    expect(page.locator(".incoming-view")).to_contain_text("邻件 · 第 1 段")
    snap("neighbor-veto")
    btn("修改条件").click()
    result = change(f)
    page.locator(".adj-table .adj-row").last.click()
    btn("两件定位").click()
    expect(page.locator(".nb-info")).to_contain_text("包围盒重叠，实体仍分离")
    if result["options"][-1]["neighbors"][0]["exactGap"] < 1:
        expect(page.locator(".nb-info")).to_contain_text("临界值待复核")
        expect(btn("另存当前评估")).to_have_count(0)
    btn("看穿新件").click()
    expect(page.locator(".incoming-view")).to_contain_text("新件当前位置")
    expect(page.locator('svg[aria-label="外来件全部棱边投影"]')).to_have_count(1)
    expect(btn("原位轮廓")).to_have_count(0)
    snap("neighbor-pin")
    btn("看穿新件").click()
    expect(page.locator(".incoming-view")).not_to_contain_text("新件当前位置")
    assert page.request.get(root).json() == original
    assert page.request.get(archive).json() == records


def prepare_deviation(workbench, saved_pair):
    import httpx

    page, base, _, btn, _, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        c = saved_pair(api, "tab", "C 固定挡块", x=19, z=88)
        records = api.get(archive).json()

    def inputs(cpu=False):
        page.goto(base + "/?support=1&compare=1" + ("&cpu" if cpu else ""))
        page.locator("#cmp-before").select_option(a["ref"]["id"])
        page.locator("#cmp-after").select_option(b["ref"]["id"])
        page.get_by_role("checkbox").check()
        btn("比对实体与装卸").click()
        btn("试算新件避让").click()
        run = btn("生成并验证位置")
        expect(run).to_be_disabled()
        page.get_by_label("设计委托").fill("取轴至少留 1 mm")
        page.get_by_label("目标来源").fill("取轴委托 T01")
        page.get_by_label("总装方向").select_option("+X")
        page.get_by_label("上限 mm").fill("2.5")
        page.get_by_label("步距 mm").fill("0.5")
        page.get_by_label("调整许可来源").fill("布置许可 M02")
        expect(run).to_be_disabled()
        btn("加入固定邻件").click()
        listing = page.locator(".nb-edit select")
        listing.select_option(c["ref"]["id"])
        page.get_by_label("两件净空 mm").fill("1", timeout=45000)
        source = page.get_by_label("邻件净空来源")
        source.fill("邻件边界 K03")
        page.locator(".nb-edit input[type=checkbox]").check()
        btn("校核安装偏差").click()
        page.get_by_label("安装基准").fill("安装面 A")
        page.get_by_role("combobox", name="偏差正向").select_option("+X")
        page.get_by_label("下偏差 mm").fill("-0.2")
        page.get_by_label("上偏差 mm").fill("+0.2")
        page.get_by_label("偏差来源").fill("装配规范 P04")
        confirm = page.locator(".dv-edit input[type=checkbox]")
        expect(confirm).to_be_disabled()
        page.get_by_label("调整许可约束").select_option("actual")
        confirm.check()
        return run, confirm

    return inputs, root, archive, original, records


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_deviation_journey(workbench, saved_pair):
    page, base, shots, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_deviation(workbench, saved_pair)

    def begin(cpu=False):
        run, confirm = inputs(cpu)
        page.get_by_label("调整许可约束").select_option("nominal")
        expect(confirm).not_to_be_checked()
        confirm.check()
        page.locator(".adj-fields:not(.nb-edit):not(.dv-edit) input[type=checkbox]").check()
        if not cpu:
            snap("deviation-input")
        run.click()
        expect(page.locator(".adj-answer")).to_contain_text("移动 2.5 mm", timeout=60000)
        expect(page.locator(".dv-result")).to_contain_text("区间通过")
        expect(page.locator(".dv-result")).to_contain_text("下界 1.299999 mm")
        page.locator(".dv-link").click()
        expect(page.locator(".dv-result")).to_contain_text("缺 0.2 mm")
        expect(page.locator(".incoming-view")).to_contain_text("新件原点 (26.8, 0, 60)")
        expect(page.locator('svg[aria-label="邻件最近点"] circle')).to_have_count(2)
        expect(btn("另存当前评估")).to_have_count(0)

    begin()
    snap("deviation-fail")
    btn("回到公称").click()
    expect(page.locator(".incoming-view")).to_contain_text("新件原点 (27, 0, 60)")
    page.locator(".adj-table .adj-row").last.click()
    btn("查看偏差位姿").click()
    expect(page.locator(".incoming-view")).to_contain_text("新件原点 (27.3, 0, 60)")
    snap("deviation-result")
    with page.expect_download() as event:
        btn("导出试算").click()
    target = shots / "deviation-export.json"
    event.value.save_as(target)
    record = json.loads(target.read_bytes())
    assert record["format"] == "cad-design/adjustment-3"
    assert record["plan"]["request"]["deviation"]["low"] == "-0.2"
    assert "mesh" not in target.read_text(encoding="utf-8").lower()
    assert page.request.get(archive).json() == records
    btn("另存当前评估").click()
    page.get_by_label("评估名称").fill("B 保留安装余量")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=60000)
    btn("修改条件").click()
    expect(page.locator(".dv-edit input[type=checkbox]")).not_to_be_checked()
    btn("只查公称值").click()
    expect(btn("生成并验证位置")).to_be_disabled()
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 保留安装余量").click()
    page.locator(".dv-past > summary").click(timeout=60000)
    expect(page.locator(".dv-past")).to_contain_text("下界 1.299999 mm")
    expect(page.locator(".dv-past")).to_contain_text("装配规范 P04")
    snap("deviation-reopen")
    page.set_viewport_size({"width": 390, "height": 844})
    begin(True)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    caption = page.locator(".incoming-view").bounding_box()
    dots = page.locator('svg[aria-label="邻件最近点"] circle')
    for dot in dots.all():
        assert caption["y"] + caption["height"] < dot.bounding_box()["y"]
    snap("deviation-cpu")
    assert page.request.get(root).json() == original
    assert len(page.request.get(archive).json()["items"]) == 4


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_deviation_probe(workbench, saved_pair):
    page, _, shots, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_deviation(workbench, saved_pair)
    run, _ = inputs()
    page.locator(".adj-fields:not(.nb-edit):not(.dv-edit) input[type=checkbox]").check()
    run.click()
    answer = page.locator(".adj-answer")
    expect(answer).to_contain_text("已查位置均未达标", timeout=60000)
    expect(answer).to_contain_text("公称上限为 2.3 mm")
    expect(btn("另存当前评估")).to_have_count(0)
    page.locator(".adj-table .adj-row").last.click()
    expect(page.locator(".dv-result")).to_contain_text("实际位置越界 0.2 mm")
    snap("deviation-probe")
    with page.expect_response("**/incoming/adjust", timeout=60000) as received:
        btn("补查 2.25 mm").click()
    raw = received.value.json()
    raw.pop("neighborMeshes")
    expect(answer).to_contain_text("移动 2.25 mm", timeout=60000)
    expect(page.get_by_label("补查位移 mm")).to_have_value("2.25")
    expect(page.locator(".dv-result")).to_contain_text("下界 1.049999 mm")
    btn("查看偏差位姿").click()
    expect(page.locator(".incoming-view")).to_contain_text("新件原点 (27.05, 0, 60)")
    expect(btn("另存当前评估")).to_be_enabled()
    snap("deviation-verified")
    with page.expect_download() as event:
        btn("导出试算").click()
    path = shots / "deviation-probe.json"
    event.value.save_as(path)
    plan = json.loads(path.read_bytes())["plan"]
    assert raw == plan
    (shots / "deviation-probe-plan.json").write_text(
        json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    assert plan["request"]["manual"] == "2.25" and plan["request"]["deviation"]["scope"] == "actual"
    assert plan["recommended"] == 5 and plan["options"][5]["deviation"]["physical"] == [2.05, 2.45]
    assert page.request.get(root).json() == original
    assert page.request.get(archive).json() == records


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_travel_journey(workbench, saved_pair):
    import httpx

    page, base, shots, btn, snap, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        c = saved_pair(api, "tab", "H 途中挡块", x=45, z=88)
        records = api.get(archive).json()

    def inputs(cpu=False):
        page.goto(base + "/?support=1&compare=1" + ("&cpu" if cpu else ""))
        page.locator("#cmp-before").select_option(a["ref"]["id"])
        page.locator("#cmp-after").select_option(b["ref"]["id"])
        page.get_by_role("checkbox").check()
        btn("比对实体与装卸").click()
        btn("试算新件避让").click()
        run = btn("生成并验证位置")
        expect(run).to_be_disabled()
        page.get_by_label("设计委托").fill("取轴至少留 1 mm")
        page.get_by_label("目标来源").fill("取轴委托 T01")
        page.get_by_label("总装方向").select_option("+X")
        page.get_by_label("上限 mm").fill("40")
        page.get_by_label("步距 mm").fill("40")
        page.get_by_label("调整许可来源").fill("布置许可 M03")
        expect(run).to_be_disabled()
        btn("加入固定邻件").click()
        listing = page.locator(".nb-edit select")
        listing.select_option(c["ref"]["id"])
        page.get_by_label("两件净空 mm").fill("1", timeout=45000)
        source = page.get_by_label("邻件净空来源")
        source.fill("邻件边界 K03")
        page.locator(".nb-edit input[type=checkbox]").check()
        enable_travel(page, btn, run)
        if not cpu:
            snap("travel-input")
        run.click()
        expect(page.locator(".adj-answer")).to_contain_text(
            "终态可用，尚无可直移方案", timeout=60000
        )
        expect(page.locator(".tr-result")).to_contain_text("途中干涉")
        expect(page.locator(".tr-result")).to_contain_text("交叠 48 mm³")
        expect(page.locator(".incoming-view")).to_contain_text("原点 (45, 0, 60)")
        expect(page.locator('svg[aria-label="两件交叠范围"]')).to_be_visible()
        expect(btn("另存当前评估")).to_have_count(0)
        expect(btn("补查 6 mm")).to_be_enabled()

    def download(name):
        with page.expect_download() as event:
            btn("导出试算").click()
        target = shots / (name + ".json")
        event.value.save_as(target)
        doc = json.loads(target.read_bytes())
        assert doc["format"] == "cad-design/adjustment-4"
        assert "mesh" not in target.read_text(encoding="utf-8").lower()
        return doc["plan"]

    inputs()
    snap("travel-blocked")
    cross = download("travel-cross")
    assert cross["terminalRecommended"] == 1 and cross["recommended"] is None
    assert cross["options"][1]["travel"]["at"] == 20
    btn("回到终态").click()
    expect(page.locator(".incoming-view")).to_contain_text("新件原点 (65, 0, 60)")
    expect(page.locator('svg[aria-label="两件交叠范围"]')).to_have_count(0)
    snap("travel-terminal")
    btn("查看行程点").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (45, 0, 60)")
    with page.expect_response("**/incoming/adjust", timeout=60000) as received:
        btn("补查 6 mm").click()
    raw = received.value.json()
    raw.pop("neighborMeshes")
    expect(page.locator(".adj-answer")).to_contain_text("移动 6 mm", timeout=60000)
    expect(page.locator(".tr-result")).to_contain_text("全程通过")
    expect(btn("另存当前评估")).to_be_enabled()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (31, 0, 60)")
    assert raw == download("travel-probe")
    assert raw["options"][2]["travel"] == cross["options"][1]["travel"]
    assert raw["request"]["manual"] == "6" and raw["recommended"] == 1
    snap("travel-solution")
    page.get_by_label("补查位移 mm").fill("5")
    expect(btn("另存当前评估")).to_have_count(0)
    expect(btn("导出试算")).to_be_disabled()
    page.get_by_label("补查位移 mm").fill("6")
    btn("查看行程点").click()
    expect(page.locator(".incoming-view")).to_contain_text("落座轴件")
    expect(page.locator('svg[aria-label="落座轴件最近点"] circle')).to_have_count(2)
    snap("travel-check")
    assert page.request.get(archive).json() == records
    btn("另存当前评估").click()
    page.get_by_label("评估名称").fill("B 现场调节")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=60000)
    btn("修改条件").click()
    expect(page.locator(".tr-edit input[type=checkbox]")).not_to_be_checked()
    expect(btn("生成并验证位置")).to_be_disabled()
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 现场调节").click()
    page.locator(".tr-past > summary").click(timeout=60000)
    expect(page.locator(".tr-past")).to_contain_text("全程通过")
    expect(page.locator(".tr-past")).to_contain_text("调节工序 S06")
    expect(page.locator(".tr-past")).to_contain_text("4 项过程依据")
    snap("travel-reopen")
    page.set_viewport_size({"width": 390, "height": 844})
    inputs(True)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    cap = page.locator(".incoming-view").bounding_box()
    for corner in page.locator('svg[aria-label="两件交叠范围"] line').all():
        assert cap["y"] + cap["height"] < corner.bounding_box()["y"]
    snap("travel-cpu")
    assert page.request.get(root).json() == original
    assert len(page.request.get(archive).json()["items"]) == 4


def enable_travel(page, btn, run):
    btn("核查现场直移").click()
    confirm = page.locator(".tr-edit input[type=checkbox]")
    page.get_by_label("过程净空 mm").fill("1")
    page.get_by_label("工序来源").fill("调节工序 S06")
    expect(confirm).to_be_disabled()
    page.get_by_label("调节工序").select_option("seated")
    expect(page.locator(".incoming-view")).to_contain_text("工序预览 · 落座轴件")
    expect(page.locator(".incoming-view")).not_to_contain_text("轴移 Y")
    confirm.check()
    agree = page.locator(".adj-fields:not(.nb-edit):not(.dv-edit) input[type=checkbox]")
    agree.check()
    expect(run).to_be_enabled()
    page.get_by_label("工序来源").fill("调节工序 S07")
    expect(confirm).not_to_be_checked()
    expect(agree).not_to_be_checked()
    expect(run).to_be_disabled()
    page.get_by_label("工序来源").fill("调节工序 S06")
    confirm.check()
    agree.check()


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_travel_start(workbench, saved_pair):
    page, _, _, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_deviation(workbench, saved_pair)
    run, _ = inputs()
    enable_travel(page, btn, run)
    run.click()
    expect(page.locator(".adj-answer")).to_contain_text("已查", timeout=60000)
    page.get_by_label("补查位移 mm").fill("2.25")
    with page.expect_response("**/incoming/adjust", timeout=60000) as response:
        btn("重新试算").click()
    assert response.value.json()["terminalRecommended"] == 5
    expect(page.locator(".tr-result")).to_contain_text("起点干涉", timeout=60000)
    expect(page.locator(".tr-result")).to_contain_text("装入路径仍未核查")
    expect(page.locator(".dv-panel:not(:has(.tr-result))")).to_contain_text("区间通过")
    expect(page.locator(".incoming-view")).to_contain_text("原点 (25, 0, 60)")
    expect(btn("另存当前评估")).to_have_count(0)
    snap("travel-start")
    btn("查看偏差位姿").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (27.05, 0, 60)")
    btn("查看行程点").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (25, 0, 60)")
    assert page.request.get(root).json() == original
    assert page.request.get(archive).json() == records


def prepare_sight(workbench, saved_pair):
    import httpx

    page, base, _, btn, snap, _ = workbench
    root = base + "/api/projects/support"
    archive = root + "/incoming/reviews"
    with httpx.Client(base_url=base, timeout=90, trust_env=False) as api:
        original = api.get(root).raise_for_status().json()
        a = saved_pair(api, "outer", "A 外侧薄耳")
        b = saved_pair(api, "bridge", "B 内侧薄耳")
        c = saved_pair(api, "tab", "H 途中挡块", x=45, z=88)
        shield = saved_pair(api, "tab", "C 遮挡片", x=19, z=60)
        records = api.get(archive).json()

    def inputs(cpu=False, screen=False, signed=False, multiple=None):
        page.goto(base + "/?support=1&compare=1" + ("&cpu" if cpu else ""))
        page.locator("#cmp-before").select_option(a["ref"]["id"])
        page.locator("#cmp-after").select_option(b["ref"]["id"])
        page.get_by_role("checkbox").check()
        btn("比对实体与装卸").click()
        btn("试算新件避让").click()
        run = btn("生成并验证位置")
        expect(run).to_be_disabled()
        page.get_by_label("设计委托").fill("取轴至少留 1 mm")
        page.get_by_label("目标来源").fill("取轴委托 T01")
        page.get_by_label("总装方向").select_option("+X")
        page.get_by_label("上限 mm").fill("4" if multiple else "3" if screen else "6")
        page.get_by_label("步距 mm").fill("2" if multiple else "6")
        page.get_by_label("调整许可来源").fill("布置许可 M03")
        expect(run).to_be_disabled()
        btn("加入固定邻件").click()
        listing = page.locator(".nb-edit select")
        listing.select_option((shield if screen else c)["ref"]["id"])
        page.get_by_label("两件净空 mm").fill("1", timeout=45000)
        source = page.get_by_label("邻件净空来源")
        source.fill("邻件边界 K03")
        page.locator(".nb-edit input[type=checkbox]").check()
        if signed:
            btn("校核安装偏差").click()
            page.get_by_label("安装基准").fill("安装面 A")
            page.get_by_role("combobox", name="偏差正向").select_option("+X")
            page.get_by_label("下偏差 mm").fill("-0.2")
            page.get_by_label("上偏差 mm").fill("+0.2")
            page.get_by_label("偏差来源").fill("装配规范 P04")
            page.get_by_label("调整许可约束").select_option("actual")
            page.locator(".dv-edit input[type=checkbox]").check()
        if not screen:
            enable_travel(page, btn, run)
        btn("核查测量功能").click()
        for name, value in (
            ("局部 X", "0"),
            ("局部 Y", "6"),
            ("局部 Z", "3"),
            ("目标带总装 Y 下限", "-2"),
            ("目标带总装 Y 上限", "2"),
            ("工作距离下限", "3"),
            ("工作距离上限", "7"),
            ("测量依据", "检测方案 Q08"),
        ):
            page.get_by_label(name, exact=True).fill(value)
        confirm = page.locator(".ms-edit input[type=checkbox]")
        expect(confirm).to_be_disabled()
        page.get_by_role("combobox", name="局部方向", exact=True).select_option("+Y")
        page.get_by_role("combobox", name="测量目标", exact=True).select_option("seated-od")
        confirm.check()
        agree = page.locator(".adj-fields:not(.nb-edit):not(.dv-edit) input[type=checkbox]")
        agree.check()
        page.get_by_label("测量依据").fill("检测方案 Q09")
        expect(confirm).not_to_be_checked()
        expect(agree).not_to_be_checked()
        expect(run).to_be_disabled()
        page.get_by_label("测量依据").fill("检测方案 Q08")
        confirm.check()
        if multiple:
            multiple()
            agree = page.locator(
                ".adj-fields:not(.nb-edit):not(.dv-edit):not(.ip-confirm) input[type=checkbox]"
            )
        agree.check()
        if not cpu and not screen and not signed and not multiple:
            snap("sight-input")
        with page.expect_response("**/incoming/adjust", timeout=60000) as event:
            run.click()
        data = event.value.json()
        data.pop("neighborMeshes")
        expect(page.locator(".ms-result")).to_be_visible(timeout=60000)
        expect(page.locator('svg[aria-label="测量中心线与目标带"] polygon')).to_have_count(2)
        return data

    return inputs, root, archive, original, records


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_sight_journey(workbench, saved_pair):
    page, _, shots, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_sight(workbench, saved_pair)

    def downloaded(name, raw):
        with page.expect_download() as event:
            btn("导出试算").click()
        path = shots / ("sight-" + name + ".json")
        event.value.save_as(path)
        doc = json.loads(path.read_bytes())
        assert doc["format"] == "cad-design/adjustment-5" and raw == doc["plan"]
        assert "mesh" not in path.read_text(encoding="utf-8").lower()
        (shots / ("sight-" + name + "-plan.json")).write_text(
            json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    lost = inputs()
    expect(page.locator(".adj-answer")).to_contain_text("测量条件未通过")
    expect(page.locator(".tr-result")).to_contain_text("全程通过")
    expect(page.locator(".ms-result")).to_contain_text("9.2833097 mm")
    expect(page.locator(".incoming-view")).to_contain_text("工作距离超限")
    expect(btn("另存当前评估")).to_have_count(0)
    assert lost["mechanicalRecommended"] == 1 and lost["recommended"] is None
    snap("sight-lost")
    downloaded("lost", lost)
    page.locator(".adj-table .adj-row").first.click()
    expect(page.locator(".ms-result")).to_contain_text("3.2833097 mm")
    expect(btn("另存当前评估")).to_have_count(0)
    snap("sight-origin")
    with page.expect_response("**/incoming/adjust", timeout=60000) as proposal:
        btn("补查 3 mm").click()
    probe = proposal.value.json()
    probe.pop("neighborMeshes")
    expect(page.locator(".adj-answer")).to_contain_text("移动 3 mm", timeout=60000)
    expect(page.locator(".ms-result")).to_contain_text("测量几何通过")
    expect(page.locator(".ms-result")).to_contain_text("6.2833097 mm")
    expect(btn("另存当前评估")).to_be_enabled()
    page.locator(".ms-result summary").click()
    expect(page.locator(".ms-result")).to_contain_text("外圆交点 (15.7166903, 0, 63)")
    snap("sight-probe")
    downloaded("probe", probe)
    btn("查看行程点").click()
    expect(page.locator('svg[aria-label="测量中心线与目标带"]')).to_have_count(0)
    btn("查看测量线").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (28, 0, 60)")
    page.get_by_label("补查位移 mm").fill("4")
    expect(btn("导出试算")).to_be_disabled()
    expect(btn("另存当前评估")).to_have_count(0)
    page.get_by_label("补查位移 mm").fill("3")
    btn("修改条件").click()
    expect(page.locator(".ms-edit input[type=checkbox]")).not_to_be_checked()
    expect(btn("生成并验证位置")).to_be_disabled()
    blocked = inputs(screen=True)
    assert blocked["options"][1]["mechanical"] and blocked["recommended"] is None
    expect(page.locator(".ms-result")).to_contain_text("固定邻件遮挡")
    expect(page.locator('[aria-label="遮挡点"]')).to_be_visible()
    expect(btn("另存当前评估")).to_have_count(0)
    downloaded("screen", blocked)
    snap("sight-screen")
    page.set_viewport_size({"width": 390, "height": 844})
    inputs(cpu=True)
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    cap = page.locator(".incoming-view").bounding_box()
    for selector in ("rect", "circle"):
        marker = page.locator('svg[aria-label="测量中心线与目标带"] ' + selector).bounding_box()
        assert marker and cap["y"] + cap["height"] < marker["y"]
    snap("sight-cpu")
    assert page.request.get(root).json() == original
    assert page.request.get(archive).json() == records


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_sight_signed(workbench, saved_pair):
    page, base, _, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_sight(workbench, saved_pair)
    inputs(signed=True)
    page.get_by_label("补查位移 mm").fill("3")
    btn("重新试算").click()
    expect(page.locator(".adj-answer")).to_contain_text("移动 3 mm", timeout=60000)
    expect(page.locator(".ms-result")).to_contain_text("整个区间通过")
    expect(page.locator(".incoming-view")).to_contain_text("原点 (28.2, 0, 60)")
    btn("-0.2 mm").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (27.8, 0, 60)")
    expect(page.locator(".ms-result")).to_contain_text("6.0833097 mm")
    snap("sight-signed")
    assert page.request.get(archive).json() == records
    btn("另存当前评估").click()
    page.get_by_label("评估名称").fill("B 测量点 Q08")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=60000)
    item = page.request.get(archive).json()["items"][0]
    assert item["placement"]["x"] == 28
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 测量点 Q08").click()
    page.locator(".ms-past > summary").click(timeout=60000)
    expect(page.locator(".ms-past")).to_contain_text("整个区间通过")
    expect(page.locator(".ms-past")).to_contain_text("检测方案 Q08")
    expect(page.locator(".ms-past")).to_contain_text("6.4833097 mm")
    snap("sight-reopen")
    assert page.request.get(root).json() == original
    assert len(page.request.get(archive).json()["items"]) == 5


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_inspection_journey(workbench, saved_pair):
    page, base, shots, btn, snap, _ = workbench
    inputs, root, archive, original, records = prepare_sight(workbench, saved_pair)

    def set_group(mode="same", owner="either"):
        btn("增加测点与分工").click()

        def select(name, value):
            page.get_by_role("combobox", name=name, exact=True).select_option(value)

        def fill(name, value):
            page.get_by_label(name, exact=True).fill(value)

        select("布置要求", mode)
        fill("分工依据", "分工纪要 M12")
        fill("任务编号", "P01")
        fill("要求版次", "R1")
        select("工位归属", "A")
        btn("编辑测点 2").click()
        fill("任务编号", "P01")
        expect(page.locator(".ip-edit")).to_contain_text("任务编号重复")
        fill("任务编号", "P02")
        fill("要求版次", "R2")
        select("工位归属", owner)
        for k, v in (
            ("局部 X", "2"),
            ("目标带总装 Y 下限", "1"),
            ("目标带总装 Y 上限", "3"),
            ("工作距离下限", "6"),
            ("工作距离上限", "10"),
            ("测量依据", "检测方案 Q09"),
        ):
            fill(k, v)
        group = page.locator(".ip-confirm input[type=checkbox]")
        expect(group).to_be_disabled()
        page.locator(".ms-edit input[type=checkbox]").check()
        group.check()
        fill("要求版次", "R3")
        expect(group).not_to_be_checked()
        expect(btn("生成并验证位置")).to_be_disabled()
        fill("要求版次", "R2")
        group.check()
        if mode == "same":
            page.locator(".ip-edit").scroll_into_view_if_needed()
            snap("inspection-input")

    def retain(label, data):
        with page.expect_download() as e:
            btn("导出试算").click()
        dest = shots / ("inspection-" + label + ".json")
        e.value.save_as(dest)
        doc = json.loads(dest.read_bytes())
        assert doc["format"] == "cad-design/adjustment-6" and doc["plan"] == data
        assert "mesh" not in dest.read_text(encoding="utf-8").lower()
        (shots / ("inspection-" + label + "-plan.json")).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )

    initial = inputs(multiple=set_group)
    expect(page.locator(".ip-result")).to_contain_text("未找到共同位置")
    expect(btn("另存当前评估")).to_have_count(0)
    expect(page.locator(".incoming-view")).to_contain_text("P02 · 工作距离过短")
    snap("inspection-disjoint")
    retain("common", initial)
    btn("P01 位移 4 mm 未过").click()
    expect(page.locator(".incoming-view")).to_contain_text("P01 · 工作距离超限")
    expect(page.locator(".ms-result")).to_contain_text("7.2833097 mm")
    with page.expect_response("**/incoming/adjust", timeout=60000) as event:
        btn("补查 3 mm").click()
    probe = event.value.json()
    probe.pop("neighborMeshes")
    expect(page.locator(".ip-result")).to_contain_text("分工方案通过", timeout=60000)
    btn("P02 位移 3 mm 通过").click()
    expect(page.locator(".incoming-view")).to_contain_text("P02 · 测量几何通过")
    expect(page.locator(".ms-result")).to_contain_text("总装 Y 1 至 3")
    snap("inspection-probe")
    retain("probe", probe)
    page.get_by_label("补查位移 mm").fill("3.2")
    expect(btn("导出试算")).to_be_disabled()
    expect(btn("另存当前评估")).to_have_count(0)
    btn("修改条件").click()
    expect(page.locator(".ip-confirm input")).not_to_be_checked()
    expect(btn("生成并验证位置")).to_be_disabled()
    data = inputs(multiple=lambda: set_group("split", "B"))
    assert data["coverage"]["state"] == "ready"
    btn("P02 位移 4 mm 通过").click()
    expect(page.locator(".incoming-view")).to_contain_text("原点 (29, 0, 60)")
    snap("inspection-split")
    retain("split", data)
    btn("另存当前评估").click()
    expect(page.locator(".adj-details")).to_contain_text("A 处 2 mm P01，B 处 4 mm P02")
    page.get_by_label("评估名称").fill("B 双测点 M12")
    btn("确认另存").click()
    expect(page.locator(".adj-details")).to_contain_text("已另存", timeout=60000)
    item = page.request.get(archive).json()["items"][0]
    assert item["placement"]["x"] == 29
    page.goto(base + "/?support=1&incoming=1")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 双测点 M12").click()
    page.locator(".ip-past > summary").click(timeout=60000)
    expect(page.locator(".ip-past")).to_contain_text("工位 A · 2 mm · P01")
    expect(page.locator(".ip-past")).to_contain_text("工位 B · 4 mm · P02")
    page.locator(".ip-past details > summary").filter(has_text="P02").click()
    expect(page.locator(".ip-past")).to_contain_text("7.2833097 mm")
    snap("inspection-reopen")
    page.set_viewport_size({"width": 390, "height": 844})
    pending = inputs(cpu=True, multiple=lambda: set_group("split", "pending"))
    assert pending["recommended"] is None and pending["coverage"]["state"] == "pending"
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    expect(btn("另存当前评估")).to_have_count(0)
    expect(page.locator(".ip-result")).to_contain_text("可行分工待确认")
    btn("P02 位移 4 mm 通过").click()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("inspection-cpu")
    assert page.request.get(root).json() == original
    assert page.request.get(archive).json()["items"][1:] == records["items"]


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_carrier_journey(workbench, saved_pair):
    import httpx
    from test_carrier import setup_head

    page, base, shots, btn, snap, _ = workbench
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=90, trust_env=False
    ) as api:
        setup_head(api, saved_pair)
    root = "/api/projects/support"
    keys = [base + root, base + root + "/incoming/reviews", base + root + "/tasks"]
    original = [page.request.get(k).json() for k in keys]

    def enter(suffix=""):
        page.goto(base + "/?support=1&incoming=1" + suffix)
        btn("评估记录").click()
        page.locator(".review-list button").filter(has_text="B 双测点 M12").click()
        btn("设计安装件").click(timeout=60000)

    enter()
    proof = page.locator(".cr-proof")
    expect(btn("生成并核查")).to_be_disabled()
    page.get_by_label("检测头接口依据").fill("检测头接口 H12")
    page.get_by_label("基座与空间依据").fill("支架布置 F03")
    toe = page.get_by_label("底脚内伸 mm")
    expect(toe).to_have_value("3")
    toe.fill("6")
    page.locator(".cr-check input").check()
    btn("生成并核查").click()
    expect(proof).to_contain_text("支承座干涉 192 mm³", timeout=60000)
    expect(btn("导出设计包")).to_be_disabled()
    expect(page.get_by_label("两件交叠范围")).to_be_visible()
    snap("carrier-hit")
    btn("按建议重算").click()
    expect(proof).to_contain_text("公称几何通过", timeout=60000)
    expect(toe).to_have_value("3")
    expect(page.get_by_label("底脚至支承座")).to_be_visible()
    expect(proof).to_contain_text("基座 80 mm²")
    expect(proof).to_contain_text("支承座净空、贴合宽度、外侧空间已到边界")
    snap("carrier-clear")
    btn("P02 通畅").click()
    expect(page.get_by_label("测量中心线与目标带")).to_be_visible()
    expect(proof).to_contain_text("测量线至安装件 12 mm")
    snap("carrier-ray")
    wall = page.get_by_label("板厚 mm")
    wall.fill("5")
    expect(proof).to_have_count(0)
    expect(btn("导出设计包")).to_be_disabled()
    btn("生成并核查").click()
    expect(proof).to_contain_text("公称几何通过", timeout=60000)
    with page.expect_download(timeout=60000) as download:
        btn("导出设计包").click()
    path = shots / "carrier-edit.zip"
    download.value.save_as(path)
    page.get_by_label("外侧上限 X mm").fill("39")
    expect(btn("生成并核查")).to_be_disabled()
    expect(btn("导出设计包")).to_be_disabled()
    btn("返回评估").click()
    expect(btn("设计安装件")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    enter("&cpu")
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    expect(btn("重开安装件包")).to_be_visible()
    page.locator('.carrier input[type="file"]').set_input_files(path)
    expect(proof).to_contain_text("公称几何通过", timeout=60000)
    expect(wall).to_have_value("5")
    expect(page.locator(".carrier aside")).to_contain_text("原包已复算")
    btn("P01 通畅").click()
    expect(page.get_by_label("测量中心线与目标带")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    expect(proof).to_contain_text("支承座净空、贴合宽度已到边界")
    snap("carrier-cpu")
    assert [page.request.get(k).json() for k in keys] == original


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_carrier_split(workbench, saved_pair):
    import httpx
    from test_carrier import CARRIER, conditions, setup_head

    page, base, _shots, btn, snap, _ = workbench
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=90, trust_env=False
    ) as api:
        other, split, _, _ = setup_head(api, saved_pair, full=True)
        req = conditions(other)
        trial = api.post(CARRIER, json=req).raise_for_status().json()
        packed = (
            api.post(CARRIER + "/export", json={"request": req, "receipt": trial["receipt"]})
            .raise_for_status()
            .content
        )
        assert split["placement"]["x"] == 29
    page.goto(base + "/?support=1&incoming=1&cpu")
    btn("评估记录").click()
    page.locator(".review-list button").filter(has_text="B 分工").click()
    btn("设计安装件").click(timeout=60000)
    chooser = page.get_by_label("分工位置")
    area = page.locator(".carrier aside")
    wall = page.get_by_label("板厚 mm")
    toe = page.get_by_label("底脚内伸 mm")
    source = page.get_by_label("检测头接口依据")

    def generate():
        source.fill("检测头接口 H12")
        page.get_by_label("基座与空间依据").fill("支架布置 F03")
        page.locator(".cr-check input").check()
        btn("生成并核查").click()
        expect(area).to_contain_text("公称几何通过", timeout=60000)

    expect(chooser).to_have_value("B")
    expect(wall).to_have_value("5")
    expect(toe).to_have_value("4")
    expect(area).to_contain_text("贴面 X 35")
    generate()
    btn("P02 通畅").click()
    expect(page.locator(".incoming-view")).to_contain_text("7.28331 mm")
    expect(btn("P01 通畅")).to_have_count(0)
    chooser.select_option("A")
    expect(source).to_have_value("")
    expect(wall).to_have_value("6")
    expect(toe).to_have_value("2")
    expect(area).to_contain_text("贴面 X 33")
    expect(btn("生成并核查")).to_be_disabled()
    expect(btn("导出设计包")).to_be_disabled()
    expect(page.locator(".incoming-view")).to_contain_text("原点 X 27")
    generate()
    btn("P01 通畅").click()
    expect(btn("P02 通畅")).to_have_count(0)
    expect(page.locator(".incoming-view")).to_contain_text("5.28331 mm")
    expect(page.get_by_label("测量中心线与目标带")).to_be_visible()
    snap("carrier-split")
    page.locator('.carrier input[type="file"]').set_input_files(
        {"name": "different.zip", "mimeType": "application/zip", "buffer": packed}
    )
    expect(area).to_contain_text("原包属于另一条评估", timeout=60000)
    expect(chooser).to_have_value("A")
    expect(page.locator(".incoming-view")).to_contain_text("5.28331 mm")
    expect(toe).to_have_value("2")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_chain_journey(workbench, saved_pair):
    import httpx
    from test_carrier import CARRIER, ROOT, setup_head

    page, base, shots, btn, snap, _ = workbench
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=90, trust_env=False
    ) as api:
        setup_head(api, saved_pair)
    keys = [base + ROOT, base + ROOT + "/incoming/reviews", base + ROOT + "/tasks"]
    initial = [page.request.get(k).json() for k in keys]

    def enter(suffix=""):
        page.goto(base + "/?support=1&incoming=1" + suffix)
        btn("评估记录").click()
        page.locator(".review-list button").filter(has_text="B 双测点 M12").click()
        btn("设计安装件").click(timeout=70000)

    enter()
    page.get_by_label("检测头接口依据").fill("检测头接口 H12")
    page.get_by_label("基座与空间依据").fill("支架布置 F03")
    page.locator(".cr-check input").check()
    with page.expect_response(lambda r: r.url == base + CARRIER, timeout=70000):
        btn("生成并核查").click()
    expect(page.locator(".cr-proof")).to_contain_text("公称几何通过")
    btn("安装尺寸链").click()
    expect(btn("分析尺寸链")).to_be_disabled()
    for k, v in [
        ("装配依据", "装配 K2"),
        ("加工依据", "机加公差 K1"),
        ("基座边界依据", "接口 K3"),
        ("改型许可依据", "改型纪要 M1"),
    ]:
        page.get_by_label(k).fill(v)
    btn("分析尺寸链").click()
    analysis = page.locator(".ch-analysis")
    proof = page.locator(".ch-proof")
    check = page.locator(".chain .cr-check input")
    expect(analysis).to_contain_text("缺 0.65 mm")
    expect(analysis).to_contain_text("基座加长许可不足")
    expect(btn("核查建议改型")).to_have_count(0)
    expect(btn("核查原件")).to_be_disabled()
    expect(btn("导出改型包")).to_be_disabled()
    check.check()
    btn("核查原件").click()
    expect(proof).to_contain_text("极限条件不满足", timeout=70000)
    expect(page.locator(".incoming-view")).to_contain_text("支承座净空 0.8 mm")
    expect(page.get_by_label("底脚至支承座")).to_be_visible()
    snap("chain-fail")
    btn("最小贴合").click()
    expect(page.get_by_label("底脚贴合宽度")).to_be_visible()
    expect(page.locator(".incoming-view")).to_contain_text("贴合 4.75 mm")
    expect(btn("导出改型包")).to_be_disabled()
    btn("修改条件").click()
    expect(proof).to_have_count(0)
    btn("改型委托示例").click()
    expect(btn("分析尺寸链")).to_be_disabled()
    page.get_by_label("改型许可依据").fill("改型纪要 M1")
    snap("chain-input")
    btn("分析尺寸链").click()
    expect(analysis).to_contain_text("基座毛坯 +312 mm³")
    expect(btn("核查建议改型")).to_be_disabled()
    snap("chain-plan")
    check.check()
    btn("核查建议改型").click()
    expect(proof).to_contain_text("X 尺寸链通过", timeout=70000)
    expect(page.locator(".incoming-view")).to_contain_text("支承座净空 1.1 mm")
    btn("最外侧").click()
    expect(page.locator(".incoming-view")).to_contain_text("外侧 X 39.9")
    btn("最小贴合").click()
    expect(page.locator(".incoming-view")).to_contain_text("贴合 5.1 mm")
    snap("chain-pass")
    btn("P02 通过").click()
    expect(page.get_by_label("测量中心线与目标带")).to_be_visible()
    expect(page.locator(".incoming-view")).to_contain_text("6.38331 mm")
    snap("chain-ray")
    with page.expect_download(timeout=70000) as event:
        btn("导出改型包").click()
    archive = shots / "chain-web.zip"
    event.value.save_as(archive)
    btn("修改条件").click()
    page.get_by_label("共同安装 ±").fill("0.2")
    expect(btn("导出改型包")).to_be_disabled()
    expect(proof).to_have_count(0)
    page.set_viewport_size({"width": 390, "height": 844})
    enter("&cpu")
    btn("安装尺寸链").click()
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    page.locator('.chain input[type="file"]').set_input_files(archive)
    expect(proof).to_contain_text("X 尺寸链通过", timeout=70000)
    expect(page.locator(".ch-intro")).to_contain_text("原始设计包已按历史工位复算")
    btn("最小贴合").click()
    expect(page.get_by_label("底脚贴合宽度")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("chain-cpu")
    assert [page.request.get(k).json() for k in keys] == initial


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_joint_journey(workbench, saved_pair):
    import httpx
    from test_carrier import ROOT
    from test_chain import CHAIN
    from test_joint import prepare

    page, base, shots, btn, snap, _ = workbench
    parent = shots / "source-chain.zip"
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=120, trust_env=False
    ) as client:
        old = prepare(client, saved_pair)
        parent.write_bytes(client.post(CHAIN + "/export", json=old).raise_for_status().content)
    keys = [base + ROOT, base + ROOT + "/incoming/reviews", base + ROOT + "/tasks"]
    initial = [page.request.get(k).json() for k in keys]

    def enter(suffix=""):
        page.goto(base + "/?support=1&incoming=1" + suffix)
        btn("评估记录").click()
        page.locator(".review-list button").filter(has_text="B 双测点 M12").click()
        btn("设计安装件").click(timeout=90000)
        btn("安装尺寸链").click(timeout=90000)

    enter()
    page.locator('.chain input[type="file"]').set_input_files(parent)
    btn("设计基座连接").click(timeout=90000)
    expect(btn("分析连接")).to_be_disabled()

    def fill(key, text):
        page.get_by_label(key, exact=True).fill(text)

    for k, v in [
        ("孔加工依据", "孔组 P6"),
        ("通道依据", "装配 A6"),
        ("紧固件依据", "配套 F2"),
        ("连接许可依据", "设计纪要 S2"),
    ]:
        fill(k, v)
    btn("分析连接").click()
    plan = page.locator(".joint .ch-analysis")
    proof = page.locator(".joint .ch-proof")
    expect(plan).to_contain_text("还差 2.2 mm")
    expect(btn("重建并核查连接")).to_have_count(0)
    expect(btn("导出连接包")).to_be_disabled()
    snap("joint-top")
    btn("修改连接条件").click()
    btn("下装委托示例").click()
    expect(btn("分析连接")).to_be_disabled()
    fill("连接许可依据", "设计纪要 S2")
    fill("基座下净深", "30")
    snap("joint-input")

    def run():
        btn("分析连接").click()
        expect(btn("重建并核查连接")).to_be_disabled()
        page.locator(".cr-check input").check()
        btn("重建并核查连接").click()

    run()
    expect(proof).to_contain_text("连接条件不满足", timeout=90000)
    expect(proof).to_contain_text("当前位置侵入 2 mm")
    expect(page.get_by_label("工具到下方边界")).to_be_visible()
    expect(btn("导出连接包")).to_be_disabled()
    snap("joint-block")
    page.get_by_role("slider").press("End")
    expect(proof).to_contain_text("当前位置净距 12 mm")
    expect(btn("导出连接包")).to_be_disabled()
    btn("修改连接条件").click()
    fill("基座下净深", "36")
    run()
    expect(proof).to_contain_text("连接几何通过", timeout=90000)
    expect(plan).to_contain_text("0.045")
    expect(plan).to_contain_text("1.32825°")
    expect(proof).to_contain_text("当前位置净距 4 mm")
    snap("joint-feed")
    btn("孔组与轴肩").click()
    expect(page.get_by_label("连接孔轴")).to_be_visible()
    expect(proof).to_contain_text("头下贴合 9.04779")
    snap("joint-fastener")
    btn("基座孔位").click()
    expect(page.get_by_label("基座两孔中心距")).to_be_visible()
    expect(proof).to_contain_text("右侧最小净料 1.17")
    snap("joint-bores")
    btn("总装位置").click()
    expect(proof).to_contain_text("85.6 mm²")
    snap("joint-whole")
    with page.expect_download(timeout=90000) as event:
        btn("导出连接包").click()
    archive = shots / "joint-web.zip"
    event.value.save_as(archive)
    btn("修改连接条件").click()
    fill("孔距", "20")
    expect(proof).to_have_count(0)
    expect(btn("导出连接包")).to_be_disabled()
    page.set_viewport_size({"width": 390, "height": 844})
    enter("&cpu")
    btn("查看已有连接包").click()
    expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
    page.locator('.joint input[type="file"]').set_input_files(archive)
    expect(proof).to_contain_text("连接几何通过", timeout=90000)
    expect(page.locator(".ch-intro")).to_contain_text("连接包已按原工位复算")
    expect(page.get_by_label("工具到下方边界")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("joint-cpu")
    btn("核查测量姿态").click()
    btn("载入定位试算").click()
    expect(btn("核查测量姿态")).to_be_disabled()
    fill("附加余量 mm", "0")
    page.locator(".at-agree input").check()
    btn("核查测量姿态").click()
    expect(page.locator(".at-shell h2")).to_have_text("给定条件下几何可测", timeout=110000)
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    check_narrow_projection(page)
    snap("attitude-project")
    btn("按性能选方案").click()
    expect(page.get_by_label("性能委托", exact=True)).to_have_value("量程至少留 0 mm，保持原工艺")
    fill("另留评审量 mm", "0.001")
    btn("分析性能委托").click()
    expect(page.locator(".pf-shell h2")).to_have_text("建议保持现状", timeout=120000)
    expect(page.locator(".pr-detail")).to_contain_text("解析预估")
    check_narrow_projection(page)
    page.locator(".at-agree input").check()
    btn("重建并复验").click()
    expect(page.locator(".pf-shell h2")).to_have_text("给定条件下几何可测", timeout=120000)
    expect(page.locator(".pr-detail")).to_contain_text("实体测距")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("performance-project")
    btn("设计定位块").click()
    btn("载入配作试算").click()
    btn("分析定位方案").click()
    expect(page.locator(".lc-shell h2")).to_have_text("现有保持条件已够用")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    buttons = page.locator(".lc-shell .at-agree input")
    buttons.first.check()
    buttons.last.check()
    btn("重建并核对定位").click()
    expect(page.locator(".lc-shell h2")).to_have_text("定位几何已复验", timeout=145000)
    expect(btn("下载定位试算包")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    snap("locator-project")
    btn("变更当前版").click()
    expect(btn("复验并接手")).to_be_disabled()
    page.locator(".rv-shell .at-agree input").check()
    btn("复验并接手").click()
    command = page.get_by_label("变更要求", exact=True)
    command.wait_for(timeout=160000)
    command.fill("台肩让位至少 2.5 mm")
    page.get_by_label("要求来源", exact=True).fill("装配 T13")
    btn("分析变更影响").click()
    expect(page.locator(".rv-shell h2")).to_have_text("只改下台肩")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator(".rv-shell .at-agree input").check()
    btn("重建变更副本").click()
    expect(btn("下载变更包")).to_be_enabled(timeout=180000)
    snap("change-project")
    btn("返回定位").click()
    expect(btn("下载定位试算包")).to_be_enabled()
    btn("返回性能委托").click()
    expect(btn("下载决策记录")).to_be_enabled()
    btn("返回").click()
    expect(btn("下载核查记录")).to_be_enabled()
    btn("返回改型").click()
    expect(proof).to_contain_text("连接几何通过")
    btn("修改连接条件").click()
    expect(page.get_by_label("孔距", exact=True)).to_have_value("22")
    fill("孔距", "20")
    fill("孔组 X", "33.8")
    expect(btn("导出连接包")).to_be_disabled()
    run()
    expect(proof).to_contain_text("连接几何通过", timeout=90000)
    expect(plan).to_contain_text("1.46108°")
    btn("基座孔位").click()
    expect(proof).to_contain_text("孔组 X 33.8")
    expect(page.locator(".incoming-view")).to_contain_text("基座孔距 20")
    snap("joint-edited")
    expect(btn("导出连接包")).to_be_enabled()
    assert [page.request.get(k).json() for k in keys] == initial


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_practice_journey(workbench, monkeypatch):
    from threading import Event

    from server import practice

    ready, release = Event(), Event()
    check = practice.check

    def hold(req):
        result = check(req)
        if req.pitch == 21:
            assert result["state"] == "pass"
            ready.set()
            assert release.wait(35)
        return result

    monkeypatch.setattr(practice, "check", hold)
    page, base, shots, _, _, _ = workbench
    errors = []

    def projects():
        return [
            page.request.get(base + "/api/projects/" + name).json()
            for name in ("bracket", "support", "support/tasks", "support/incoming/reviews")
        ]

    def click(name):
        child.get_by_role("button", name=name, exact=True).click(timeout=60000)

    def shot(name):
        child.wait_for_timeout(350)
        child.screenshot(path=shots / ("practice-" + name + ".png"), full_page=True)

    def elapsed(ts):
        return round(time.monotonic() - ts, 3)

    start = time.monotonic()
    page.goto(base)
    field = page.get_by_label("设计指令", exact=True)
    field.wait_for()
    metrics = {"dashboard": elapsed(start)}
    before = projects()
    assert before[2]["tasks"] == [] and before[3]["items"] == []
    page.screenshot(path=shots / "practice-home.png")
    field.fill("保留这句尚未提交的指令")
    start = time.monotonic()
    with page.context.expect_page() as popup:
        page.get_by_role("link", name="设计练习").click()
    child = popup.value
    child.set_default_timeout(65000)
    child.on("pageerror", lambda e: errors.append(str(e)))
    child.set_viewport_size({"width": 1440, "height": 900})
    child.locator(".pr-dock canvas").wait_for()
    expect(child.locator(".pr-key")).to_contain_text("WebGL")
    metrics["open"] = elapsed(start)
    shot("start")
    start = time.monotonic()
    click("分析委托")
    expect(child.locator(".pr-cause")).to_contain_text("差 2 mm")
    child.get_by_label("当前位置侵入 2 mm", exact=True).wait_for()
    metrics["analysis"] = elapsed(start)
    child.get_by_label("基座透视轮廓").wait_for()
    shot("conflict")
    click("到位")
    expect(child.locator(".pr-feed")).to_contain_text("净距 12 mm")
    expect(child.locator(".pr-limit")).to_contain_text("不能放行")
    click("起点")
    click("改型预览")
    expect(child.locator(".pr-feed")).to_contain_text("净距 1 mm")
    shot("preview")
    click("孔组")
    shot("pitch")
    click("P02")
    shot("ray")
    click("装入过程")
    click("孔距 20 mm")
    start = time.monotonic()
    click("确认重建并核查 · 孔距 20，工具 13 mm")
    btn = child.get_by_role("button", name="下载原生件和 STEP")
    btn.wait_for()
    metrics["rebuild"] = elapsed(start)
    click("原案")
    expect(btn).to_have_count(0)
    click("实算模型")
    child.get_by_text("查看实体与测量证据").click()
    shot("result")
    start = time.monotonic()
    pack = shots / "practice-web.zip"
    with child.expect_download() as download:
        btn.click()
    download.value.save_as(pack)
    metrics["download"] = elapsed(start)
    click("孔距 19 mm")
    expect(btn).to_have_count(0)
    expect(child.get_by_text("上界超过", exact=False)).to_be_visible()
    click("恢复建议")
    click("确认重建并核查 · 孔距 21，工具 13 mm")
    assert ready.wait(80)
    try:
        click("停止等待")
    finally:
        release.set()
    expect(child.get_by_role("status")).to_contain_text("停止等待")
    expect(btn).to_have_count(0)
    click("改委托")
    child.get_by_label("设计委托", exact=True).fill("只换短工具，净深改为36")
    click("分析委托")
    expect(child.get_by_role("alert")).to_contain_text("无法确认授权")
    click("只检查")
    click("分析委托")
    expect(child.get_by_text("本次只查原案", exact=False)).to_be_visible()
    expect(child.locator(".pr-panel .primary")).to_have_count(0)
    expect(btn).to_have_count(0)
    child.evaluate("history.replaceState(null,'','/?practice=1&cpu&entry=1')")
    child.reload()
    child.set_viewport_size({"width": 1280, "height": 768})
    expect(child.locator(".pr-key")).to_contain_text("CPU")
    sent = []
    child.on(
        "request",
        lambda r: sent.append((r.url, r.post_data_buffer or b"")) if r.method == "POST" else None,
    )
    form = child.get_by_label("选择原练习包")
    form.set_input_files(
        {"name": "bad.zip", "mimeType": "application/zip", "buffer": pack.read_bytes() + b"!"}
    )
    expect(child.get_by_role("alert")).to_contain_text("找不到这份原包")
    assert not sent
    start = time.monotonic()
    form.set_input_files(pack)
    confirm = "确认复算原包 · 孔距 20，工具 13 mm"
    child.get_by_role("button", name=confirm).wait_for()
    metrics["match"] = elapsed(start)
    expect(btn).to_have_count(0)
    start = time.monotonic()
    click(confirm)
    btn.wait_for()
    metrics["replay"] = elapsed(start)
    expect(child.locator(".pr-proof")).to_contain_text("原包复算一致")
    assert [a.removeprefix(base) for a, b in sent] == ["/api/practice/plan", "/api/practice/check"]
    assert all(len(b) < 1024 for a, b in sent)
    shot("reopen")
    click("总装")
    shot("whole")
    child.set_viewport_size({"width": 390, "height": 844})
    assert child.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot("narrow")
    with child.expect_event("close"):
        click("返回工程")
    expect(field).to_have_value("保留这句尚未提交的指令")
    assert projects() == before
    assert not errors
    (shots / "practice-times.json").write_text(
        json.dumps(metrics, indent=2) + "\n", encoding="utf-8"
    )


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_attitude_journey(workbench, monkeypatch):
    from threading import Event

    from server import attitude

    page, base, shots, btn, snap, _ = workbench
    timings = {}
    ready, release = Event(), Event()
    study = attitude.study

    def hold(req):
        result = study(req)
        if req.control.source == "中断试验":
            ready.set()
            assert release.wait(45)
        return result

    monkeypatch.setattr(attitude, "study", hold)

    def state():
        return [
            page.request.get(base + "/api/projects/" + k).json()
            for k in ("bracket", "support", "support/incoming/reviews", "support/tasks")
        ]

    before = state()
    page.goto(base + "/?practice=1")
    btn("分析委托").click()
    btn("确认重建并核查 · 孔距 21，工具 13 mm").click()
    run = btn("核查测量姿态")
    run.click(timeout=90000)
    expect(run).to_be_disabled()
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(page.locator(".pr-detail")).to_contain_text("定位保持条件未知")
    btn("载入定位试算").click()
    expect(run).to_be_disabled()
    snap("attitude-form")

    def check(label, status):
        page.locator(".at-agree input").check()
        start = time.monotonic()
        run.click()
        expect(page.locator(".at-shell h2")).to_have_text(status, timeout=115000)
        timings[label] = round(time.monotonic() - start, 3)
        snap("attitude-" + label)

    check("budget", "附加余量不足")
    expect(page.locator(".pr-probe")).to_have_attribute("aria-label", "P02 测距 6.235092 mm")
    expect(page.locator(".pr-detail")).to_contain_text("原量程余量 0.235092")
    btn("公称").click()
    expect(page.locator(".pr-detail")).to_contain_text("公称")
    btn("P02 最小余量").click()
    page.get_by_label("同一姿态").select_option("3")
    btn("P01").click()
    expect(page.locator(".pr-detail")).to_contain_text("P01")
    btn("总装").click()
    snap("attitude-station")
    btn("P02").click()
    with page.expect_download() as event:
        btn("下载核查记录").click()
    out = shots / "held-sight.json"
    event.value.save_as(out)
    record = json.loads(out.read_bytes())
    assert record["state"] == "fail" and "meshes" not in record
    reference = Path("docs/evidence/data/v024/attitude-cases.json")
    from server.engine import encoded

    assert out.read_bytes() == encoded(json.loads(reference.read_bytes())["reserve"])
    btn("试用 ±0.095°").click()
    expect(run).to_be_disabled()
    expect(page.get_by_label("绕 Z ± °", exact=True)).to_have_value("0.095")
    expect(btn("下载核查记录")).to_have_count(0)
    check("held", "给定条件下几何可测")
    btn("修改定位条件").click()
    page.get_by_label("绕 Z ± °", exact=True).fill("1.39")
    check("review", "证据不足，需复核")
    btn("修改定位条件").click()
    page.get_by_label("定位依据", exact=True).fill("中断试验")
    page.locator(".at-agree input").check()
    run.click()
    assert ready.wait(100)
    try:
        btn("停止等待").click()
    finally:
        release.set()
    expect(page.get_by_role("alert")).to_contain_text("忽略旧结果")
    expect(btn("下载核查记录")).to_have_count(0)
    btn("返回改型").click()
    expect(btn("下载原生件和 STEP")).to_be_enabled()
    btn("孔距 20 mm").click()
    expect(run).to_have_count(0)
    page.goto(base + "/?practice=1&cpu")
    page.set_viewport_size({"width": 390, "height": 844})
    btn("只换工具").click()
    btn("分析委托").click()
    btn("确认重建并核查 · 孔距 22，工具 13 mm").click()
    run.click(timeout=90000)
    btn("载入定位试算").click()
    check("cpu", "附加余量不足")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    expect(page.locator(".at-shell tbody tr")).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    check_narrow_projection(page)
    page.set_viewport_size({"width": 1024, "height": 768})
    expect(page.locator(".pr-dock .model-view canvas")).to_have_attribute("width", "650")
    page.set_viewport_size({"width": 390, "height": 844})
    check_narrow_projection(page)
    assert state() == before
    (shots / "attitude-times.json").write_text(json.dumps(timings), encoding="utf-8")


def check_narrow_projection(page):
    # The end of the ray must remain on the projecting tip, also after
    # reflow from the two-column joint layout to the narrow attitude layout.
    page.wait_for_function(
        """() => {
        const svg=document.querySelector('.at-shell .pr-probe')
        const canvas=document.querySelector('.at-shell canvas')
        if(!svg || !canvas || !svg.viewBox.baseVal.width) return false
        const v=svg.viewBox.baseVal, c=canvas.getBoundingClientRect()
        const pt=svg.querySelector('circle').getBoundingClientRect()
        const x=(pt.left+pt.width/2-c.left)/c.width
        const y=(pt.top+pt.height/2-c.top)/c.height
        return c.width===390 && v.width===canvas.width && v.height===canvas.height &&
            x>0.47 && x<0.50 && y>0.44 && y<0.48
    }""",
        timeout=10000,
    )


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_performance_journey(workbench, monkeypatch):
    from threading import Event

    from server import performance
    from server.engine import digest, encoded

    page, base, shots, btn, snap, _ = workbench
    start = base + "/?practice=1"
    timings = {}
    ready, release = Event(), Event()
    study = performance.study

    def wait(req):
        answer = study(req)
        if req.brief.process == "中断试验":
            ready.set()
            assert release.wait(45)
        return answer

    monkeypatch.setattr(performance, "study", wait)

    def state():
        return [
            page.request.get(base + "/api/projects/" + k).json()
            for k in ("bracket", "support", "support/incoming/reviews", "support/tasks")
        ]

    before = state()
    page.goto(start)
    btn("P02").click()
    page.get_by_label("设计委托", exact=True).fill("量程至少留 0.24 mm，保持转角")
    btn("分析委托").click()
    expect(btn("P02")).to_have_attribute("aria-pressed", "true")
    ask = btn("分析性能委托")
    run = btn("重建并复验")
    title = page.locator(".pf-shell h2")
    brief = page.get_by_label("性能委托", exact=True)
    ask.click()
    expect(page.get_by_role("alert")).to_contain_text("目标来源")
    expect(run).to_have_count(0)
    btn("载入试算依据").click()
    expect(brief).to_have_value("量程至少留 0.24 mm，保持转角")
    snap("performance-form")
    ask.click()
    expect(title).to_have_text("建议只收紧 X")
    expect(btn("查看只收紧转角")).to_have_count(0)
    expect(page.locator(".pr-detail")).to_contain_text("解析预估")
    expect(page.locator(".pr-detail")).to_contain_text("遮挡待核")
    expect(page.locator(".pf-list")).to_contain_text("0.0340")
    expect(run).to_be_disabled()
    btn("查看保持现状").click()
    expect(page.locator(".pr-detail")).to_contain_text("0.235092")
    btn("公称").click()
    expect(page.locator(".pr-detail")).to_contain_text("公称")
    btn("P02 最小余量").click()
    expect(page.locator(".pr-probe")).to_have_attribute("aria-label", "P02 测距 6.235092 mm")
    btn("修改委托").click()
    btn("只问原因").click()
    ask.click()
    expect(title).to_have_text("现状分析")
    expect(run).to_have_count(0)
    btn("修改委托").click()
    brief.fill("保持 X，转角不动，量程0.24mm")
    ask.click()
    expect(page.get_by_role("alert")).to_contain_text("冲突")
    btn("比较两项").click()
    start_at = time.monotonic()
    ask.click()
    expect(title).to_have_text("建议只收紧 X")
    timings["plan"] = round(time.monotonic() - start_at, 3)
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    expect(page.locator(".pf-list button")).to_have_count(4)
    expect(page.locator(".pf-delta")).to_contain_text("转角及耦合 -0.008218")
    expect(page.locator(".pf-shell")).to_contain_text("X 60.0%、转角 91.4%")
    snap("performance-compare")
    page.get_by_label("否决原因").select_option("capability")
    btn("否决此案").click()
    expect(title).to_have_text("建议只收紧转角")
    expect(page.locator(".pf-vote").last).to_contain_text("工艺做不到")
    btn("撤销否决").click()
    expect(title).to_have_text("建议只收紧 X")
    btn("查看共同调整").click()
    expect(page.locator(".pf-result")).to_contain_text("共同调整")
    btn("P01").click()
    expect(page.locator(".pf-delta")).to_contain_text("P01 现状")
    expect(page.locator(".pr-detail")).to_contain_text("P01")
    btn("P02").click()

    def rebuild(label):
        expect(run).to_be_disabled()
        page.locator(".at-agree input").check()
        now = time.monotonic()
        run.click()
        expect(title).to_have_text("给定条件下几何可测", timeout=125000)
        timings[label] = round(time.monotonic() - now, 3)
        expect(page.locator(".pr-detail")).to_contain_text("实体测距")

    rebuild("rebuild")
    snap("performance-verified")
    with page.expect_download() as event:
        btn("下载决策记录").click()
    out = shots / "decision.json"
    event.value.save_as(out)
    doc = json.loads(out.read_bytes())
    assert doc["choice"] == "pair" and doc["suggested"] == "x" and doc["brief"]["point"] == "P02"
    assert doc["held"]["control"]["kind"] == "trial" and out.read_bytes() == encoded(doc)
    assert event.value.suggested_filename == "decision-" + digest(out.read_bytes())[:12] + ".json"
    btn("查看只收紧 X").click()
    expect(btn("下载决策记录")).to_have_count(0)
    expect(run).to_be_disabled()
    btn("修改委托").click()
    page.get_by_label("工艺依据", exact=True).fill("中断试验")
    ask.click()
    assert ready.wait(30)
    try:
        btn("停止等待").click()
    finally:
        release.set()
    expect(page.get_by_role("alert")).to_contain_text("已停止等待")
    expect(run).to_have_count(0)
    btn("返回").click()
    expect(page.get_by_label("设计委托", exact=True)).to_have_value("量程至少留 0.24 mm，保持转角")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(start + "&cpu")
    btn("按性能选方案").click()
    open_file = page.get_by_label("选择决策记录", exact=True)
    open_file.set_input_files(out)
    expect(page.locator(".pr-foot")).to_contain_text("须复验")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    expect(btn("查看共同调整")).to_have_attribute("aria-pressed", "true")
    check_narrow_projection(page)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    rebuild("cpu")
    expect(page.locator(".pr-foot")).to_contain_text("逐字节复验一致")
    check_narrow_projection(page)
    snap("performance-cpu")
    changed = shots / "edited.json"
    changed.write_bytes(out.read_bytes() + b" ")
    open_file.set_input_files(changed)
    expect(page.locator(".pr-foot")).to_contain_text("须复验")
    page.locator(".at-agree input").check()
    run.click()
    expect(page.get_by_role("alert")).to_contain_text("不一致", timeout=125000)
    expect(btn("下载决策记录")).to_have_count(0)
    assert state() == before
    (shots / "performance-times.json").write_bytes(encoded(timings))


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_locator_journey(workbench, monkeypatch):
    from threading import Event
    from zipfile import ZipFile

    from server import locator
    from server.engine import digest, encoded

    page, base, shots, btn, snap, _ = workbench
    times = {}
    ready, release = Event(), Event()
    service = locator.study

    def held(req):
        result = service(req)
        if req.setup.source == "中断试验":
            ready.set()
            assert release.wait(35)
        return result

    monkeypatch.setattr(locator, "study", held)

    def state():
        return [
            page.request.get(base + "/api/projects/" + k).json()
            for k in ("bracket", "support", "support/incoming/reviews", "support/tasks")
        ]

    before = state()

    def enter():
        btn("按性能选方案").click()
        btn("载入试算依据").click()
        btn("分析性能委托").click()
        run = btn("重建并复验")
        expect(run).to_be_disabled()
        page.locator(".at-agree input").check()
        run.click()
        btn("设计定位块").click(timeout=150000)

    title = page.locator(".lc-shell h2")
    ask = btn("分析定位方案")
    run = btn("重建并核对定位")
    export = btn("下载定位试算包")

    def fill(k, v):
        page.get_by_label(k, exact=True).fill(v)

    def verify(label, want):
        expect(run).to_be_disabled()
        choices = page.locator(".lc-shell .at-agree input")
        choices.first.check()
        expect(run).to_be_disabled()
        choices.last.check()
        start = time.monotonic()
        run.click()
        expect(title).to_have_text(want, timeout=150000)
        times[label] = round(time.monotonic() - start, 4)

    page.goto(base + "/?practice=1")
    enter()
    expect(page.locator(".pr-key")).to_contain_text("WebGL")
    ask.click()
    expect(page.locator(".lc-warnings")).to_contain_text("尚未授权")
    expect(run).to_have_count(0)
    btn("修改条件").click()
    btn("载入配作试算").click()
    snap("locator-input")
    btn("原公差").click()
    ask.click()
    expect(title).to_have_text("暂不建议采用")
    expect(page.locator(".lc-warnings")).to_contain_text("误差超过")
    snap("locator-stock")
    btn("改尺寸").click()
    btn("配作").click()
    start = time.monotonic()
    ask.click()
    expect(title).to_have_text("建议双点配作找正")
    expect(page.get_by_label("间距 20 mm", exact=True)).to_be_visible()
    times["preview"] = round(time.monotonic() - start, 4)
    expect(page.get_by_label("保持误差对照")).to_contain_text("0.130548")
    btn("原装配").click()
    expect(page.locator(".pr-probe")).to_have_count(0)
    btn("贴合").click()
    btn("总装").click()
    snap("locator-whole")
    btn("定位局部").click()
    snap("locator-plan")
    verify("valid", "定位几何已复验")
    expect(page.locator(".lc-measured")).to_contain_text("506.4")
    snap("locator-seated")
    with page.expect_download() as event:
        export.click()
    dest = shots / "setting-web.zip"
    event.value.save_as(dest)
    assert event.value.suggested_filename == "setting-" + digest(dest.read_bytes())[:12] + ".zip"
    with ZipFile(dest) as z:
        doc = json.loads(z.read("setting.json"))
        assert z.read("setting.json") == encoded(doc)
        assert doc["state"] == "conditional" and doc["plan"]["spacing"] == 20
    btn("抽出").click()
    expect(page.locator(".lc-slide")).to_contain_text("8.0 mm")
    snap("locator-released")
    page.get_by_label("向外抽出距离").fill("42")
    expect(page.locator(".lc-slide")).to_contain_text("4.2 mm")
    btn("改尺寸").click()
    expect(export).to_have_count(0)
    fill("下台肩高度 mm", "9")
    ask.click()
    expect(page.locator(".lc-warnings")).to_contain_text("避让区")
    verify("clash", "定位块发生干涉")
    expect(page.locator(".lc-measured")).to_contain_text("24.80")
    expect(export).to_have_count(0)
    btn("透视干涉").click()
    expect(page.get_by_label("单处交叠 12.40 mm³", exact=True)).to_be_visible()
    snap("locator-clash")
    btn("抽出").click()
    expect(page.locator(".pr-detail")).to_contain_text("不能采用")
    btn("调整后再核查").click()
    fill("能力依据", "中断试验")
    ask.click()
    assert ready.wait(30)
    try:
        btn("停止等待").click()
    finally:
        release.set()
    expect(page.get_by_role("alert")).to_contain_text("已停止等待")
    expect(export).to_have_count(0)
    btn("返回性能委托").click()
    expect(btn("下载决策记录")).to_be_enabled()

    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base + "/?practice=1&cpu")
    enter()
    btn("载入配作试算").click()
    fill("两处间距 mm", "18")
    fill("下台肩高度 mm", "5")
    ask.click()
    verify("cpu", "定位几何已复验")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    expect(page.locator(".lc-measured")).to_contain_text("486.0")
    expect(page.get_by_label("间距 18 mm", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    for size in (390, 1024, 390):
        page.set_viewport_size({"width": size, "height": 844})
        page.wait_for_function("""() => {
        const c=document.querySelector('.lc-shell canvas')
        const s=document.querySelector('.lc-shell .pr-probe')
        if(!s||!c||s.viewBox.baseVal.width!==c.width||s.viewBox.baseVal.height!==c.height)return false
        return [...s.querySelectorAll('circle')].every(el=>{
            const p=el.getBoundingClientRect(),r=c.getBoundingClientRect()
            return p.left>r.left&&p.right<r.right&&p.top>r.top&&p.bottom<r.bottom
        })}""")
    snap("locator-cpu")
    with page.expect_download() as event:
        export.click()
    event.value.save_as(shots / "setting-cpu.zip")
    assert state() == before
    (shots / "locator-web-times.json").write_bytes(encoded(times))


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_change_journey(workbench, monkeypatch):
    from threading import Event
    from zipfile import ZipFile

    from server import changes
    from server.engine import digest, encoded

    page, base, shots, btn, snap, _ = workbench
    source = Path(__file__).resolve().parents[1] / "docs/evidence/data/v026"
    with ZipFile(source / "setting-web.zip") as z:
        pair = [
            {"name": n, "mimeType": "application/json", "buffer": z.read(n)}
            for n in ("setting.json", "decision.json")
        ]
    durations = {}
    hold, complete = Event(), Event()
    original = changes.change

    def pause(form):
        result = original(form)
        if form.action.owner == "暂停 T14":
            hold.set()
            assert complete.wait(35)
        return result

    monkeypatch.setattr(changes, "change", pause)

    def status():
        return [
            page.request.get(base + "/api/projects/" + q).json()
            for q in ("support", "support/tasks", "support/incoming/reviews", "bracket", "pair")
        ]

    def enter(cpu=False):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()

    choose = page.get_by_label("选择定位交接记录", exact=True)
    submit = btn("复验并接手")
    agree = page.locator(".rv-shell .at-agree input")
    analyze = btn("分析变更影响")
    title = page.locator(".rv-shell h2")
    owner = page.get_by_label("要求来源", exact=True)
    command = page.get_by_label("变更要求", exact=True)
    apply = btn("重建变更副本")
    download = btn("下载变更包")

    def restore(source, label):
        begin = time.monotonic()
        choose.set_input_files(source)
        expect(agree).to_be_enabled(timeout=10000)
        expect(submit).to_be_disabled()
        if label == "open":
            snap("change-import")
        agree.check()
        submit.click()
        command.wait_for(timeout=160000)
        durations[label] = round(time.monotonic() - begin, 4)

    def commit(label):
        expect(apply).to_be_disabled()
        agree.check()
        begin = time.monotonic()
        apply.click()
        expect(download).to_be_enabled(timeout=160000)
        durations[label] = round(time.monotonic() - begin, 4)

    def save(button, name):
        with page.expect_download() as event:
            button.click()
        dest = shots / name
        event.value.save_as(dest)
        assert digest(dest.read_bytes())[:12] in event.value.suggested_filename
        return dest

    enter()
    before = status()
    choose.set_input_files([pair[0]])
    expect(page.get_by_role("alert")).to_contain_text("记录")
    expect(submit).to_be_disabled()
    restore(pair, "open")
    snap("change-baseline")
    btn("净距 2.0 mm").click()
    expect(command).to_have_value("台肩让位至少 2.5 mm")
    owner.fill("装配 T13")
    page.get_by_label("锁定台肩", exact=True).check()
    analyze.click()
    expect(title).to_have_text("保留原版，暂不更改")
    expect(page.locator(".rv-shell .lc-warnings")).to_contain_text("锁定")
    expect(apply).to_have_count(0)
    snap("change-lock")
    btn("返回修改").click()
    page.get_by_label("锁定台肩", exact=True).uncheck()
    begin = time.monotonic()
    analyze.click()
    expect(title).to_have_text("只改下台肩")
    expect(btn("净距 2.6 mm")).to_be_visible()
    durations["preview"] = round(time.monotonic() - begin, 4)
    expect(page.get_by_label("变更前后")).to_contain_text("5.4")
    snap("change-plan")
    btn("原版").click()
    expect(btn("净距 2.0 mm")).to_be_visible()
    btn("建议版").click()
    expect(btn("净距 2.6 mm")).to_be_visible()
    btn("否决建议").click()
    expect(page.locator(".rv-shell .lc-warnings")).to_contain_text("已否决")
    expect(apply).to_have_count(0)
    btn("返回修改").click()
    analyze.click()
    commit("change")
    snap("change-result")
    package = save(download, "web-reshape.zip")
    ticket = save(btn("接手记录"), "web-change.json")
    with ZipFile(package) as z:
        assert z.read("change.json") == ticket.read_bytes()
        assert json.loads(z.read("setting.json"))["revision"]["room"] == 2.5
    btn("继续变更").click()
    btn("空间收窄").click()
    owner.fill("装配 T14")
    analyze.click()
    expect(page.locator(".rv-shell .lc-warnings")).to_contain_text("54.05")
    expect(download).to_have_count(0)
    btn("返回修改").click()
    btn("配作能力").click()
    owner.fill("暂停 T14")
    analyze.click()
    assert hold.wait(15)
    try:
        btn("停止等待").click()
    finally:
        complete.set()
    expect(page.get_by_role("alert")).to_contain_text("已停止等待")
    expect(apply).to_have_count(0)

    page.set_viewport_size({"width": 390, "height": 844})
    enter(True)
    restore(ticket, "restore")
    expect(page.locator(".pr-key")).to_contain_text("CPU")
    expect(page.locator(".rv-shell .pr-scroll")).to_contain_text("已要求让位至少 2.5 mm")
    btn("配作能力").click()
    owner.fill("配作 Q19")
    analyze.click()
    expect(title).to_have_text("只移两个实例")
    expect(page.get_by_label("间距 20.2 mm", exact=True)).to_be_visible()
    page.get_by_label("手调间距 mm", exact=True).fill("21")
    expect(apply).to_have_count(0)
    btn("重新分析").click()
    expect(page.get_by_label("间距 21 mm", exact=True)).to_be_visible()
    for w in (390, 1024, 390):
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""() => {const c=document.querySelector('.rv-shell canvas')
        const p=document.querySelector('.rv-shell .pr-probe')
        return c&&p&&document.documentElement.scrollWidth<=innerWidth&&p.viewBox.baseVal.width===c.width&&p.viewBox.baseVal.height===c.height}""")
    commit("next")
    snap("change-cpu")
    second = save(download, "web-next.zip")
    with ZipFile(second) as z:
        result = json.loads(z.read("setting.json"))
        assert result["revision"]["index"] == 2
        assert result["revision"]["control"] == {"gap": 2.5, "lockLand": False, "lockSpacing": True}
    assert status() == before
    (shots / "change-web-times.json").write_bytes(encoded(durations))


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_saddle_journey(workbench, monkeypatch):
    from threading import Event
    from zipfile import ZipFile

    from test_saddle import readback, revised

    from server import saddle
    from server.engine import encoded

    page, base, shots, btn, snap, _ = workbench
    before = page.request.get(base + "/api/projects/support").json()
    stats = {}
    form = page.locator(".sd-shell")
    check = form.locator(".at-agree input")
    owner = page.get_by_label("空间与工艺依据", exact=True)
    confirm = btn("复验托架与动作")
    download = btn("下载托架包")
    hold, done = Event(), Event()
    service = saddle.study

    def delay(req):
        if req.run and req.design.owner == "延迟 T22":
            hold.set()
            assert done.wait(30)
        return service(req) if not hold.is_set() or req.run is None else {}

    monkeypatch.setattr(saddle, "study", delay)
    requests = []
    page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/saddle") else None)

    def enter(cpu):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        start = time.monotonic()
        page.get_by_label("选择定位交接记录", exact=True).set_input_files(
            {"name": "change.json", "mimeType": "application/json", "buffer": encoded(revised())}
        )
        page.locator(".rv-shell .at-agree input").check()
        btn("复验并接手").click()
        btn("设计可拆托架").wait_for(timeout=210000)
        stats["openCpu" if cpu else "open"] = round(time.monotonic() - start, 4)
        start = time.monotonic()
        btn("设计可拆托架").click()
        btn("托底 27 mm").wait_for(timeout=12000)
        stats["previewCpu" if cpu else "preview"] = round(time.monotonic() - start, 4)
        expect(form).to_contain_text("锁定")
        expect(check).to_be_disabled()

    enter(False)
    snap("saddle-start")
    btn("夹持面").click()
    expect(form.locator(".sd-focus")).to_contain_text("顶面 Z 50")
    btn("托底 27 mm").click()
    page.get_by_label("叠加初版推算轮廓").check()
    start = time.monotonic()
    btn("试用初版宽度").click()
    expect(form).to_contain_text("托翼总宽至少 26.2")
    stats["edge"] = round(time.monotonic() - start, 4)
    expect(check).to_be_disabled()
    snap("saddle-edge")
    btn("用建议尺寸").click()
    btn("托底 27 mm").wait_for()
    btn("试厚 6 mm").click()
    expect(form).to_contain_text("退出超过许可 0.55")
    expect(download).to_have_count(0)
    expect(confirm).to_be_disabled()
    snap("saddle-travel")
    btn("用建议尺寸").click()
    owner.fill("工装 T21")
    expect(check).to_be_enabled()
    runs = len(requests)
    start = time.monotonic()
    for title in ("交入", "夹持", "靠紧", "紧固", "卸载", "退出", "松指"):
        btn(title).click()
        expect(form.locator(".sd-line b")).to_have_text(title)
    stats["steps"] = round(time.monotonic() - start, 4)
    page.get_by_label("托架动作进度").press("ArrowLeft")
    expect(form.locator(".sd-motion strong")).to_contain_text("2.9")
    btn("松指").click()
    btn("总装").click()
    btn("托架局部").click()
    assert runs == len(requests)
    snap("saddle-open")
    btn("靠紧").click()
    check.check()
    start = time.monotonic()
    with page.expect_response("**/api/practice/saddle", timeout=210000) as reply:
        confirm.click()
    result = reply.value.json()
    files = readback(result)
    download.wait_for(timeout=30000)
    stats["commit"] = round(time.monotonic() - start, 4)
    expect(form).to_contain_text("托架几何已复验")
    expect(form).to_contain_text("4.330 mm")
    expect(form).to_contain_text("1.030 mm")
    expect(form).to_contain_text("3.0 mm 后脱离")
    snap("saddle-result")
    with page.expect_download() as receipt:
        download.click()
    dest = shots / "web-saddle.zip"
    receipt.value.save_as(dest)
    with ZipFile(dest) as z:
        assert all(z.read(k) == v for k, v in files.items())
    btn("改尺寸").click()
    expect(download).to_have_count(0)
    owner.fill("延迟 T22")
    check.check()
    confirm.click()
    assert hold.wait(20)
    try:
        btn("停止等待").click()
    finally:
        done.set()
    expect(form.get_by_role("alert")).to_contain_text("已停止")
    btn("返回变更").click()
    expect(btn("设计可拆托架")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    enter(True)
    expect(form.locator(".pr-key")).to_contain_text("CPU")
    btn("夹持面").click()
    btn("退出").click()
    for w in [1024, 390]:
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""()=>{const c=document.querySelector('.sd-shell canvas');
            const p=document.querySelector('.sd-shell .pr-probe');
            return c&&p&&document.documentElement.scrollWidth<=innerWidth&&
            p.viewBox.baseVal.width===c.width&&p.viewBox.baseVal.height===c.height}""")
    snap("saddle-cpu")
    assert page.request.get(base + "/api/projects/support").json() == before
    (shots / "saddle-web-times.json").write_bytes(encoded(stats) + b"\n")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_passage_journey(workbench):
    from zipfile import ZipFile

    from test_passage import DATA
    from test_saddle import revised

    from server.engine import encoded

    page, base, shots, btn, snap, _ = workbench
    before = page.request.get(base + "/api/projects/support").json()
    stats = {}
    form = page.locator(".ps-shell")
    accept = form.locator(".at-agree input")
    results = btn("下载装卸包")
    confirm = btn("复验工位与装卸")
    select = page.get_by_label("选择边界 STEP", exact=True)
    requests = []
    page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/passage") else None)

    def enter(raw, cpu):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        page.get_by_label("选择定位交接记录", exact=True).set_input_files(
            {"name": "record.json", "mimeType": "application/json", "buffer": raw}
        )
        page.locator(".rv-shell .at-agree input").check()
        t = time.monotonic()
        btn("复验并接手").click()
        if cpu:
            form.wait_for(timeout=210000)
            stats["reopenCpu"] = round(time.monotonic() - t, 4)
            return
        btn("设计可拆托架").wait_for(timeout=210000)
        btn("设计可拆托架").click()
        page.get_by_label("空间与工艺依据", exact=True).fill("工装 T21")
        page.locator(".sd-shell .at-agree input").check()
        btn("复验托架与动作").click()
        btn("核对现场边界").wait_for(timeout=210000)
        btn("核对现场边界").click()
        stats["setup"] = round(time.monotonic() - t, 4)

    def check(name, title):
        t = time.monotonic()
        btn("分析装卸路径").click()
        expect(form.locator("h2").first).to_have_text(title, timeout=55000)
        stats[name] = round(time.monotonic() - t, 4)

    enter(encoded(revised()), False)
    btn("定位硬点").click()
    expect(form.locator(".sd-focus")).to_contain_text("两块间距 21")
    btn("夹持许可").click()
    expect(form.locator(".sd-focus")).to_contain_text("工装 T21")
    select.set_input_files(DATA / "ledge.step")
    btn("填直梁位姿").click()
    snap("passage-placement")
    check("early", "建议收窄托翼")
    expect(form).to_contain_text("落座 1.25，退出 1.05")
    expect(confirm).to_be_disabled()
    snap("passage-clash")
    runs = len(requests)
    t = time.monotonic()
    btn("原版冲突").click()
    btn("托翼 27 mm").click()
    for label in ("落座", "拔出", "松指", "交入", "原版首阻"):
        btn(label).click()
    page.get_by_role("button", name="定位原版交入", exact=False).click()
    btn("原版首阻").click()
    btn("试案 26.3").click()
    expect(btn("托翼 26.3 mm")).to_be_visible()
    expect(form.locator(".pr-probe path[stroke-dasharray]")).to_have_count(1)
    stats["compare"] = round(time.monotonic() - t, 4)
    assert len(requests) == runs
    snap("passage-compare")
    btn("否决试案").click()
    expect(confirm).to_be_disabled()
    expect(btn("试案 26.3")).to_be_disabled()
    btn("改条件或手调").click()
    page.get_by_label("手调总宽 mm").fill("26.4")
    check("manual", "当前手调未通过")
    expect(confirm).to_be_disabled()
    expect(results).to_have_count(0)
    btn("改条件或手调").click()
    page.get_by_label("手调总宽 mm").fill("")
    page.get_by_label("X mm", exact=True).fill("50")
    check("handoff", "建议收窄托翼")
    page.get_by_role("button", name="定位原版交入", exact=False).click()
    expect(form.locator(".sd-line b")).to_contain_text("交入")
    expect(form.locator(".sd-motion strong")).to_contain_text("单指 3 mm")
    snap("passage-handoff")
    btn("改条件或手调").click()
    page.get_by_label("X mm", exact=True).fill("47")
    check("repeat", "建议收窄托翼")
    btn("试案 26.3").click()
    accept.check()
    btn("原宽 27").click()
    expect(confirm).to_be_disabled()
    btn("试案 26.3").click()
    expect(accept).not_to_be_checked()
    accept.check()
    t = time.monotonic()
    confirm.click()
    results.wait_for(timeout=210000)
    stats["formal"] = round(time.monotonic() - t, 4)
    snap("passage-result")
    btn("原宽 27").click()
    expect(results).to_be_disabled()
    btn("试案 26.3").click()
    expect(results).to_be_enabled()
    with page.expect_download() as dl:
        results.click()
    dest = shots / "web-passage.zip"
    dl.value.save_as(dest)
    with ZipFile(dest) as z:
        ticket = z.read("reopen.json")
        assert json.loads(ticket)["request"]["design"]["width"] == "26.3"
    with page.expect_download() as dl:
        btn("单独下载接手记录").click()
    assert dl.value.path().read_bytes() == ticket
    btn("改条件或手调").click()
    expect(results).to_have_count(0)
    page.set_viewport_size({"width": 390, "height": 844})
    enter(ticket, True)
    expect(form.locator(".pr-key")).to_contain_text("CPU")
    expect(results).to_have_count(0)
    expect(page.get_by_label("Y mm", exact=True)).to_have_value("13.35")
    select.set_input_files(DATA / "elbow.step")
    btn("分析装卸路径").click()
    expect(form.get_by_role("alert")).to_contain_text("摘要与接手原件不一致")
    select.set_input_files(DATA / "ledge.step")
    check("recheckCpu", "可以保留原宽")
    btn("改条件或手调").click()
    page.get_by_label("按新边界核对").check()
    select.set_input_files(DATA / "elbow.step")
    btn("填缺口梁位姿").click()
    check("notchCpu", "可以保留原宽")
    expect(form).to_contain_text("总外包盒报警")
    btn("边界件").click()
    expect(form.locator(".sd-focus")).to_contain_text("R2")
    snap("passage-cpu")
    btn("改条件或手调").click()
    page.get_by_label("Y mm", exact=True).fill("5")
    check("blockedCpu", "收窄也无法退出")
    expect(form).to_contain_text("+1.2 mm")
    expect(confirm).to_be_disabled()
    snap("passage-blocked")
    for w in [1024, 390]:
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""()=>{const c=document.querySelector('.ps-shell canvas');
            const p=document.querySelector('.ps-shell .pr-probe');
            return c&&p&&document.documentElement.scrollWidth<=innerWidth&&
            p.viewBox.baseVal.width===c.width&&p.viewBox.baseVal.height===c.height}""")
    assert page.request.get(base + "/api/projects/support").json() == before
    (shots / "passage-web-times.json").write_bytes(encoded(stats) + b"\n")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_datum_journey(workbench):
    from zipfile import ZipFile

    from test_datum import DATA, ELBOW, ROOT

    from server.engine import encoded

    page, base, shots, btn, snap, _ = workbench
    before = page.request.get(base + "/api/projects/support").json()
    stats = {}
    form = page.locator(".ps-shell")
    view = page.locator(".dt-shell")
    accept = btn("采用试摆位置")

    def label(t):
        return page.get_by_label(t, exact=True)

    def enter(raw, cpu):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        label("选择定位交接记录").set_input_files(
            {"name": "record.json", "mimeType": "application/json", "buffer": raw}
        )
        page.locator(".rv-shell .at-agree input").check()
        t = time.monotonic()
        btn("复验并接手").click()
        form.wait_for(timeout=210000)
        stats["reopenCpu" if cpu else "oldHandoff"] = round(time.monotonic() - t, 4)

    def attach(path):
        label("选择边界 STEP").set_input_files(path)
        btn("按基准定位").click()
        expect(view).to_contain_text("还剩 6 个自由度", timeout=65000)
        expect(accept).to_be_disabled()

    def add(p, title):
        label("来件基准").select_option(str(p["part"]))
        label("基座基准").select_option(str(p["base"]))
        label("定位要求").fill(p["rule"])
        btn("添加约束").click()
        expect(view.locator("h2").first).to_have_text(title, timeout=10000)
        expect(accept).to_be_disabled()

    def select_faces():
        for name, target in [("part", "来件基准"), ("base", "基座基准")]:
            canvas = page.locator(".dt-" + name + " .dt-canvas")
            rect = canvas.bounding_box()
            canvas.click(position={"x": rect["width"] * 0.50, "y": rect["height"] * 0.5 - 16})
            expect(label(target)).not_to_have_value("")
            stats[target + str(page.viewport_size["width"])] = int(label(target).input_value())

    enter((DATA / "reopen.json").read_bytes(), False)
    for k, v in zip(("X mm", "Y mm", "Z mm", "RZ °"), ("70", "24", "31", "0")):
        label(k).fill(v)
    t = time.monotonic()
    attach(DATA / "elbow.step")
    stats["load"] = round(time.monotonic() - t, 4)
    snap("datum-select")
    select_faces()
    btn("翻转法向要求").click()
    expect(label("定位要求")).to_have_value("同向贴合")
    label("基准偏置 mm").fill("-2")
    expect(label("定位要求")).to_have_value("同向偏置 -2 mm")
    expect(view.locator(".dt-normal")).to_have_count(2)
    snap("datum-selected")
    t = time.monotonic()
    add(ELBOW[0], "还剩 3 个自由度")
    add(ELBOW[1], "还剩 1 个自由度")
    snap("datum-slide")
    add(dict(ELBOW[0], rule="反向偏置 10 mm"), "基准冲突")
    snap("datum-conflict")
    btn("删除第 3 对").click()
    expect(view).to_contain_text("还剩 1 个自由度")
    add(ELBOW[2], "位置已确定")
    stats["solveAndCorrect"] = round(time.monotonic() - t, 4)
    expect(view).to_contain_text("48.2 / 7 / 30")
    btn("否决并返回").click()
    expect(label("X mm")).to_have_value("70")
    expect(btn("分析装卸路径")).to_be_disabled()
    attach(DATA / "elbow.step")
    for p, title in zip(ELBOW, ["还剩 3 个自由度", "还剩 1 个自由度", "位置已确定"]):
        add(p, title)
    agree = view.locator(".at-agree input")
    agree.check()
    btn("原输入").click()
    expect(view).to_contain_text("70 / 24 / 31")
    expect(accept).to_be_disabled()
    btn("试摆").click()
    expect(agree).not_to_be_checked()
    btn("编辑第 1 对").click()
    expect(agree).to_have_count(0)
    btn("应用修改").click()
    agree.check()
    snap("datum-fit")
    accept.click()
    expect(label("X mm")).to_have_value("48.2")
    expect(label("RZ °")).to_be_disabled()
    t = time.monotonic()
    btn("分析装卸路径").click()
    expect(form).to_contain_text("可以保留原宽", timeout=85000)
    form.locator(".at-agree input").check()
    btn("复验工位与装卸").click()
    results = btn("下载装卸包")
    results.wait_for(timeout=240000)
    stats["formal"] = round(time.monotonic() - t, 4)
    with page.expect_download() as dl:
        results.click()
    dest = shots / "web-datum.zip"
    dl.value.save_as(dest)
    with ZipFile(dest) as z:
        ticket = z.read("reopen.json")
        assert json.loads(ticket)["datum"]["binding"]["pairs"] == ELBOW
    page.set_viewport_size({"width": 390, "height": 844})
    enter(ticket, True)
    expect(results).to_have_count(0)
    label("按新边界核对").check()
    label("来件版次").fill("R3")
    attach(ROOT / "frame.step")
    expect(view.locator(".pr-key")).to_contain_text("CPU")
    expect(view).to_contain_text("坐标系改变")
    select_faces()
    btn("载入对应基准").click()
    expect(view).to_contain_text("位置已确定")
    expect(view).to_contain_text("36.2 / 12 / 28")
    expect(view).to_contain_text("与上次确认相比")
    btn("上次确认").click()
    expect(view).to_contain_text("旧局部系")
    expect(view).to_contain_text("48.2 / 7 / 30")
    expect(accept).to_be_disabled()
    btn("试摆").click()
    snap("datum-cpu")
    for w in [390, 1024]:
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""()=>{const c=[...document.querySelectorAll('.dt-shell canvas')];
            return c.length===3 && document.documentElement.scrollWidth<=innerWidth &&
             c.every(x=>x.clientWidth>130&&x.clientHeight>150)}""")
    agree.check()
    accept.click()
    btn("分析装卸路径").click()
    expect(form).to_contain_text("可以保留原宽", timeout=85000)
    btn("改条件或手调").click()
    attach(ROOT / "delta.step")
    expect(view).to_contain_text("未能重合")
    expect(btn("载入对应基准")).to_have_count(0)
    expect(accept).to_be_disabled()
    snap("datum-delta")
    btn("否决并返回").click()
    expect(btn("分析装卸路径")).to_be_disabled()
    btn("放弃基准，手填位姿").click()
    expect(label("RZ °")).to_be_enabled()
    assert page.request.get(base + "/api/projects/support").json() == before
    (shots / "datum-web-times.json").write_bytes(encoded(stats) + b"\n")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_guide_journey(workbench):
    from zipfile import ZipFile

    from test_guide import ROOT, revised

    from server.engine import encoded

    page, base, shots, btn, snap, _ = workbench
    before = page.request.get(base + "/api/projects/support").json()
    stats = {}
    view = page.locator(".gd-shell")
    next_step = btn("采用位置，填写任务")
    final = btn("复验并生成导向包")
    agree = view.locator(".at-agree input")

    def label(t):
        return page.get_by_label(t, exact=True)

    def enter(raw, cpu=False):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        label("选择定位交接记录").set_input_files(
            {"name": "record.json", "mimeType": "application/json", "buffer": raw}
        )
        page.locator(".rv-shell .at-agree input").check()
        t = time.perf_counter()
        btn("复验并接手").click()
        if not cpu:
            btn("试配导向销").wait_for(timeout=220000)
            btn("试配导向销").click()
        view.wait_for(timeout=220000)
        stats["reopen" if cpu else "initial"] = round(time.perf_counter() - t, 4)

    def attach(file):
        t = time.perf_counter()
        label("选择导向销 STEP").set_input_files(ROOT / file)
        expect(view).to_contain_text("还剩 6 个自由度", timeout=60000)
        stats[file] = round(time.perf_counter() - t, 4)

    def evaluate(title):
        t = time.perf_counter()
        btn("核对导向与抽出").click()
        expect(view.locator("h2").first).to_have_text(title, timeout=60000)
        stats[title] = round(time.perf_counter() - t, 4)

    enter(encoded(revised()))
    attach("tab.step")
    snap("guide-setup")
    canvas = view.locator(".dt-part .dt-canvas")
    r = canvas.bounding_box()
    # Orthographic projected middle of this sample's spindle, clear of the handle.
    canvas.click(position={"x": r["width"] * 0.55, "y": r["height"] * 0.46})
    expect(label("选择销上基准")).to_have_value("7")
    label("选择基座基准").select_option("7")
    expect(view).to_contain_text("还剩 2 个自由度")
    expect(next_step).to_be_disabled()
    snap("guide-axial")
    btn("销肩靠紧底面").click()
    expect(view).to_contain_text("还剩 1 个自由度")
    btn("+X").click()
    expect(view).to_contain_text("位姿已确定")
    btn("翻转入口").click()
    expect(view).to_contain_text("方向或范围冲突")
    expect(next_step).to_be_disabled()
    btn("撤回上一步").click()
    expect(next_step).to_be_enabled()
    snap("guide-seated")
    next_step.click()
    btn("填入练习条件").click()
    expect(agree).not_to_be_checked()
    evaluate("尚不能确认")
    expect(view).to_contain_text("借孔阶段未确认")
    expect(final).to_be_disabled()
    btn("改条件或手调").click()
    agree.check()
    evaluate("建议缩短手柄")
    expect(view).to_contain_text("抽出 3 至 6 mm")
    expect(final).to_be_disabled()
    snap("guide-blocked")
    btn("试案 4.8 mm").click()
    expect(view).to_contain_text("全程最小净空 0.2 mm")
    btn("就位").click()
    btn("完全抽出").click()
    btn("原件受阻段").click()
    snap("guide-trim")
    agree.check()
    btn("原件 8 mm").click()
    expect(final).to_be_disabled()
    btn("试案 4.8 mm").click()
    expect(agree).not_to_be_checked()
    btn("否决试案").click()
    expect(btn("试案 4.8 mm")).to_be_disabled()
    btn("改条件或手调").click()
    label("手调端距 · 可空").fill("4.9")
    evaluate("尚不能确认")
    btn("试案 4.9 mm").click()
    expect(view).to_contain_text("净空不足 0.1 mm")
    expect(final).to_be_disabled()
    btn("改条件或手调").click()
    label("手调端距 · 可空").fill("")
    evaluate("建议缩短手柄")
    btn("试案 4.8 mm").click()
    agree.check()
    begin = time.perf_counter()
    final.click()
    btn("下载导向包").wait_for(timeout=210000)
    stats["formal"] = round(time.perf_counter() - begin, 4)
    snap("guide-signed")
    with page.expect_download() as dl:
        btn("下载导向包").click()
    path = shots / "web-guide.zip"
    dl.value.save_as(path)
    with ZipFile(path) as z:
        ticket = z.read("reopen.json")
        assert json.loads(z.read("guide.json"))["review"]["after"]["reach"] == 4.8
    page.set_viewport_size({"width": 390, "height": 844})
    enter(ticket, True)
    expect(btn("下载导向包")).to_have_count(0)
    label("选择导向销 STEP").set_input_files(ROOT / "rotated.step")
    expect(view.get_by_role("alert")).to_contain_text("请选择原销")
    label("按新销核对").check()
    attach("rotated.step")
    expect(view.locator(".pr-key")).to_contain_text("CPU")
    btn("载入上次对应").click()
    expect(view).to_contain_text("位姿已确定")
    snap("guide-cpu")
    for w in (390, 1024):
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""()=>{const c=[...document.querySelectorAll('.gd-shell canvas')];
        return c.length===3 && document.documentElement.scrollWidth<=innerWidth &&
        c.every(x=>x.clientWidth>130&&x.clientHeight>150)}""")
    next_step.click()
    expect(label("销版次")).to_have_value("")
    expect(agree).not_to_be_checked()
    btn("填入练习条件").click()
    label("销版次").fill("T02")
    agree.check()
    evaluate("建议缩短手柄")
    btn("试案 4.8 mm").click()
    expect(view).to_contain_text("27.7425")
    assert page.request.get(base + "/api/projects/support").json() == before
    (shots / "guide-web-times.json").write_bytes(encoded(stats) + b"\n")


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_direction_journey(workbench):
    from zipfile import ZipFile

    from test_guide import ROOT

    from server.engine import encoded

    page, base, shots, btn, snap, _ = workbench
    before = page.request.get(base + "/api/projects/support").json()
    requests = []
    page.on(
        "request", lambda r: requests.append(r.url) if r.url.endswith("/guide/compare") else None
    )
    group = page.locator(".gd-shell")
    agree = group.locator(".at-agree input")
    finish = btn("复验所选方案")
    times = {}

    def label(name):
        return page.get_by_label(name, exact=True)

    def enter(ticket, cpu=False):
        page.goto(base + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        label("选择定位交接记录").set_input_files(
            {"name": "reopen.json", "mimeType": "application/json", "buffer": ticket}
        )
        page.locator(".rv-shell .at-agree input").check()
        t = time.perf_counter()
        btn("复验并接手").click()
        group.wait_for(timeout=210000)
        times["v2" if cpu else "v1"] = round(time.perf_counter() - t, 4)
        label("选择导向销 STEP").set_input_files(ROOT / "tab.step")
        btn("载入上次对应").click()
        btn("采用位置，填写任务").click()
        expect(agree).not_to_be_checked()

    def analyze(key, title):
        t = time.perf_counter()
        btn("比较导向方案").click()
        expect(group.locator("h2").first).to_have_text(title, timeout=80000)
        times[key] = round(time.perf_counter() - t, 4)

    enter((ROOT / "reopen.json").read_bytes())
    btn("让助手比选").click()
    btn("填入比选示例").click()
    btn("换向需协商").click()
    expect(label("比选委托")).to_have_value("沿用原孔，优先不改料，换向需协商，必要时只许缩短手柄")
    agree.check()
    snap("options-input")
    analyze("ask", "建议 +X")
    expect(group).to_contain_text("能否允许转到 -X")
    btn("查看 -X").click()
    expect(finish).to_be_disabled()
    snap("options-ask")
    btn("修改比选条件").click()
    btn("方向可选").click()
    analyze("open", "建议 -X")
    expect(group).to_contain_text("通道余量 1.8 mm")
    expect(btn("查看 -X")).to_have_attribute("aria-pressed", "true")
    snap("options-recommend")
    agree.check()
    t = time.perf_counter()
    btn("查看 +X").click()
    expect(agree).not_to_be_checked()
    expect(group).to_contain_text("若保留到 4.5 mm")
    expect(finish).to_be_disabled()
    times["switch"] = round(time.perf_counter() - t, 4)
    btn("工具最近处").click()
    expect(group).to_contain_text("向下抽出 2.75 mm")
    snap("options-tool")
    btn("查看 -X").click()
    btn("否决 -X").click()
    expect(finish).to_be_disabled()
    expect(group).to_contain_text("建议 +X")
    btn("恢复 -X").click()
    expect(agree).not_to_be_checked()
    btn("完全抽出").click()
    btn("就位").click()
    assert len(requests) == 2
    agree.check()
    t = time.perf_counter()
    finish.click()
    btn("下载导向包").wait_for(timeout=210000)
    times["verify"] = round(time.perf_counter() - t, 4)
    assert len(requests) == 3
    expect(group).to_contain_text("复验通过 · -X")
    snap("options-done")
    with page.expect_download() as bundle:
        btn("下载导向包").click()
    path = shots / "web-options.zip"
    bundle.value.save_as(path)
    with ZipFile(path) as z:
        ticket = z.read("reopen.json")
        report = json.loads(z.read("guide.json"))
        assert report["confirmation"]["pick"] == "-X" and report["review"]["after"]["reach"] == 8
        assert len(report["proof"]["checks"]["grip"]) == 10
    page.set_viewport_size({"width": 390, "height": 844})
    enter(ticket, True)
    expect(btn("下载导向包")).to_have_count(0)
    expect(group).to_contain_text("上次选择 -X")
    expect(group.locator(".pr-key")).to_contain_text("CPU")
    group.get_by_text("轴向极限 · 轴向 T1", exact=True).click()
    label("行程下限").fill("8.29")
    agree.check()
    analyze("stroke", "暂无可采用方案")
    expect(group).to_contain_text("最短行程不能")
    expect(finish).to_be_disabled()
    expect(group).not_to_contain_text("刚好达到要求")
    snap("options-cpu")
    for w in (390, 1024):
        page.set_viewport_size({"width": w, "height": 844})
        page.wait_for_function("""()=>document.documentElement.scrollWidth<=innerWidth&&
        document.querySelector('.gd-shell canvas').clientHeight>140""")
    assert page.request.get(base + "/api/projects/support").json() == before
    (shots / "option-browser.json").write_bytes(encoded(times) + b"\n")
