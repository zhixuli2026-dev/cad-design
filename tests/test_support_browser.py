"""Real user gestures against a private, disposable workspace."""

import os
import time
from pathlib import Path
from threading import Thread

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dev import find_cli, isolated, unused_port
from scripts.verify_support import verify
from server.api import create_app


@pytest.mark.skipif(
    os.environ.get("CAD_BROWSER_TEST") != "1", reason="Enable the isolated browser run"
)
def test_support_journey(tmp_path, monkeypatch):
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
                expect(page.locator(".seat-conclusion")).to_contain_text(
                    "均不能同时满足", timeout=20000
                )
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
                btn("撤销上次采用").click()
                btn("确认恢复").click()
                checkrev(4)
                expect(page.locator(".head-warning")).to_have_count(0)
                expect(page.locator(".seat-tree")).to_contain_text("41.53 mm")
                expect(page.locator(".seat-tree")).to_contain_text("检测头 A")
                page.goto(base + "/?support=1&cpu")
                checkrev(4)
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
                assert not errors
                browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=20)
