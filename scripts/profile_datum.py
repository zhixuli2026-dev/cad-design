"""Measure the V0.30 synthetic datum workbench on localhost in Chromium, without saving a project."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from .check_datum import ROOT
from .profile_practice import BASE, ROTATE


def run(pw, cpu):
    browser = pw.chromium.launch(
        args=["--disable-gpu", "--disable-webgl"] if cpu else ["--enable-unsafe-swiftshader"]
    )
    try:
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        page.set_default_timeout(210000)
        times = {}
        requests = []
        page.on(
            "request",
            lambda r: requests.append(r.url.split("/passage")[-1]) if "/passage" in r.url else None,
        )

        def mark(name, start):
            times[name] = round(perf_counter() - start, 4)

        def button(label):
            return page.get_by_role("button", name=label, exact=True)

        def box(label):
            return page.get_by_label(label, exact=True)

        page.goto(BASE + "/?practice=1" + ("&cpu" if cpu else ""))
        button("按性能选方案").click()
        button("接手定位设计").click()
        begin = perf_counter()
        box("选择定位交接记录").set_input_files(ROOT / "reopen.json")
        page.locator(".rv-shell .at-agree input").check()
        button("复验并接手").click()
        page.locator(".ps-shell").wait_for()
        mark("reopen", begin)
        box("按新边界核对").check()
        box("来件版次").fill("R3")
        for axis, v in zip(("X mm", "Y mm", "Z mm", "RZ °"), ("70", "24", "31", "0"), strict=True):
            box(axis).fill(v)
        box("选择边界 STEP").set_input_files(ROOT / "frame.step")
        start = perf_counter()
        button("按基准定位").click()
        view = page.locator(".dt-shell")
        expect(view).to_contain_text("还剩 6 个自由度", timeout=90000)
        expect(view).to_contain_text("坐标系改变")
        mark("inspect", start)
        for name, side in [("part", "来件基准"), ("base", "基座基准")]:
            node = page.locator(".dt-" + name + " .dt-canvas")
            rect = node.bounding_box()
            begin = perf_counter()
            node.click(position={"x": rect["width"] / 2, "y": rect["height"] / 2 - 16})
            expect(box(side)).not_to_have_value("")
            mark("pick-" + name, begin)
        start = perf_counter()
        button("载入对应基准").click()
        expect(view).to_contain_text("位置已确定", timeout=20000)
        expect(view).to_contain_text("36.2 / 12 / 28")
        mark("solve", start)
        start = perf_counter()
        button("上次确认").click()
        expect(view).to_contain_text("旧局部系")
        button("试摆").click()
        mark("compare", start)
        frames = {}
        for kind in ["part", "assembly"]:
            stats = page.locator(".dt-" + kind + " .dt-canvas").evaluate(ROTATE)
            samples = stats["samples"]
            stats.update(
                medianMs=round(statistics.median(samples), 3),
                p95Ms=sorted(samples)[math.ceil(len(samples) * 0.95) - 1],
                over50=sum(x > 50 for x in samples),
            )
            assert (stats["renderer"] == "Canvas2D") == cpu
            frames[kind] = stats
        assert (
            not requests.count("")
            and requests.count("/datum") == 1
            and requests.count("/solve") == 2
        )
        view.locator(".at-agree input").check()
        button("采用试摆位置").click()
        start = perf_counter()
        button("分析装卸路径").click()
        expect(page.locator(".ps-shell")).to_contain_text("可以保留原宽", timeout=90000)
        mark("preview", start)
        page.locator(".ps-shell .at-agree input").check()
        start = perf_counter()
        button("复验工位与装卸").click()
        button("下载装卸包").wait_for()
        mark("verify", start)
        with page.expect_download() as bundle:
            button("下载装卸包").click()
        with ZipFile(bundle.value.path()) as z:
            report = json.loads(z.read("passage.json"))
        with ZipFile(ROOT / "frame.zip") as z:
            assert report == json.loads(z.read("passage.json"))
        assert requests.count("") == 2
        return {
            "chromium": browser.version,
            "seconds": times,
            "requests": requests,
            "receipt": report["receipt"],
            "frames": frames,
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
        print(r["seconds"], [(name, m["medianMs"], m["p95Ms"]) for name, m in r["frames"].items()])


if __name__ == "__main__":
    main()
