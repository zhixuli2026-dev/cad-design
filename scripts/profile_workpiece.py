"""Hand a changed shaft to another browser, using temporary PG and versioned object storage."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep
from zipfile import ZipFile

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from dev import find_cli, isolated, unused_port
from server.api import create_app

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
        page.screenshot(path=out / ("change-" + key + ".png"), full_page=True)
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
    snap("source")
    t = perf_counter()
    b("评估工件换版").click()
    expect(b("选择新版 L4")).to_be_enabled(timeout=90000)
    elapsed("compare", t)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    expect(b("先选择新版外圆")).to_be_disabled()
    snap("new")
    b("原方案").click()
    expect(page.locator(".pr-legend")).to_contain_text("原测量段 L1")
    snap("old")
    b("新件原位").click()
    # Fixed viewport and reset pose. Hit the actual L4 surface before checking the profile controls.
    page.mouse.click(620, 327)
    expect(b("选择新版 L4")).to_have_attribute("aria-pressed", "true", timeout=8000)
    snap("picked")
    b("选择外圆 L1").click()
    expect(page.locator(".wc-panel")).to_contain_text("该处为 Ø30")
    expect(b("先选择新版外圆")).to_be_disabled()
    b("选择新版 L2").click()
    if full:

        def forged(route):
            response = route.fetch(timeout=90000)
            body = response.json()
            body["report"]["axes"][0][0] = -7
            route.fulfill(response=response, json=body)

        page.route("**/records/compare", forged)
        b("确认 L2 与 F1，复算").click()
        expect(page.get_by_role("alert")).to_contain_text("不一致", timeout=90000)
        expect(b("采纳换件…")).to_have_count(0)
        snap("refused")
        page.unroute("**/records/compare")
    t = perf_counter()
    b("确认 L2 与 F1，复算").click()
    expect(page.locator(".wc-panel h1")).to_have_text("止挡可以沿用", timeout=90000)
    elapsed("keep", t)
    snap("keep")
    b("撤销试改").click()
    expect(b("先选择新版外圆")).to_be_disabled()
    if full:
        for sample, name, confirm in [
            ("narrow", "short", "需要协调工位"),
            ("shoulder", "shoulder", "需重建止挡"),
        ]:
            page.get_by_label("换入工件").select_option(sample)
            expect(b("选择新版 L2")).to_be_enabled(timeout=90000)
            if sample == "shoulder":
                expect(page.locator(".wc-panel")).to_contain_text("55.09532")
                snap("collision")
            b("选择新版 L2").click()
            b("确认 L2 与 F1，复算").click()
            expect(page.locator(".wc-panel h1")).to_have_text(confirm, timeout=90000)
            if sample == "narrow":
                expect(b("采纳换件…")).to_have_count(0)
            snap(name)
        b("不采纳").click()
        expect(page.locator(".rs-choice")).to_have_count(2)
        b("评估工件换版").click()
        expect(b("选择新版 L4")).to_be_enabled(timeout=90000)
    b("选择外圆 L4").click()
    t = perf_counter()
    b("确认 L4 与 F1，复算").click()
    expect(b("调整后")).to_have_attribute("aria-pressed", "true", timeout=90000)
    expect(page.locator(".wc-panel")).to_contain_text("16.925")
    elapsed("rebuild", t)
    snap("preview")
    b("新件原位").click()
    expect(page.locator(".wc-reading")).to_contain_text("-5.575")
    snap("wrong")
    b("调整后").click()
    with page.expect_download() as dl:
        b("评估记录").click()
    dl.value.save_as(out / "comparison.json")
    report = json.loads((out / "comparison.json").read_bytes())
    assert report["report"]["proposal"]["reach"] == 16.925
    page.set_viewport_size({"width": 390, "height": 844})
    snap("narrow")
    page.set_viewport_size({"width": 1440, "height": 900})
    b("采纳换件…").click()
    expect(b("确认采纳并保存")).to_be_disabled()
    page.get_by_label("测量段依据").fill("演练任务要求核对换版轴右侧 L4，保留 F1 定位")
    snap("confirm")
    if full:

        def drop(route):
            response = route.fetch(timeout=120000)
            assert response.ok and not response.json()["replayed"]
            route.fulfill(status=503, json={"detail": "回执丢失，请原样重试"})

        page.route("**/records/adopt", drop)
        b("确认采纳并保存").click()
        expect(page.get_by_role("alert")).to_contain_text("回执丢失", timeout=120000)
        snap("retry")
        page.unroute("**/records/adopt")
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
    assert errors == [], errors
    return {
        "version": browser.version,
        "cpu": cpu,
        "seconds": times,
        "original": orig,
        "derived": final,
    }


def main(runner=run):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--ui", type=Path, default=Path("web/dist"))
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    find_cli()
    args.out.mkdir(exist_ok=False, parents=True)
    with (
        TemporaryDirectory(prefix="cad-compare-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
    ):
        port = unused_port()
        service = uvicorn.Server(
            uvicorn.Config(
                create_app(settings, directory=args.ui.resolve()),
                host="127.0.0.1",
                port=port,
                log_level="warning",
            )
        )
        thread = Thread(target=service.run, daemon=True)
        thread.start()
        try:
            for _ in range(360):
                if service.started or not thread.is_alive():
                    break
                sleep(0.25)
            assert service.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch(
                    args=["--disable-webgl", "--disable-gpu"]
                    if args.cpu
                    else ["--enable-unsafe-swiftshader"]
                )
                try:
                    evidence = runner(
                        browser, f"http://127.0.0.1:{port}", args.out, args.cpu, full=not args.cpu
                    )
                except Exception:
                    for ctx in browser.contexts:
                        for p in ctx.pages:
                            if not p.is_closed():
                                p.screenshot(
                                    path=args.out / "failed.png", full_page=True, timeout=10000
                                )
                    raise
                finally:
                    browser.close()
                (args.out / "journal.json").write_bytes(
                    (json.dumps(evidence, indent=2, ensure_ascii=False) + "\n").encode()
                )
                print(evidence["seconds"])
        finally:
            service.should_exit = True
            thread.join(30)


if __name__ == "__main__":
    main()
