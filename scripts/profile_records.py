"""Exercise handover between clean browser contexts on an empty, temporary service."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep
from zipfile import ZipFile

import uvicorn
from playwright.sync_api import expect, sync_playwright

from dev import find_cli, isolated, unused_port
from server.api import create_app

ROUTE = "/?practice=1&review=1&changeover&stepped&fence&hold"
BOOK = "/?practice=1&records="


def run(browser, base, out, cpu, *, full=True):
    suffix = "&cpu" if cpu else ""
    timings = {}
    console_errors = []

    def page_for(width=1440, height=900):
        p = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        p.set_default_timeout(90000)
        p.on("pageerror", lambda e: console_errors.append(str(e)))
        return p

    def b(text):
        return page.get_by_role("button", name=text, exact=True)

    def field(text):
        return page.get_by_label(text, exact=True)

    def snap(name):
        page.wait_for_timeout(260)
        page.screenshot(path=out / ("record-" + name + ".png"), full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")

    def elapsed(name, start):
        page.evaluate(
            "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(0))))"
        )
        timings[name] = round(perf_counter() - start, 4)

    def save(reason, title=None, *, fork=False):
        b("保存方案" if title else "保存新版本").click()
        if title:
            field("方案名称").fill(title)
        field("选择理由").fill(reason)
        field("待确认事项").fill("向工位负责人核实接杆长度")
        if fork:
            page.get_by_role("checkbox", name="从第 1 版另存为独立方案").check()
        if title:
            snap("save")
        if title and full:
            # The database commit succeeds but the browser never receives that receipt.
            def lose_reply(route):
                response = route.fetch(timeout=90000)
                assert response.ok and not response.json()["replayed"]
                route.fulfill(status=503, json={"detail": "未收到保存回执，请原样重试"})

            page.route("**/records", lose_reply)
            b("确认保存").click()
            expect(page.get_by_role("alert")).to_contain_text("未收到保存回执", timeout=90000)
            page.unroute("**/records")
            snap("lost-reply")
        start = perf_counter()
        with page.expect_response(
            lambda r: r.url.endswith("/records") and r.request.method == "POST"
        ) as done:
            b("确认另存" if fork else "确认保存").click()
        res = done.value
        assert res.status == 200, res.text()[:160]
        assert res.json()["replayed"] == bool(title and full)
        rec = res.json()["record"]
        expect(page.locator(".rs-baseline")).to_contain_text("已保存方案", timeout=60000)
        elapsed("save" + str(rec["revision"]) + ("-fork" if fork else ""), start)
        return rec

    page = page_for()
    page.goto(base + "/")
    b("版本历史").click()
    link = page.get_by_role("link", name="工位方案 · 打开另存的设计")
    expect(link).to_have_attribute("href", "?practice=1&records=")
    page.goto(base + BOOK + suffix)
    expect(page.get_by_text("尚未保存工位方案。")).to_be_visible(timeout=60000)
    snap("empty")
    page.get_by_role("link", name="新方案").click()
    panel = page.locator(".sr-answer")
    expect(panel).to_contain_text("可试装固定件", timeout=90000)
    expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
    b("同时操作").click()
    expect(panel).to_contain_text("重叠 1 mm", timeout=60000)
    b("暂不采用").click()
    expect(b("再看建议")).to_be_visible()
    b("再看建议").click()
    page.mouse.click(425, 408)
    expect(panel).to_contain_text("套筒 A · 接口依据", timeout=15000)
    b("总装").click()
    snap("blocked")
    first = save("两处同时操作有干涉，先保留原孔距和工具作对照", "Ø32 端面定位 · 工具试装")
    assert first["view"]["picked"] == "toolA" and first["view"]["mode"] == 1
    assert first["issues"] == ["adjacent"]
    page.close()

    page = page_for()
    start = perf_counter()
    page.goto(base + BOOK + suffix)
    expect(page.locator(".rs-reader h1")).to_have_text(first["title"], timeout=60000)
    expect(page.locator(".rs-reader")).to_contain_text(first["reason"])
    expect(page.locator(".rs-reader")).to_contain_text("历史记录，尚未复核")
    elapsed("find", start)
    snap("read")
    field("查找已载入的方案").fill("F4")
    assert page.locator(".rs-choice").count() == 0
    field("查找已载入的方案").fill("Ø32")
    start = perf_counter()
    page.locator(".rs-choice").click()
    expect(b("复核并继续设计")).to_be_enabled(timeout=60000)
    elapsed("read", start)
    original_url = page.url
    if full:

        def stale(route):
            result = route.fetch(timeout=90000)
            data = result.json()
            data["record"]["ref"]["seal"] = "a" * 64
            route.fulfill(response=result, json=data)

        page.route("**/records/reopen", stale)
        b("复核并继续设计").click()
        expect(page.get_by_role("alert")).to_contain_text("不一致", timeout=90000)
        expect(b("保存新版本")).to_have_count(0)
        snap("refused")
        page.unroute("**/records/reopen")
    start = perf_counter()
    b("重新核实" if full else "复核并继续设计").click()
    panel = page.locator(".sr-answer")
    expect(panel).to_contain_text("已复核原件和定位", timeout=90000)
    expect(panel).to_contain_text("套筒 A · 接口依据")
    expect(b("总装")).to_have_attribute("aria-pressed", "true")
    expect(b("导出固定件")).to_be_disabled()
    expect(field("杆长")).to_be_editable()
    elapsed("recheckAfterRefusal" if full else "recheck", start)
    snap("resume")
    b("试用套筒外径 11.5 mm").click()
    expect(panel).to_contain_text("可试装固定件", timeout=60000)
    expect(panel).to_contain_text("复核套筒路径和邻位")
    b("撤销试改").click()
    expect(panel).to_contain_text("重叠 1 mm", timeout=60000)
    start = perf_counter()
    b("试用套筒外径 11.5 mm").click()
    expect(panel).to_contain_text("有未保存的试改", timeout=60000)
    elapsed("revise", start)
    snap("compare")
    second = save("并行操作要求不变，试用小外径工具")
    assert second["revision"] == 2 and second["base"] == first["ref"]
    assert second["delta"]["affected"] == ["tool"]
    assert not second["issues"]
    page.reload()
    expect(page.locator(".rs-reader")).to_contain_text(second["reason"], timeout=60000)
    snap("version")
    start = perf_counter()
    b("复核并继续设计").click()
    expect(b("导出固定件")).to_be_enabled(timeout=90000)
    expect(field("套筒外径")).to_have_value("11.5")
    elapsed("recheckClear", start)
    if full:

        def fail(route):
            route.fulfill(status=503, json={"detail": "本次生成暂不可用"})

        page.route("**/records/generate", fail)
        b("导出固定件").click()
        expect(b("重试导出")).to_be_visible(timeout=30000)
        snap("retry")
        page.unroute("**/records/generate")

    def download(filename, btn):
        before = perf_counter()
        with page.expect_download(timeout=180000) as dl:
            b(btn).click()
            if full and filename == "small":
                expect(page.locator(".rs-export")).to_be_visible(timeout=10000)
                snap("waiting")
        dest = out / (filename + ".zip")
        dl.value.save_as(dest)
        expect(page.locator(".sr-answer")).to_contain_text("已核对并导出", timeout=20000)
        elapsed(filename, before)
        with ZipFile(dest) as z:
            manifest = json.loads(z.read("manifest.json"))
            for k, h in manifest["sha256"].items():
                assert sha256(z.read(k)).hexdigest() == h
            return manifest["sha256"]

    shapes = download("small", "重试导出" if full else "导出固定件")
    assert shapes["study.json"] == second["fingerprint"]
    rows = [first, second]
    if full:
        field("杆长").fill("11.5")
        expect(b("保存新版本")).to_be_disabled()
        b("复算").click()
        expect(panel).to_contain_text("A、B 随杆长移位", timeout=60000)
        third = save("增加头部余隙，检查两处位置变化")
        assert third["revision"] == 3 and third["base"] == second["ref"]
        changed = download("long", "导出固定件")
        assert changed["study.json"] == third["fingerprint"]
        assert (
            changed["jaw.step"] == shapes["jaw.step"]
            and changed["screw.step"] != shapes["screw.step"]
        )
        rows.append(third)
        b("返回列表").click()
        expect(page.locator(".rs-reader")).to_contain_text(third["reason"], timeout=60000)
        b("查看上一版").click()
        expect(page.locator(".rs-reader")).to_contain_text(second["reason"], timeout=60000)
        page.goto(original_url)
        expect(page.locator(".rs-reader")).to_contain_text(first["reason"], timeout=60000)
        b("复核并继续设计").click()
        expect(panel).to_contain_text("重叠 1 mm", timeout=90000)
        b("依次操作").click()
        expect(panel).to_contain_text("可试装固定件", timeout=60000)
        b("保存新版本").click()
        field("选择理由").fill("保留工具，改用分开操作")
        b("确认保存").click()
        expect(page.get_by_role("alert")).to_contain_text("已有后续修改", timeout=60000)
        snap("stale")
        b("取消").click()
        fork = save("保留工具，改用分开操作", fork=True)
        assert fork["series"] != first["series"] and fork["base"] == first["ref"]
        rows.append(fork)
        b("返回列表").click()
        expect(page.locator(".rs-reader")).to_contain_text(fork["reason"], timeout=60000)
        snap("fork")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(original_url)
    expect(page.locator(".rs-reader")).to_contain_text(first["reason"], timeout=60000)
    snap("narrow")
    b("复核并继续设计").click()
    expect(page.locator(".sr-answer")).to_contain_text("套筒 A · 接口依据", timeout=90000)
    snap("narrow-model")
    page.close()
    assert not console_errors, console_errors
    return {"version": browser.version, "cpu": cpu, "seconds": timings, "records": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--ui", type=Path, default=Path("web/dist"))
    parser.add_argument("--cpu", action="store_true")
    args = parser.parse_args()
    find_cli()
    args.out.mkdir(exist_ok=False, parents=True)
    with (
        TemporaryDirectory(prefix="cad-history-") as tmp,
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
                    evidence = run(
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
