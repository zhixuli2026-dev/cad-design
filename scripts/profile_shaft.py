"""Observe stepped-shaft placement, including the isolated STEP read without modifying an existing project."""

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
        page.goto(BASE + "/?practice=1&review=1&changeover" + ("&cpu" if cpu else ""))
        expect(btn("接手 STEP 轴")).to_be_enabled(timeout=60000)
        expect(page.locator(".sr-answer")).to_contain_text("量程不足")
        btn("Ø32").click()
        expect(page.locator(".co-scale")).to_contain_text("外圆 6.283")
        mark("station", start)
        start = perf_counter()
        with page.expect_response("**/practice/shaft/read") as incoming:
            btn("接手 STEP 轴").click()
        times["readHeaders"] = round(perf_counter() - start, 4)
        item = incoming.value.json()
        assert item["diameter"] == 32 and item["part"]["unit"] == "mm"
        panel = page.locator(".sr-answer")
        expect(panel).to_contain_text("先选图样要求的外圆", timeout=60000)
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
        mark("visible", start)
        pick = perf_counter()
        page.mouse.click(385, 355)
        expect(panel).to_contain_text("量程内，P02 测错段")
        mark("pick", pick)
        times["firstCorrectPick"] = round(perf_counter() - start, 4)
        start = perf_counter()
        page.mouse.click(269, 397)
        expect(panel).to_contain_text("F1 端面 Y -34.5 至 -28 mm")
        mark("pickEnd", start)
        start = perf_counter()
        page.locator(".sh-try").click()
        expect(panel).to_contain_text("两束均落在目标段")
        mark("move", start)
        start = perf_counter()
        btn("撤销定位").click()
        expect(panel).to_contain_text("量程内，P02 测错段")
        mark("undo", start)
        btn("总装").click()
        page.wait_for_timeout(300)
        layers = json.loads(
            (Path(__file__).resolve().parents[1] / "server/lessons/workcell.json").read_bytes()
        )
        layers["shaft"] = item["mesh"]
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
        start = perf_counter()
        page.get_by_label("来件", exact=True).select_option("revision")
        expect(panel).to_contain_text("旧定位失效", timeout=45000)
        expect(page.get_by_label("目标外圆", exact=True)).to_have_value("")
        mark("swap", start)
        assert requests == [
            "",
            "/assessment",
            "/changeover",
            "/changeover",
            "/shaft/sample/32/groove",
            "/shaft/read",
        ] + ["/shaft/solve"] * 5 + ["/shaft/sample/32/revision", "/shaft/read", "/shaft/solve"]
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
