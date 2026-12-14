"""Measure M12 end-fence planning, inspection, frame cadence and a real local download."""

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
        page.goto(BASE + "/?practice=1&review=1&changeover&stepped" + ("&cpu" if cpu else ""))
        panel = page.locator(".sr-answer")
        expect(page.locator(".sh-profile")).to_be_visible(timeout=90000)
        page.mouse.click(385, 355)
        expect(panel).to_contain_text("量程内，P02 测错段", timeout=45000)
        page.mouse.click(269, 397)
        expect(panel).to_contain_text("F1 端面 Y -34.5 至 -28 mm", timeout=45000)
        mark("stationAndSelection", start)
        start = perf_counter()
        with page.expect_response("**/practice/fence/plan") as planned:
            btn("设计止挡").click()
        times["headers"] = round(perf_counter() - start, 4)
        expect(panel).to_contain_text("可重建止挡候选", timeout=60000)
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
        mark("visible", start)
        pick = perf_counter()
        page.mouse.click(338, 407)
        expect(panel).to_contain_text("止挡 · 接口依据")
        mark("pick", pick)
        times["firstCorrectPick"] = round(perf_counter() - start, 4)
        item = planned.value.json()
        assert item["report"]["reach"] == 7.425
        start = perf_counter()
        send = page.get_by_label("止挡试改指令")
        send.fill("外伸改为10.5 mm")
        send.press("Enter")
        expect(panel).to_contain_text("公称命中，极限测错段", timeout=45000)
        mark("change", start)
        start = perf_counter()
        btn("−Y 极限").click()
        expect(panel).to_contain_text("L2 · Ø30")
        mark("limit", start)
        start = perf_counter()
        btn("撤销试改").click()
        expect(panel).to_contain_text("可重建止挡候选", timeout=45000)
        mark("undo", start)
        btn("总装").click()
        page.wait_for_timeout(300)
        layers = json.loads(
            (Path(__file__).resolve().parents[1] / "server/lessons/workcell.json").read_bytes()
        )
        layers.update(item["meshes"][0])
        visible = ["head", "neighbor", "seat", "base", "carrier", "shaft", "clip"]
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
        with page.expect_download(timeout=140000) as dl:
            btn("重建并导出").click()
        assert dl.value.failure() is None
        expect(panel).to_contain_text("顶面接触 216 mm²")
        mark("download", start)
        assert requests.count("/fence/plan") == 3 and requests.count("/fence/generate") == 1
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
