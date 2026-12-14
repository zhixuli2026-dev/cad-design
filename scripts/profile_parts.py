"""Use the real workbench for model selection, backfilling old jobs, and offline handover."""

import json
from io import BytesIO
from time import perf_counter
from zipfile import ZipFile

from httpx import Client
from playwright.sync_api import expect

from . import parts_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(90000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    dialog = page.get_by_role("dialog", name="工装改动清单")

    def b(name):
        return dialog.get_by_role("button", name=name, exact=True)

    def station(n):
        return dialog.locator(".pl-tabs button").nth(n)

    def shot(name):
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name
        assert dialog.evaluate(
            "(d)=>d.scrollWidth<=d.clientWidth+1 && [...d.querySelectorAll('.pl-scroll,.pl-panel')].every(x=>x.scrollWidth<=x.clientWidth+1)"
        ), name
        page.screenshot(full_page=False, path=out / (name + ".png"))

    def mark(key):
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)

    def save(name, button):
        with page.expect_download(timeout=200000) as item:
            b(button).click()
        item.value.save_as(out / (name + ".zip"))
        with ZipFile(BytesIO((out / (name + ".zip")).read_bytes())) as z:
            proof = json.loads(z.read("parts.json"))
        assert proof["fingerprint"] == c.signed(proof["report"])
        assert proof["report"]["query"] == c.query(board)
        return proof

    def open_list():
        page.get_by_role("button", name="工装改动清单", exact=True).click()
        expect(b("核对交付文件")).to_be_enabled(timeout=90000)
        expect(dialog.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=120000)

    with Client(base_url=base, timeout=180, headers=c.jobs.HEADERS, trust_env=False) as web:
        old, board = c.install(web, "E" if cpu else "D")
        page.goto(
            base + "/?practice=1&records=&duties=" + board["ref"]["id"] + ("&cpu" if cpu else "")
        )
        expect(page.get_by_role("button", name="工装改动清单", exact=True)).to_be_visible(
            timeout=60000
        )
        times = {}
        start = perf_counter()
        open_list()
        mark("model")
        shot("preview")
        b("原版 · L2").click()
        expect(b("原版 · L2")).to_have_attribute("aria-pressed", "true")
        expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
        dialog.locator(".pl-table button").nth(1).click()
        b("下方接口").click()
        b("螺钉 B").click()
        expect(dialog.locator(".pr-legend")).to_contain_text("螺钉 B")
        shot("prior")
        b("核对交付文件").click()
        expect(b("导出待补清单")).to_be_enabled(timeout=120000)
        missing = save("missing", "导出待补清单")
        assert not missing["report"]["complete"] and not web.get(c.jobs.URL).json()["items"]
        mark("pending")
        for i in range(2):
            station(i).click()
            for kind in ("原版", "本版"):
                block = dialog.get_by_label(kind + "交付", exact=True)
                block.get_by_role("button", name="后台出件", exact=True).click()
                expect(block.get_by_role("button", name="取消出件")).to_be_visible(timeout=30000)
        mark("submitted")
        b("关闭清单").click()
        page.reload()
        pairs = c.tasks(old, board)
        c.pickup(web, out, pairs)
        mark("ready")
        open_list()
        b("核对交付文件").click()
        expect(b("导出清单")).to_be_enabled(timeout=200000)
        mark("checked")
        shot("checked")
        dialog.locator(".pl-table button").nth(2).click()
        expect(dialog.locator(".pl-facts")).to_contain_text("加工状态")
        station(1).click()
        expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
        expect(dialog.locator(".pl-panel h2")).to_contain_text("模型与位置相同")
        shot("same")
        for width in (320, 390, 820):
            page.set_viewport_size({"width": width, "height": 844})
            page.wait_for_timeout(300)
            dialog.evaluate("el=>el.scrollTo(0,0)")
            shot(f"width-{width}")
            dialog.locator(".pl-table").evaluate("el=>el.scrollIntoView({block:'center'})")
            page.wait_for_timeout(200)
            shot(f"details-{width}")
        page.set_viewport_size({"width": 1440, "height": 900})
        delivered = save("handover", "导出清单")
        c.check_lines(
            delivered, [["changed", "same", "changed"] if cpu else ["same"] * 3, ["same"] * 3]
        )
        mark("saved")
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()
        page.goto(
            base + "/?practice=1&records=" + board["links"][0]["id"] + ("&cpu" if cpu else "")
        )
        open_list()
        expect(dialog.locator(".pl-tabs")).to_have_count(0)
        b("核对交付文件").click()
        expect(b("导出清单")).to_be_enabled(timeout=190000)
        shot("one")
        mark("single")
        assert len(web.get(c.jobs.URL).json()["items"]) == 4
        assert not errors, errors
        page.close()
    return {
        "cpu": cpu,
        "browser": browser.version,
        "seconds": times,
        "missing": missing,
        "checked": delivered,
    }


if __name__ == "__main__":
    main(run)
