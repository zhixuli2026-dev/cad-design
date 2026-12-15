"""Abandon, replace and retry live stop edits, including a missing trailer and a superseding save."""

from time import perf_counter

import httpx
from playwright.sync_api import expect

from . import mechanism_cases as c
from .profile_workpiece import main


def run(browser, base, out, cpu, *, full=True):
    with httpx.Client(
        base_url=base, headers=c.pair.HEADERS, trust_env=False, timeout=240
    ) as client:
        parent = c.parent(client, split=True, reverse=True, extension=5.645)
    url = base + "/?practice=1&records=&batches=" + parent["ref"]["id"] + ("&cpu" if cpu else "")
    p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    p.set_default_timeout(180000)
    expect.set_options(timeout=180000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    stamps = {}
    replies = []

    def b(name):
        return p.get_by_role("button", name=name, exact=True)

    def field(name):
        return p.get_by_label(name, exact=True)

    def shot(name):
        p.wait_for_timeout(160)
        p.screenshot(path=out / (name + ".png"))
        bad = p.evaluate("""()=>[document.documentElement,...document.querySelectorAll(
        '.me-shell header,.wc-scroll,.wc-panel,.me-running,.me-proof,.me-retry,.me-control,.rt-slider'
        )].filter(n=>n.scrollWidth>n.clientWidth+1).map(n=>[n.className,n.clientWidth,n.scrollWidth])""")
        assert not bad, (name, bad)
        stamps[name] = round(perf_counter() - start, 4)
        print(name, stamps[name], flush=True)

    def ready(value):
        expect(field("机械装配")).to_have_attribute("aria-busy", "false")
        expect(p.locator(".me-rows")).to_contain_text(value)
        expect(field("止挡外伸")).to_have_value(value)
        expect(b("保存机械版")).to_be_enabled()

    def input_value(v):
        field("止挡外伸").fill(v)
        field("止挡外伸").press("Enter")

    p.goto(url)
    expect(b("机械详设")).to_be_enabled()
    start = perf_counter()
    b("机械详设").click()
    b("原评审 · Ø20").click()
    expect(b("原评审 · Ø20")).to_have_attribute("aria-pressed", "true")
    expect(b("停止等待")).to_be_enabled()
    b("核对 P02").click()
    expect(b("原评审测线 P02")).to_have_attribute("aria-pressed", "true")
    b("原评审测线 P01").click()
    expect(b("核对 P01")).to_have_attribute("aria-pressed", "true")
    shot("reading")
    ready("16.925")
    b("看旋进位置").click()
    cursor = field("装卸步骤").input_value()
    assert cursor not in ("0", "19")
    input_value("16.801")
    expect(p.locator(".me-running")).to_contain_text("Ø32 沿用")
    expect(b("保存机械版")).to_be_disabled()
    expect(p.locator(".ba-wait")).to_have_count(0)
    shot("waiting")
    b("停止等待").click()
    expect(b("重建装配")).to_be_enabled()
    expect(field("止挡外伸")).to_have_value("16.801")
    expect(b("保存机械版")).to_be_disabled()
    expect(p.locator(".me-rows")).to_contain_text("16.925")
    shot("stopped")
    input_value("16.75")
    ready("16.75")
    expect(b("仰视")).to_have_attribute("aria-pressed", "true")
    expect(field("装卸步骤")).to_have_value(cursor)
    expect(p.locator(".me-proof")).to_contain_text("Ø20 重算，Ø32 沿用")
    shot("replaced")
    input_value("16.8")
    expect(p.locator(".me-running")).to_contain_text("Ø32 沿用")
    field("止挡外伸").fill("16.7")
    expect(b("停止等待")).to_have_count(0)
    expect(b("保存机械版")).to_be_disabled()
    b("重建装配").click()
    ready("16.7")
    shot("newer")
    b("全部复算").click()
    expect(p.locator(".me-running")).to_be_visible()
    ready("16.7")
    expect(p.locator(".me-proof")).to_contain_text("两批均已重算")
    shot("fresh")
    b("回工作位").click()

    def truncate(route):
        # Keep the genuine result packet, lose only its final acknowledgment.
        r = route.fetch(timeout=180000)
        lines = r.body().splitlines(keepends=True)
        assert len(lines) == 6
        replies.append(len(lines) - 1)
        route.fulfill(status=200, content_type="application/x-ndjson", body=b"".join(lines[:-1]))

    p.set_viewport_size({"width": 320, "height": 844})
    p.route("**/api/practice/mechanisms/progress", truncate, times=1)
    input_value("16.625")
    expect(p.get_by_role("alert")).to_contain_text("不完整")
    expect(b("保存机械版")).to_be_disabled()
    expect(p.locator(".me-rows")).to_contain_text("16.7")
    p.locator(".me-retry").scroll_into_view_if_needed()
    shot("truncated-320")
    b("重试核对").click()
    ready("16.625")
    expect(p.locator(".me-proof")).to_contain_text("两批沿用")
    expect(p.get_by_role("alert")).to_have_count(0)
    p.locator(".me-proof").scroll_into_view_if_needed()
    shot("retry-320")
    p.set_viewport_size({"width": 1440, "height": 900})
    with httpx.Client(
        base_url=base, headers=c.pair.HEADERS, trust_env=False, timeout=240
    ) as client:
        state = c.preview(client, c.spec(parent, {"20": 16.75, "32": 6.675}))
        first = c.save(client, c.command(state, note="同事先保存了 16.75 mm 的机械版。"))
    input_value("16.5")
    expect(p.get_by_role("alert")).to_contain_text("版本")
    expect(b("保存机械版")).to_be_disabled()
    shot("stale")
    b("重开最新机械版").click()
    expect(b("下载装配包")).to_be_enabled()
    expect(field("止挡外伸")).to_have_value("16.75")
    assert first["ref"]["id"] in p.url
    expect(p.locator(".me-note")).to_contain_text("同事先保存")
    shot("recovered")
    p.close()
    assert replies == [5] and not errors, errors
    return {
        "seconds": stamps,
        "cpu": cpu,
        "browser": browser.version,
        "step": int(cursor),
        "edition": first["ref"]["id"],
        "interrupted": 16.801,
        "kept": 16.925,
        "replaced": 16.75,
        "superseded": 16.8,
        "next": 16.7,
        "received": replies[0],
        "retried": 16.625,
        "stale": 16.5,
        "latest": 16.75,
    }


if __name__ == "__main__":
    main(run)
