"""Replay local removable settings at a fixed viewport, with and without WebGL."""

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
    page.set_default_timeout(160000)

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
        page.locator(".at-agree input").check()
        t = perf_counter()
        with page.expect_response("**/api/practice/performance") as action:
            button("重建并复验").click()
        proof = action.value.json()
        button("设计定位块").click()
        button("载入配作试算").click()
        mark("original", t)
        t = perf_counter()
        button("分析定位方案").click()
        page.get_by_label("间距 20 mm", exact=True).wait_for()
        mark("preview", t)
        checks = page.locator(".lc-shell .at-agree input")
        checks.first.check()
        checks.last.check()
        t = perf_counter()
        with page.expect_response("**/api/practice/locator") as call:
            button("重建并核对定位").click()
        data = call.value.json()
        button("下载定位试算包").wait_for()
        mark("verify", t)
        assert (
            data["state"] == "conditional" and data["plan"]["basis"]["decision"] == proof["sha256"]
        )
        assert data["proof"]["volume"] == 506.4
        t = perf_counter()
        button("抽出").click()
        expect(page.locator(".lc-slide")).to_contain_text("8.0 mm")
        page.evaluate(
            "() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(true))))"
        )
        mark("release", t)
        button("贴合").click()
        page.get_by_label("间距 20 mm", exact=True).wait_for()
        meshes = {**proof["study"]["meshes"], **data["meshes"]}
        stats = page.locator(".pr-dock .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(t > 50 for t in samples),
            triangles=sum(
                len(f["indices"]) // 3
                for k in ("base", "carrier", "setting0", "setting1")
                for f in meshes[k]["faces"]
            ),
        )
        assert (stats["renderer"] == "Canvas2D") == cpu
        return (
            {
                "seconds": seconds,
                "localView": stats,
                "chromium": browser.version,
                "receipt": data["receipt"],
                "sha256": proof["sha256"],
            },
            action.value.request.post_data_json,
            call.value.request.post_data_json,
        )
    finally:
        browser.close()


def profile_steps(parent, request):
    """Time the same synthetic confirmation in a fresh Python process, outside HTTP."""
    from unittest.mock import patch

    from server import locator, locator_plan, performance

    seconds = {}

    def measure(key, fn):
        def call(*args, **kw):
            t = perf_counter()
            result = fn(*args, **kw)
            seconds[key] = round(perf_counter() - t, 4)
            return result

        return call

    performance.study(performance.Exercise.model_validate(parent))
    query = locator_plan.Request.model_validate(request)
    with (
        patch.object(performance, "calculate", measure("original", performance.calculate)),
        patch.object(
            locator.locator_model, "build", measure("native", locator.locator_model.build)
        ),
        patch.object(locator, "inspect_part", measure("check", locator.inspect_part)),
        patch.object(locator, "package", measure("package", locator.package)),
    ):
        result = measure("total", locator.study)(query)
    return result["receipt"], seconds


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with sync_playwright() as pw:
        runs = [run(pw, cpu) for cpu in [False, True]]
    data = [row[0] for row in runs]
    receipt, times = profile_steps(*runs[0][1:])
    assert receipt == data[0]["receipt"]
    print("Offline", times)
    for key in ("receipt", "sha256"):
        assert data[0][key] == data[1][key]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump({"runs": data, "offline": times}, f, indent=2)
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
