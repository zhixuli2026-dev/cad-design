"""Exercise a simultaneous station revision, stale confirmation and deliberate reassignment."""

from time import perf_counter
from urllib.parse import parse_qs, urlparse

from httpx import Client
from playwright.sync_api import expect

from . import duty_cases as cases
from . import export_cases as jobs
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.set_default_timeout(90000)
    part = cases.samples()["C"]

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def approve(why):
        button("核对分工").click()
        page.get_by_label("分工依据", exact=True).fill(why)
        page.get_by_role("checkbox").check()
        button("确认保存分工").click()

    def snapshot(key):
        times[key] = round(perf_counter() - start, 4)
        print(key, times[key], flush=True)
        page.screenshot(path=out / (key + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

    with Client(base_url=base, timeout=120, trust_env=False, headers=jobs.HEADERS) as api:
        draft = cases.plan(api, part)
        src = cases.save(api, part, cases.confirm(draft))
        left, right = [v["item"] for v in src["stations"]]
        start = perf_counter()
        page.goto(
            base + "/?practice=1&records=&duties=" + src["ref"]["id"] + ("&cpu" if cpu else "")
        )
        duty = page.get_by_label("职责 L2", exact=True)
        expect(duty.get_by_role("button", name="后台出件")).to_be_enabled(timeout=60000)
        button("调整分工或换件").click()
        expect(button("核对分工")).to_be_enabled(timeout=90000)
        expect(page.locator(".du-assign")).to_contain_text("沿用")
        assign = page.get_by_label("L4 的工位", exact=True)
        assign.select_option("A")

        # The active editor still refers to the previous station, same physical reach.
        locked = jobs.post(
            api, jobs.declare(left, why="Q18 现场确认左侧外伸 7.3 mm 为项目硬点"), "/reach"
        )
        assert locked["revision"] == 2 and locked["control"]["scope"] == "hard"
        with page.expect_response(lambda r: r.url.endswith(cases.URL + "/save")) as stale:
            approve("Q19 同站换挡，核对重复定位")
        assert stale.value.status == 409
        expect(page.get_by_role("alert")).to_contain_text("关联工位已有新版", timeout=60000)
        snapshot("stale")
        assert len(api.get(cases.URL).json()["items"]) == 1
        button("分工记录").click()
        expect(duty).to_contain_text("需复核", timeout=60000)
        expect(duty.get_by_role("button", name="后台出件")).to_have_count(0)
        expect(page.locator(".du-state")).to_contain_text("1 / 2")
        current = duty.get_by_role("link", name="第 2 版", exact=True).get_attribute("href")
        assert parse_qs(urlparse(current).query)["records"] == [locked["ref"]["id"]]
        snapshot("newer")
        button("调整分工或换件").click()
        expect(page.locator(".du-impact")).to_contain_text("已有后续版", timeout=90000)
        page.get_by_text("新建设计 · 可选用已有工位", exact=True).click()
        field = page.get_by_label("L2 已有工位地址", exact=True)
        field.fill(base + "/?practice=1&records=" + right["ref"]["id"])
        button("核对并选用").click()
        expect(page.get_by_role("alert")).to_contain_text("职责", timeout=60000)
        expect(button("核对分工")).to_be_disabled()
        field.fill(current)
        button("核对并选用").click()
        expect(page.locator(".du-assign")).to_contain_text("项目硬点", timeout=60000)
        assign.select_option("A")
        snapshot("matched")
        approve("Q19 确认采用最新硬点。两次靠挡，切换机构与重复定位待查")
        expect(page.locator(".du-state")).to_contain_text("同工位换位", timeout=90000)
        expect(page.locator(".du-state")).to_contain_text("2 / 2")
        expect(duty).to_contain_text(locked["control"]["reason"])
        snapshot("relocated")
        ident = parse_qs(urlparse(page.url).query)["duties"][0]
        revised = api.get(cases.URL + "/" + ident).raise_for_status().json()
        assert revised["owners"] == ["A", "A"] and revised["decision"] == "relocate"
        assert revised["revision"] == 2 and revised["form"]["base"] == src["ref"]
        assert revised["links"] == [locked["ref"], right["ref"]]
        assert revised["stations"][0]["item"] == locked and revised["stations"][1]["item"] == right
        button("查看上一版分工").click()
        expect(page.locator(".du-state")).to_contain_text("历史记录", timeout=60000)
        expect(button("后台出件")).to_have_count(0)
        snapshot("history")
        original = cases.read(api, src["ref"])
        assert original["links"] == src["links"] and original["latest"]["id"] == ident
        assert len(api.get(cases.RECORDS).json()["items"]) == 3
        assert len(api.get(cases.URL).json()["items"]) == 2
        assert api.get(jobs.URL).json()["items"] == []
        assert not errors, errors
    page.close()
    return {
        "seconds": times,
        "cpu": cpu,
        "browser": browser.version,
        "stale": 409,
        "old": original,
        "new": revised,
    }


if __name__ == "__main__":
    main(run)
