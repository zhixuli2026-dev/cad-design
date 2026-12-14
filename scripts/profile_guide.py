"""Measure the V0.31 synthetic guide workbench on localhost in Chromium, without saving a project."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from .check_practice import DATA
from .profile_practice import BASE, ROTATE

ROOT = DATA.parent / "v031"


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
            lambda r: (
                requests.append(r.url.split("/guide")[-1])
                if "/api/practice/guide" in r.url
                else None
            ),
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
        page.locator(".gd-shell").wait_for()
        mark("reopen", begin)
        view = page.locator(".gd-shell")
        start = perf_counter()
        box("选择导向销 STEP").set_input_files(ROOT / "tab.step")
        expect(view).to_contain_text("还剩 6 个自由度", timeout=60000)
        mark("inspect", start)
        start = perf_counter()
        button("载入上次对应").click()
        expect(view).to_contain_text("位姿已确定")
        mark("solve", start)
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
        assert requests == ["/open", "/read", "/solve", "/solve"], requests
        button("采用位置，填写任务").click()
        confirm = view.locator(".at-agree input")
        expect(confirm).not_to_be_checked()
        confirm.check()
        start = perf_counter()
        button("核对导向与抽出").click()
        expect(view).to_contain_text("建议缩短手柄", timeout=60000)
        mark("preview", start)
        start = perf_counter()
        button("试案 4.8 mm").click()
        button("完全抽出").click()
        button("原件受阻段").click()
        expect(view).to_contain_text("全程最小净空 0.2 mm")
        mark("compare", start)
        assert requests.count("") == 1
        confirm.check()
        start = perf_counter()
        button("复验并生成导向包").click()
        button("下载导向包").wait_for()
        mark("verify", start)
        with page.expect_download() as bundle:
            button("下载导向包").click()
        with ZipFile(bundle.value.path()) as z:
            report = json.loads(z.read("guide.json"))
        with ZipFile(ROOT / "web-guide.zip") as z:
            expected = json.loads(z.read("guide.json"))
        assert report["review"] == expected["review"]
        assert report["proof"]["checks"] == expected["proof"]["checks"]
        assert requests.count("") == 2
        return {
            "chromium": browser.version,
            "seconds": times,
            "requests": requests,
            "review": report["review"]["preview"],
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
