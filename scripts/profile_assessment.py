"""Read the M12 review, pick real positions and verify both variants on loopback only."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

from .check_assessment import DATA
from .profile_practice import BASE, ROTATE


def run(pw, cpu):
    browser = pw.chromium.launch(
        args=["--disable-gpu", "--disable-webgl"] if cpu else ["--enable-unsafe-swiftshader"]
    )
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.set_default_timeout(180000)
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

        def mark(label, started):
            times[label] = round(perf_counter() - started, 4)

        def btn(name):
            return page.get_by_role("button", name=name, exact=True)

        def query(text):
            f = page.get_by_label("查询工位")
            f.fill(text)
            f.press("Enter")

        panel = page.locator(".sr-panel")
        answer = page.locator(".sr-answer")
        start = perf_counter()
        page.goto(BASE + "/?practice=1&review=1" + ("&cpu" if cpu else ""))
        expect(answer).to_contain_text("两种轴件都满足", timeout=60000)
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=30000)
        mark("entry", start)
        page.wait_for_timeout(350)
        start = perf_counter()
        page.mouse.click(406, 361)
        expect(answer.locator("h2")).to_have_text("Ø32 轴件")
        mark("pick", start)
        start = perf_counter()
        query("改它会影响什么？")
        expect(answer).to_contain_text("工件是输入边界")
        mark("followup", start)
        stats = page.locator(".pr-dock .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        assert (stats["renderer"] == "Canvas2D") == cpu and len(samples) == 36
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(v > 50 for v in samples),
        )
        start = perf_counter()
        query("孔距从22改到21有什么影响")
        expect(answer).to_contain_text("126.785")
        mark("impact", start)
        start = perf_counter()
        btn("孔距 21").click()
        expect(page.locator(".pr-strip")).to_contain_text("Y ±10.5")
        mark("switch", start)
        start = perf_counter()
        btn("±32 μm").click()
        expect(panel).to_contain_text("Ø32 轴高超出 0.224 μm")
        mark("tolerance", start)
        assert requests == ["", "/assessment"]
        with page.expect_download() as saved:
            btn("导出评审").click()
        assert saved.value.path().read_bytes() == (DATA / "review.json").read_bytes()
        btn("±30 μm").click()
        btn("孔距 22").click()
        start = perf_counter()
        page.get_by_label("选择工位评审记录").set_input_files(DATA / "review.json")
        expect(panel).to_contain_text("已重开评审条件")
        expect(panel).to_contain_text("Ø32 轴高超出 0.224 μm")
        mark("restore", start)
        # Different pitch per run to cover both released geometry checks.
        pitch = 22 if cpu else 21
        if cpu:
            btn("孔距 22").click()
        start = perf_counter()
        btn("转到装入复验").click()
        accept = btn(f"确认重建并核查 · 孔距 {pitch}，工具 13 mm")
        expect(accept).to_be_visible()
        mark("toPlan", start)
        assert requests == ["", "/assessment", "/assessment", "/plan"]
        start = perf_counter()
        with page.expect_response(
            lambda response: response.url.endswith("/api/practice/check")
        ) as done:
            accept.click()
        expect(page.locator(".pr-proof")).to_contain_text("本次限定核查通过", timeout=170000)
        mark("check", start)
        raw = done.value.json()
        expected = json.loads((DATA / "board.json").read_bytes())["variants"][str(pitch)]["history"]
        assert raw["receipt"] == expected["receipt"]
        start = perf_counter()
        btn("整站评审").click()
        expect(panel).to_contain_text("本次重建与留样一致")
        expect(panel).to_contain_text("Ø32 轴高超出 0.224 μm")
        mark("return", start)
        assert requests == ["", "/assessment", "/assessment", "/plan", "/check", "/assessment"]
        return {
            "chromium": browser.version,
            "seconds": times,
            "requests": requests,
            "pitch": pitch,
            "receipt": raw["receipt"],
            "frames": stats,
        }
    finally:
        browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with sync_playwright() as pw:
        report = [run(pw, cpu) for cpu in (False, True)]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for v in report:
        print(v["pitch"], v["seconds"], v["frames"]["medianMs"], v["frames"]["p95Ms"])


if __name__ == "__main__":
    main()
