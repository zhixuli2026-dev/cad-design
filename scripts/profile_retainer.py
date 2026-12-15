"""Observe the retainer review in two renderers, with an actual local candidate download."""

import argparse
import json
import math
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, sleep

from playwright.sync_api import expect, sync_playwright

from .profile_practice import BASE, ROTATE


def run(pw, cpu, base=BASE):
    browser = pw.chromium.launch(
        args=["--disable-gpu", "--disable-webgl"] if cpu else ["--enable-unsafe-swiftshader"]
    )
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.set_default_timeout(90000)
        times = {}
        requests = []
        page.on(
            "request",
            lambda r: (
                requests.append(r.url.split("/api/practice")[-1])
                if "/api/practice" in r.url
                else None
            ),
        )

        def btn(name):
            return page.get_by_role("button", name=name, exact=True)

        def mark(key, start):
            page.evaluate(
                "() => new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(0))))"
            )
            times[key] = round(perf_counter() - start, 4)

        start = perf_counter()
        with page.expect_response("**/practice/fence/plan") as original:
            page.goto(
                base + "/?practice=1&review=1&changeover&stepped&fence" + ("&cpu" if cpu else "")
            )
        expect(btn("验证固定")).to_be_enabled(timeout=90000)
        panel = page.locator(".sr-answer")
        source = original.value.json()
        mark("parent", start)
        start = perf_counter()
        with page.expect_response("**/practice/retainer/plan") as planned:
            btn("验证固定").click()
        times["headers"] = round(perf_counter() - start, 4)
        expect(panel).to_contain_text("可试装固定件", timeout=45000)
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
        mark("visible", start)
        pick = perf_counter()
        page.mouse.click(425, 408)
        expect(panel).to_contain_text("套筒 A · 接口依据", timeout=12000)
        mark("pick", pick)
        times["firstCorrectPick"] = round(perf_counter() - start, 4)
        item = planned.value.json()
        assert item["report"]["request"]["setup"]["length"] == 11
        start = perf_counter()
        btn("同时操作").click()
        expect(panel).to_contain_text("重叠 1 mm", timeout=45000)
        mark("change", start)
        start = perf_counter()
        btn("下一步").click()
        expect(page.locator(".rt-path")).to_contain_text("平端贴底")
        mark("next", start)
        start = perf_counter()
        btn("撤销试改").click()
        expect(panel).to_contain_text("可试装固定件", timeout=45000)
        mark("undo", start)
        btn("总装").click()
        btn("拆卸").click()
        expect(page.locator(".rt-path")).to_contain_text("先移开工件")
        page.wait_for_timeout(350)
        layers = json.loads(
            (Path(__file__).resolve().parents[1] / "server/lessons/workcell.json").read_bytes()
        )
        layers.update(item["meshes"])
        layers["shaft"] = source["meshes"][0]["shaft"]
        visible = [
            "head",
            "neighbor",
            "seat",
            "base",
            "carrier",
            "shaft",
            "table",
            "floor",
            "jaw",
            "screw",
            "screw",
        ]
        stats = page.locator(".pr-dock .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        assert (stats["renderer"] == "Canvas2D") == cpu and len(samples) == 36
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(v > 50 for v in samples),
            triangles=sum(len(f["indices"]) // 3 for k in visible for f in layers[k]["faces"]),
            components=visible,
        )
        start = perf_counter()
        with page.expect_download(timeout=180000) as dl:
            btn("导出固定件").click()
        assert dl.value.failure() is None
        expect(panel).to_contain_text("已核对并导出")
        mark("download", start)
        assert requests.count("/retainer/plan") == 3 and requests.count("/retainer/generate") == 1
        return {
            "chromium": browser.version,
            "seconds": times,
            "frames": stats,
            "requests": requests,
        }
    finally:
        browser.close()


def isolated_run(cpu):
    # A separate invocation for each renderer avoids shared model/template caches.
    import uvicorn

    from dev import find_cli, isolated, unused_port
    from server.api import create_app

    find_cli()
    with (
        TemporaryDirectory(prefix="cad-perf-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
    ):
        port = unused_port()
        server = uvicorn.Server(
            uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
        )
        thread = Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(240):
                if server.started:
                    break
                sleep(0.25)
            if not server.started:
                raise RuntimeError("Isolated service did not start")
            with sync_playwright() as pw:
                return run(pw, cpu, f"http://127.0.0.1:{port}")
        finally:
            server.should_exit = True
            thread.join(15)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--isolated", choices=("webgl", "cpu"), help="Start a fresh service and run one renderer"
    )
    args = cli.parse_args()
    if args.isolated:
        rows = [isolated_run(args.isolated == "cpu")]
    else:
        with sync_playwright() as pw:
            rows = [run(pw, cpu) for cpu in (False, True)]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    for row in rows:
        print(row["seconds"], row["frames"]["medianMs"], row["frames"]["p95Ms"])


if __name__ == "__main__":
    main()
