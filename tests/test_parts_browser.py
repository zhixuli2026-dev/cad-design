"""Select actual screw instances in the rendered assembly, including the opposite datum."""

import os

import pytest
from httpx import Client
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts import export_cases as jobs
from scripts.workpiece_cases import baseline


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
@pytest.mark.parametrize("cpu,right", [(True, False), (False, True)])
def test_pick_occurrences(workbench, cpu, right):
    page, base, shots, _, _, _ = workbench
    with Client(base_url=base, headers=jobs.HEADERS, timeout=180, trust_env=False) as web:
        item = baseline(web, right=right)
        assert not item["issues"] and item["datum"] == ("F4" if right else "F1")
        page.goto(base + "/?practice=1&records=" + item["ref"]["id"] + ("&cpu" if cpu else ""))
        page.get_by_role("button", name="工装改动清单", exact=True).click()
        view = page.get_by_role("dialog", name="工装改动清单")

        def button(name):
            return view.get_by_role("button", name=name, exact=True)

        expect(view.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=90000)
        expect(view.locator(".pl-panel h2")).to_have_text("设计条件受阻")
        button("仰视").click()
        points = view.locator(".pr-probe g circle:first-of-type")
        expect(points).to_have_count(2)
        for i, name in ((1, "B"), (0, "A")):
            box = points.nth(i).bounding_box()
            assert box
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            expect(view.locator(".pr-legend")).to_contain_text("螺钉 " + name)
            expect(button("螺钉 " + name)).to_have_attribute("aria-pressed", "true")
            expect(view.locator(".pl-table button").nth(1)).to_have_attribute(
                "aria-pressed", "true"
            )
        slider = view.get_by_role("slider")
        assert len(item["report"]["path"]) == 12
        expect(slider).to_have_value("11")
        button("上一步").click()
        expect(slider).to_have_value("10")
        expect(slider).to_have_attribute("aria-valuetext", "工具移开")
        button("核对交付文件").click()
        expect(button("导出待补清单")).to_be_enabled(timeout=60000)
        expect(view.get_by_label("原版交付", exact=True)).to_contain_text("设计受阻")
        assert not web.get(jobs.URL).json()["items"]
        page.screenshot(path=shots / ("pick-" + item["datum"] + ".png"))
        page.keyboard.press("Escape")
        expect(view).not_to_be_visible()
