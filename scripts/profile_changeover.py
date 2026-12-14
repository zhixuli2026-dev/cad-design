"""Observe local M12 interactions without modifying an existing project."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from .profile_practice import BASE, ROTATE


def run(pw, cpu):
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
        page.goto(BASE + "/?practice=1&review=1" + ("&cpu" if cpu else ""))
        expect(btn("检查 Ø20 换型")).to_be_visible(timeout=60000)
        mark("review", start)
        start = perf_counter()
        btn("检查 Ø20 换型").click()
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=60000)
        expect(btn("定位 P01")).to_be_visible()
        mark("visible", start)
        pick = perf_counter()
        page.mouse.click(596, 245)
        expect(page.locator(".sr-answer")).to_contain_text("发射面 X 22")
        mark("pick", pick)
        times["firstCorrectPick"] = round(perf_counter() - start, 4)
        start = perf_counter()
        btn("定位 P02").click()
        expect(page.locator(".co-scale")).to_contain_text("P02")
        mark("beam", start)
        layers = json.loads(
            (Path(__file__).resolve().parents[1] / "server/lessons/workcell.json").read_bytes()
        )
        study = json.loads(
            (Path(__file__).resolve().parents[1] / "server/studies/changeover.json").read_bytes()
        )
        layers.update(study["meshes"])
        visible = ["head", "neighbor", "seat", "shaft", "base", "carrier"]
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
        btn("复位视图").click()
        start = perf_counter()
        with page.expect_response(lambda r: r.url.endswith("/practice/changeover")) as response:
            btn("试算").click()
        times["responseHeaders"] = round(perf_counter() - start, 4)
        assert response.value.json()["trial"]["inWindow"]
        expect(page.locator(".sr-answer")).to_contain_text("试算覆盖")
        mark("extension", start)
        start = perf_counter()
        btn("整体平移").click()
        expect(page.locator(".co-adjust")).to_contain_text("Ø32 未覆盖")
        mark("counterexample", start)
        start = perf_counter()
        btn("Ø32").click()
        expect(page.locator(".co-scale")).to_contain_text("6.283")
        mark("swap", start)
        start = perf_counter()
        btn("撤销").click()
        expect(page.locator(".sr-answer")).to_contain_text("当前截面与距离均满足")
        mark("undo", start)
        start = perf_counter()
        page.get_by_label("加入试挡片").check()
        expect(page.locator(".sr-answer")).to_contain_text("P02 被挡片遮住")
        mark("screen", start)
        assert requests == ["", "/assessment"] + ["/changeover"] * 6
        return {
            "chromium": browser.version,
            "seconds": times,
            "frames": stats,
            "requests": requests,
        }
    finally:
        browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with sync_playwright() as pw:
        rows = [run(pw, cpu) for cpu in (False, True)]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    for row in rows:
        print(row["seconds"], row["frames"]["medianMs"], row["frames"]["p95Ms"])


if __name__ == "__main__":
    main()
