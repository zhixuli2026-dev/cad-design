"""Time the same V0.26 takeover on the local workbench. Only public test inputs."""

import argparse
import json
import math
import statistics
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

from .check_locator import ROOT as OLD
from .profile_practice import BASE, ROTATE


def run(pw, cpu):
    browser = pw.chromium.launch(
        args=["--disable-gpu", "--disable-webgl"] if cpu else ["--enable-unsafe-swiftshader"]
    )
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(180000)
    seconds = {}

    def mark(name, t):
        seconds[name] = round(perf_counter() - t, 4)

    def btn(name):
        return page.get_by_role("button", name=name, exact=True)

    try:
        with ZipFile(OLD / "setting-web.zip") as z:
            files = [
                {"name": k, "mimeType": "application/json", "buffer": z.read(k)}
                for k in ("setting.json", "decision.json")
            ]
        page.goto(BASE + "/?practice=1" + ("&cpu" if cpu else ""))
        btn("按性能选方案").click()
        btn("接手定位设计").click()
        agree = page.locator(".rv-shell .at-agree input")
        begin = perf_counter()
        page.get_by_label("选择定位交接记录", exact=True).set_input_files(files)
        expect(agree).to_be_enabled(timeout=20000)
        mark("read", begin)
        agree.check()
        t = perf_counter()
        btn("复验并接手").click()
        btn("净距 2.0 mm").wait_for()
        mark("open", t)
        btn("净距 2.0 mm").click()
        page.get_by_label("要求来源", exact=True).fill("装配 T13")
        t = perf_counter()
        btn("分析变更影响").click()
        btn("净距 2.6 mm").wait_for()
        mark("preview", t)
        mark("toProposal", begin)
        t = perf_counter()
        btn("原版").click()
        btn("净距 2.0 mm").wait_for()
        btn("建议版").click()
        btn("净距 2.6 mm").wait_for()
        mark("compare", t)
        agree.check()
        t = perf_counter()
        with page.expect_response("**/api/practice/changes") as call:
            btn("重建变更副本").click()
        data = call.value.json()
        btn("下载变更包").wait_for()
        mark("confirm", t)
        mark("total", begin)
        r = data["report"]
        assert r["state"] == "conditional" and r["revision"]["room"] == 2.5
        meshes = {**data["initial"], **r["meshes"]}
        stats = page.locator(".rv-shell .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(s > 50 for s in samples),
            triangles=sum(
                len(f["indices"]) // 3
                for key in ("base", "carrier", "setting0", "setting1")
                for f in meshes[key]["faces"]
            ),
        )
        assert (stats["renderer"] == "Canvas2D") == cpu
        return {
            "chromium": browser.version,
            "seconds": seconds,
            "localView": stats,
            "receipt": r["receipt"],
            "source": data["source"],
        }
    finally:
        browser.close()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args = cli.parse_args()
    with sync_playwright() as pw:
        runs = [run(pw, cpu) for cpu in (False, True)]
    for key in ("receipt", "source"):
        assert runs[0][key] == runs[1][key]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(runs, f, indent=2)
        f.write("\n")
    for row in runs:
        s = row["localView"]
        print(
            row["seconds"],
            s["renderer"],
            s["medianMs"],
            s["p95Ms"],
            s["over50"],
            s["triangles"],
            row["receipt"][:12],
        )


if __name__ == "__main__":
    main()
