"""Actual browser handoff while a background job is running."""

from time import perf_counter

import httpx
from playwright.sync_api import expect

from .export_cases import HEADERS, URL, change, check, prepare, verify
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    seconds = {}

    def visit(identity):
        p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.set_default_timeout(90000)
        p.goto(base + "/?practice=1&records=" + identity + ("&cpu" if cpu else ""))
        return p

    def b(text):
        return page.get_by_role("button", name=text, exact=True)

    def panel():
        return page.locator(".ex-panel")

    def snapshot(label):
        page.wait_for_timeout(300)
        page.screenshot(path=out / (label + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), label

    def mark(label):
        seconds[label] = round(perf_counter() - origin, 4)
        print(label, seconds[label], flush=True)

    with httpx.Client(base_url=base, headers=HEADERS, trust_env=False, timeout=180) as web:
        old, cmd = prepare(web)
        page = visit(old["ref"]["id"])
        expect(b("后台出件")).to_be_enabled(timeout=90000)
        snapshot("saved")
        origin = perf_counter()
        b("后台出件").click()
        expect(b("取消出件")).to_be_enabled(timeout=90000)
        expect(b("复核并继续设计")).to_be_enabled()
        mark("continued")
        snapshot("running")
        page.close()
        new = change(web, cmd)
        mark("amended")
        old_status = check(web, old)
        assert old_status["latest"]["revision"] == 5
        assert check(web, new)["job"] is None
        page = visit("")
        expect(panel()).to_contain_text("外伸 6.3 mm", timeout=90000)
        expect(b("后台出件")).to_be_enabled(timeout=90000)
        b("后台出件").click()
        expect(b("取消出件")).to_be_enabled(timeout=90000)
        b("取消出件").click()
        expect(panel()).to_contain_text("已取消出件", timeout=90000)
        cancelled = check(web, new)
        assert cancelled["job"]["phase"] == "cancelled"
        snapshot("cancelled")
        b("重新出件").click()
        expect(b("取消出件")).to_be_enabled(timeout=90000)
        mark("retryAccepted")
        b("复核并继续设计").click()
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=90000)
        expect(page.locator(".rs-baseline")).to_contain_text("第 5 版")
        expect(b("导出固定件")).to_be_enabled(timeout=90000)
        mark("workspace")
        expect(panel()).to_contain_text("外伸 6.3 mm")
        panel().scroll_into_view_if_needed()
        snapshot("design")
        page.get_by_label("杆长", exact=True).fill("10")
        b("复算").click()
        expect(b("保存新版本")).to_be_enabled(timeout=90000)
        expect(page.locator(".rs-baseline")).to_contain_text("有未保存的试改")
        assert not panel().count()
        mark("draft")
        snapshot("draft")
        b("返回列表").click()
        expect(b("复核并继续设计")).to_be_enabled(timeout=90000)
        b("出件记录").click()
        rows = page.locator(".rs-choice")
        expect(rows).to_have_count(2, timeout=90000)
        rows.filter(has_text="第 4 版").click()
        expect(panel()).to_contain_text("历史版本", timeout=90000)
        expect(panel()).to_contain_text("外伸 17.2 mm")
        snapshot("older")
        expect(b("下载第 4 版")).to_be_enabled(timeout=240000)
        mark("oldAvailable")
        if full:

            def substitute(route):
                response = route.fetch(timeout=180000)
                assert response.ok
                body = response.body()
                route.fulfill(response=response, body=body[:-1] + bytes([body[-1] ^ 1]))

            page.route("**/exports/download", substitute)
            b("下载第 4 版").click()
            expect(panel()).to_contain_text("已停止下载", timeout=120000)
            page.unroute("**/exports/download")
            snapshot("bad-response")
        files = {}
        for key, version in (("shifted", 4), ("D", 5)):
            if version == 5:
                page.close()
                page = visit(new["ref"]["id"])
                expect(b("下载第 5 版")).to_be_enabled(timeout=240000)
                mark("newAvailable")
                expect(panel()).not_to_contain_text("历史版本")
                b("出件记录").click()
                expect(page.locator(".rs-choice")).to_have_count(2, timeout=90000)
                snapshot("ready")
                for width in (320, 390, 820):
                    page.set_viewport_size({"width": width, "height": 844})
                    page.wait_for_timeout(300)
                    selector = b("下载第 5 版")
                    selector.scroll_into_view_if_needed()
                    assert selector.evaluate("e=>e.getBoundingClientRect().right<=innerWidth")
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
                    if width == 390:
                        snapshot("narrow")
                page.set_viewport_size({"width": 1440, "height": 900})
            with page.expect_download(timeout=150000) as dl:
                b("下载第 " + str(version) + " 版").click()
            files[key] = dl.value.suggested_filename
            assert f"-v{version:02}-" in files[key]
            dl.value.save_as(out / (key + ".zip"))
            mark("download" + key)
        page.close()
        versions = [old, new]
        statuses = [check(web, v) for v in versions]
        assert statuses[1]["job"]["previous"] == cancelled["job"]["id"]
        assert len(web.get(URL).json()["items"]) == 2
        checks = {
            name: verify(out, name, item)
            for name, item in zip(("shifted", "D"), versions, strict=True)
        }
        assert not errors, errors
        return {
            "browser": browser.version,
            "cpu": cpu,
            "versions": versions,
            "status": statuses,
            "cancelled": cancelled,
            "during": old_status,
            "seconds": seconds,
            "files": files,
            "archives": checks,
            "alteredRejected": full,
        }


if __name__ == "__main__":
    main(run)
