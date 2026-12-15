"""Exercise local file selection in a real browser on isolated services."""

import json
from time import perf_counter
from zipfile import ZipFile

import httpx
from playwright.sync_api import expect

from .check_changeover import sha
from .local_shaft_cases import make_inputs
from .profile_workpiece import main
from .workpiece_cases import URL, baseline


def run(browser, base, out, cpu, *, full=True):
    errors = []
    times = {}
    suffix = "&cpu" if cpu else ""
    book = base + "/?practice=1&records="

    def fresh():
        p = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        p.set_default_timeout(90000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        return p

    page = fresh()

    def b(label):
        return page.get_by_role("button", name=label, exact=True)

    def snap(key):
        page.wait_for_timeout(300)
        page.screenshot(path=out / ("local-" + key + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")

    def elapsed(key, t):
        page.evaluate(
            "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(0))))"
        )
        times[key] = round(perf_counter() - t, 4)

    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=120, trust_env=False
    ) as web:
        orig = baseline(web)
    first = book + orig["ref"]["id"] + suffix
    page.goto(first)
    expect(b("评估工件换版")).to_be_enabled(timeout=60000)
    parts = make_inputs()
    source_name = "工位来件 · 2026-12-14 · 研发样件 000001.step"

    def aligned():
        return page.get_by_role("checkbox", name="确认此安装方向与图样相符")

    def load_part(raw, name=source_name):
        with page.expect_file_chooser() as choose:
            b("选择本机 STEP").click()
        choose.value.set_files(
            {"name": name, "mimeType": "application/octet-stream", "buffer": raw}
        )

    b("评估工件换版").click()
    expect(b("选择本机 STEP")).to_be_enabled()
    if full:
        load_part(b"not a part")
        expect(page.get_by_role("alert")).to_contain_text("STEP", timeout=90000)
        assert not b("采纳换件…").count()
        snap("rejected")
        load_part(parts["short"])
        expect(b("选择新版 L2")).to_be_enabled(timeout=90000)
        b("选择新版 L2").click()
        expect(b("确认 L2 与 F1，复算")).to_be_disabled()
        aligned().check()
        b("确认 L2 与 F1，复算").click()
        expect(page.locator(".wc-panel h1")).to_have_text("需要协调工位", timeout=90000)
        assert not b("采纳换件…").count()
        snap("short")
        b("撤销试改").click()

        def forged(route):
            response = route.fetch(timeout=90000)
            result = response.json()
            result["newPart"]["part"]["axis"] = "X"
            route.fulfill(json=result)

        page.route("**/records/files/compare", forged)
        load_part(parts["A"])
        expect(page.get_by_role("alert")).to_contain_text("不一致", timeout=90000)
        page.unroute("**/records/files/compare")
        assert not b("采纳换件…").count()
        snap("forged")
    t = perf_counter()
    load_part(parts["A"])
    expect(b("选择新版 L4")).to_be_enabled(timeout=90000)
    elapsed("chooseAndCompare", t)
    expect(page.locator(".wc-local")).to_contain_text(sha(parts["A"])[:12])
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    assert not aligned().is_checked()
    snap("new")
    page.mouse.click(620, 327)
    expect(b("选择新版 L4")).to_have_attribute("aria-pressed", "true", timeout=8000)
    expect(b("确认 L4 与 F1，复算")).to_be_disabled()
    aligned().check()
    snap("picked")
    b("选择新版 L2").click()
    t = perf_counter()
    b("确认 L2 与 F1，复算").click()
    expect(page.locator(".wc-panel h1")).to_have_text("止挡可以沿用", timeout=90000)
    elapsed("keep", t)
    snap("keep")
    b("撤销试改").click()
    b("选择新版 L4").click()
    t = perf_counter()
    b("确认 L4 与 F1，复算").click()
    expect(b("调整后")).to_have_attribute("aria-pressed", "true", timeout=90000)
    expect(page.locator(".wc-panel")).to_contain_text("17.925")
    elapsed("rebuild", t)
    snap("preview")
    with page.expect_download() as dl:
        b("评估记录").click()
    dl.value.save_as(out / "comparison.json")
    report = json.loads((out / "comparison.json").read_bytes())
    assert report["report"]["proposal"]["reach"] == 17.925
    for width in (820, 320, 390):
        page.set_viewport_size({"width": width, "height": 844})
        page.wait_for_timeout(300)
        assert page.locator(".wc-local").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth"), width
        assert b("采纳换件…").evaluate("el=>el.getBoundingClientRect().right<=window.innerWidth")
    snap("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    b("采纳换件…").click()
    expect(b("确认采纳并保存")).to_be_disabled()
    page.get_by_label("测量段依据").fill("测量任务指定本地件 L4，按局部 Z 正向安装")
    snap("confirm")
    if full:

        def drop(route):
            response = route.fetch(timeout=120000)
            assert response.ok and not response.json()["replayed"]
            route.fulfill(status=503, json={"detail": "回执丢失，请原样重试"})

        page.route("**/records/files/adopt", drop)
        b("确认采纳并保存").click()
        expect(page.get_by_role("alert")).to_contain_text("回执丢失", timeout=120000)
        snap("retry")
        page.unroute("**/records/files/adopt")
    t = perf_counter()
    b("确认采纳并保存").click()
    expect(page.locator(".wc-note")).to_contain_text("L1 → L4", timeout=120000)
    elapsed("adoptRetry" if full else "adopt", t)
    second = page.url
    assert second != first
    snap("saved")
    current = page.request.get(base + URL).json()["items"]
    assert len(current) == 3 and current[0]["revision"] == 3
    ident = current[0]["ref"]["id"]
    final = page.request.get(base + URL + "/" + ident).json()
    assert final["change"] == report
    assert "工位来件" not in json.dumps(final, ensure_ascii=False)
    assert final["dependencies"]["files"]["workpiece.step"] == sha(parts["A"])
    assert page.request.get(base + URL + "/" + orig["ref"]["id"]).json() == orig
    page.close()
    page = fresh()
    page.goto(second)
    expect(page.locator(".wc-note")).to_contain_text("L1 → L4", timeout=60000)
    t = perf_counter()
    b("复核并继续设计").click()
    expect(b("导出固定件")).to_be_enabled(timeout=90000)
    elapsed("reopen", t)
    snap("resumed")
    t = perf_counter()
    with page.expect_download(timeout=210000) as dl:
        b("导出固定件").click()
    dl.value.save_as(out / "changed.zip")
    elapsed("download", t)
    with ZipFile(out / "changed.zip") as z:
        assert json.loads(z.read("study.json")) == final["report"]
        assert json.loads(z.read("checks.json"))["screws"][0]["xyz"] == [-6, -19.5, 9]
    page.close()
    page = fresh()
    page.goto(second)
    expect(b("评估工件换版")).to_be_enabled(timeout=60000)
    b("评估工件换版").click()
    load_part(parts["A"], "换个文件名.stp")
    expect(page.locator(".wc-panel h1")).to_have_text("与原件一致", timeout=90000)
    assert b("采纳换件…").count() == 0
    load_part(parts["B"])
    expect(b("选择新版 L2")).to_be_enabled(timeout=90000)
    expect(page.locator(".wc-local")).to_contain_text(sha(parts["B"])[:12])
    assert not aligned().is_checked()
    aligned().check()
    b("选择新版 L2").click()
    b("确认 L2 与 F1，复算").click()
    expect(page.locator(".wc-panel h1")).to_have_text("需重建止挡", timeout=90000)
    expect(page.locator(".wc-panel")).to_contain_text("6.55")
    snap("next")
    b("不采纳").click()
    expect(b("评估工件换版")).to_be_enabled(timeout=60000)
    assert len(page.request.get(base + URL).json()["items"]) == 3
    page.close()
    assert errors == [], errors
    return {
        "version": browser.version,
        "cpu": cpu,
        "seconds": times,
        "original": orig,
        "derived": final,
    }


if __name__ == "__main__":
    main(run)
