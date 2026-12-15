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
        progress = dialog.get_by_label("核对进度", exact=True)
        cells = progress.locator(".pl-track > div")

        def running():
            expect(cells).to_have_count(4, timeout=60000)
            expect(b("导出清单")).to_have_count(0)

        def check(name, button):
            with page.expect_response(lambda r: r.url.endswith("/parts/progress")) as event:
                b(button).click()
            if name == "cold":
                running()
                expect(cells.first).to_contain_text("已核对", timeout=90000)
                assert b("导出清单").count() == 0
                shot("reading")
                station(1).click()
                expect(station(1)).to_have_attribute("aria-pressed", "true")
                dialog.locator(".pl-table button").nth(1).click()
                expect(b("螺钉 B")).to_be_enabled()
            if name == "force":
                running()
                shot("force-320")
            expect(b("导出清单")).to_be_enabled(timeout=200000)
            assert event.value.status == 200
            assert "ndjson" in event.value.headers["content-type"]
            raw = page.evaluate("async () => await window.partsPayload")
            frames = [json.loads(row) for row in raw.splitlines()]
            assert [f["type"] for f in frames] == ["start"] + 4 * ["side"] + ["done"]
            assert [f["mode"] for f in frames[1:-1]] == [
                "retained" if name == "warm" else "computed"
            ] * 4
            assert frames[0]["fresh"] == (name == "force")
            assert frames[-1]["proof"]["report"]["complete"]
            c.emit(out, name + ".json", frames)
            mark(name)
            return frames[-1]["proof"]

        b("核对交付文件").click()
        running()
        station(1).click()
        b("停止核对").click()
        expect(dialog.get_by_role("alert")).to_contain_text("已停止核对")
        expect(b("导出清单")).to_have_count(0)
        expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
        shot("stopped")
        mark("stopped")
        b("关闭清单").click()
        page.reload()
        open_list()
        # CDP can discard a streamed response. Observe a copy in the browser after the abort test.
        page.evaluate("""() => {
          const send = window.fetch.bind(window)
          window.fetch = async (...args) => {
            const response = await send(...args)
            if (response.url.endsWith('/api/practice/parts/progress')) {
              window.partsPayload = response.clone().text().catch(() => null)
            }
            return response
          }
        }""")
        checked = check("cold", "核对交付文件")
        station(0).click()
        expect(dialog.locator(".pr-key")).to_be_visible(timeout=120000)
        shot("checked")
        again = check("warm", "重新核对")
        assert checked == again
        expect(dialog.locator(".pl-summary")).to_contain_text("4 版复用几何")
        shot("repeated")
        page.set_viewport_size({"width": 320, "height": 844})
        assert check("force", "从头核对") == checked
        page.set_viewport_size({"width": 1440, "height": 900})
        expect(dialog.locator(".pl-summary")).to_contain_text("4 版重算几何")
        mark("checked")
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
        assert delivered == checked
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
