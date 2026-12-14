"""An engineer can narrow or retire a constraint without losing the old decision."""

import os

import httpx
import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts.reach_cases import URL, declare, first, post, revise, samples


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_release_recheck_and_revisit(workbench):
    page, base, _, button, snap, _ = workbench
    page.set_default_timeout(90000)
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, trust_env=False, timeout=120
    ) as web:
        item = first(web, samples()["C"])
        locked = post(web, declare(item), "/reach")

        def open_version(v):
            page.goto(base + "/?practice=1&records=" + v["ref"]["id"])
            expect(button("评估工件换版")).to_be_enabled(timeout=90000)

        def latest():
            ref = web.get(URL).json()["items"][0]["ref"]
            return web.get(URL + "/" + ref["id"]).raise_for_status().json()

        open_version(locked)
        panel = page.locator(".reach-line")
        button("变更约束").click()
        button("优先保留").click()
        page.get_by_label("解除依据", exact=True).fill("接口调整为长孔，优先保留原值")
        ack = page.get_by_role("checkbox", name="确认解除")
        ack.check()
        expect(button("解除硬点并保存")).to_be_enabled()
        button("本版试值").click()
        expect(ack).not_to_be_checked()
        expect(button("解除硬点并保存")).to_be_disabled()
        button("优先保留").click()
        expect(ack).not_to_be_checked()
        ack.check()
        snap("release")
        button("解除硬点并保存").click()
        expect(panel).to_contain_text("已解除原硬点", timeout=90000)
        softer = latest()
        assert softer["control"]["scope"] == "prefer"
        assert softer["report"] == locked["report"] and softer["base"] == locked["ref"]
        assert softer["control"]["prior"]["rule"] == locked["ref"]["id"]
        button("变更约束").click()
        button("本版试值").click()
        page.get_by_label("约束依据", exact=True).fill("仅对本版试装有效")
        button("保存外伸约束").click()
        expect(panel).to_contain_text("原为优先保留", timeout=90000)
        trial = latest()
        assert trial["control"]["scope"] == "trial"
        assert trial["report"] == softer["report"] and trial["base"] == softer["ref"]
        snap("trial")
        following = revise(web, trial)
        assert "control" not in following and following["revision"] == 5
        open_version(following)
        expect(button("设定外伸约束")).to_be_enabled()
        open_version(locked)
        expect(panel).to_contain_text(locked["control"]["reason"])
        expect(panel).to_contain_text("项目硬点")
        assert latest() == following and web.get(URL + "/" + locked["ref"]["id"]).json() == locked
