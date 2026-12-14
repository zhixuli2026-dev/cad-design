"""Measure the same two-revision synthetic handoff in the local workbench."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from .check_saddle import ROOT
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
        page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/saddle") else None)

        def mark(name, start):
            times[name] = round(perf_counter() - start, 4)

        def button(label):
            return page.get_by_role("button", name=label, exact=True)

        page.goto(BASE + "/?practice=1" + ("&cpu" if cpu else ""))
        button("按性能选方案").click()
        button("接手定位设计").click()
        begin = perf_counter()
        page.get_by_label("选择定位交接记录", exact=True).set_input_files(ROOT / "change.json")
        page.locator(".rv-shell .at-agree input").check()
        button("复验并接手").click()
        trigger = button("设计可拆托架")
        trigger.wait_for()
        mark("replay", begin)
        start = perf_counter()
        trigger.click()
        button("托底 27 mm").wait_for()
        mark("enter", start)
        page.get_by_label("空间与工艺依据", exact=True).fill("工装 T21")
        permit = page.locator(".sd-shell .at-agree input")
        expect(permit).to_be_enabled()
        start = perf_counter()
        button("试用初版宽度").click()
        expect(page.locator(".sd-shell")).to_contain_text("托翼总宽至少 26.2")
        expect(permit).to_be_disabled()
        mark("edge", start)
        start = perf_counter()
        button("用建议尺寸").click()
        expect(permit).to_be_enabled()
        mark("recover", start)
        count = len(requests)
        start = perf_counter()
        for step in ("交入", "夹持", "靠紧", "紧固", "卸载", "退出", "松指"):
            button(step).click()
            expect(page.locator(".sd-line b")).to_have_text(step)
        mark("motion", start)
        assert count == len(requests)
        permit.check()
        start = perf_counter()
        with page.expect_response("**/api/practice/saddle") as reply:
            button("复验托架与动作").click()
        report = reply.value.json()
        button("下载托架包").wait_for()
        mark("verify", start)
        mark("total", begin)
        with ZipFile(ROOT / "revised.zip") as z:
            assert json.loads(z.read("saddle.json")) == {
                k: v for k, v in report.items() if k not in {"archive", "sha256", "meshes"}
            }
        stats = page.locator(".sd-shell .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(len(samples) * 0.95) - 1],
            over50=sum(x > 50 for x in samples),
        )
        assert (stats["renderer"] == "Canvas2D") == cpu
        return {
            "chromium": browser.version,
            "seconds": times,
            "motionPosts": 0,
            "receipt": report["receipt"],
            "frames": stats,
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
    for r in rows:
        print(r["seconds"], r["frames"]["medianMs"], r["frames"]["p95Ms"])


if __name__ == "__main__":
    main()
