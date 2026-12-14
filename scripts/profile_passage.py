"""Measure the synthetic change of the surrounding STEP in the local workbench."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

from .check_passage import ROOT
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
        page.on("request", lambda r: requests.append(r.url) if r.url.endswith("/passage") else None)

        def mark(name, start):
            times[name] = round(perf_counter() - start, 4)

        def button(label):
            return page.get_by_role("button", name=label, exact=True)

        page.goto(BASE + "/?practice=1" + ("&cpu" if cpu else ""))
        button("按性能选方案").click()
        button("接手定位设计").click()
        begin = perf_counter()
        with ZipFile(ROOT / "keep.zip") as z:
            raw = z.read("reopen.json")
        page.get_by_label("选择定位交接记录", exact=True).set_input_files(
            {"name": "reopen.json", "mimeType": "application/json", "buffer": raw}
        )
        page.locator(".rv-shell .at-agree input").check()
        button("复验并接手").click()
        page.locator(".ps-shell").wait_for()
        mark("reopen", begin)
        page.get_by_label("按新边界核对").check()
        page.get_by_label("选择边界 STEP", exact=True).set_input_files(ROOT / "ledge.step")
        button("填直梁位姿").click()
        start = perf_counter()
        button("分析装卸路径").click()
        button("试案 26.3").wait_for()
        button("原版冲突").wait_for()
        mark("preview", start)
        start = perf_counter()
        for name in ("落座", "拔出", "松指", "原版首阻", "试案 26.3", "原宽 27", "试案 26.3"):
            button(name).click()
        button("托翼 26.3 mm").wait_for()
        mark("inspect", start)
        stats = page.locator(".ps-shell .model-view").evaluate(ROTATE)
        assert len(requests) == 1
        page.locator(".ps-shell .at-agree input").check()
        start = perf_counter()
        with page.expect_response("**/api/practice/passage") as reply:
            button("复验工位与装卸").click()
        assert reply.value.ok
        button("下载装卸包").wait_for()
        mark("verify", start)
        with page.expect_download() as dl:
            button("下载装卸包").click()
        with ZipFile(dl.value.path()) as archive:
            report = json.loads(archive.read("passage.json"))
        with ZipFile(ROOT / "resize.zip") as z:
            assert report == json.loads(z.read("passage.json"))
        assert len(requests) == 2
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
