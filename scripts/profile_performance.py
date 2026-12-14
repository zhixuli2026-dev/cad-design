"""Replay a local performance decision at a fixed viewport, with and without WebGL."""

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
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(120000)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    seconds = {}

    def mark(label, begin):
        seconds[label] = round(perf_counter() - begin, 3)

    try:
        t = perf_counter()
        page.goto(BASE + "/?practice=1" + ("&cpu" if cpu else ""))
        button("按性能选方案").click()
        button("载入试算依据").click()
        expect(page.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL")
        mark("open", t)
        t = perf_counter()
        button("分析性能委托").click()
        expect(page.locator(".pf-shell h2")).to_have_text("建议只收紧 X")
        page.get_by_label("P02 测距 6.241092 mm", exact=True).wait_for()
        mark("plan", t)
        t = perf_counter()
        button("查看保持现状").click()
        page.get_by_label("P02 测距 6.235092 mm", exact=True).wait_for()
        mark("compare", t)
        button("查看共同调整").click()
        page.locator(".at-agree input").check()
        t = perf_counter()
        with page.expect_response("**/api/practice/performance") as action:
            button("重建并复验").click()
        proof = action.value.json()
        expect(page.locator(".pf-shell h2")).to_have_text("给定条件下几何可测", timeout=30000)
        page.get_by_label("P02 测距 6.241002 mm", exact=True).wait_for()
        mark("verify", t)
        study = proof["study"]
        assert study["state"] == "pass" and study["control"]["yaw"] == "0.1716"
        stats = page.locator(".pr-dock .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(t > 50 for t in samples),
            triangles=sum(
                len(f["indices"]) // 3
                for k in ("carrier", "head", "shaft")
                for f in study["meshes"][k]["faces"]
            ),
        )
        assert (stats["renderer"] == "Canvas2D") == cpu
        return {
            "seconds": seconds,
            "localView": stats,
            "chromium": browser.version,
            "receipt": study["receipt"],
            "sha256": proof["sha256"],
        }
    finally:
        browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with sync_playwright() as pw:
        data = [run(pw, cpu) for cpu in [False, True]]
    for key in ("receipt", "sha256"):
        assert data[0][key] == data[1][key]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    for entry in data:
        s = entry["localView"]
        print(
            entry["chromium"],
            entry["seconds"],
            s["renderer"],
            s["medianMs"],
            s["p95Ms"],
            s["over50"],
            s["triangles"],
            entry["receipt"][:12],
        )


if __name__ == "__main__":
    main()
