"""Local M12 timing probe. Does not save a project or download to the browser."""

import argparse
import json
import math
import statistics
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:7310"
ROTATE = """async (node) => {
    const canvas=node.querySelector("canvas")
    const gl=canvas.getContext("webgl2")
    const ext=gl && gl.getExtension('WEBGL_debug_renderer_info')
    const renderer=gl ? (ext?gl.getParameter(ext.UNMASKED_RENDERER_WEBGL):"WebGL2") : "Canvas2D"
    const delay=()=>new Promise(resolve=>requestAnimationFrame(()=>resolve(performance.now())))
    const samples=[]
    await delay()
    let before=await delay()
    for(let i=0;i<42;i++){
        node.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowRight",bubbles:true}))
        const now=await delay()
        samples.push(Number((now-before).toFixed(2)))
        before=now
    }
    return {renderer,width:canvas.width,height:canvas.height,dpr:devicePixelRatio,warm:samples.slice(0,6),samples:samples.slice(6)}
}"""


def run(pw, cpu, *, attitude=False):
    browser = pw.chromium.launch(
        args=["--disable-gpu", "--disable-webgl"] if cpu else ["--enable-unsafe-swiftshader"]
    )
    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page.set_default_timeout(90000)
    times = {}

    def mark(key, start):
        times[key] = round(time.perf_counter() - start, 3)

    start = time.perf_counter()
    page.goto(BASE + ("/?cpu" if cpu else "/"))
    link = page.get_by_role("link", name="设计练习")
    link.wait_for()
    mark("ready", start)
    start = time.perf_counter()
    with page.context.expect_page() as event:
        link.click()
    child = event.value
    child.set_default_timeout(90000)
    child.set_viewport_size({"width": 1440, "height": 900})
    expect(child.locator(".pr-key")).to_contain_text("CPU" if cpu else "WebGL", timeout=60000)
    child.get_by_role("button", name="分析委托").wait_for()
    mark("practice", start)
    stats = child.locator(".pr-dock .model-view").evaluate(ROTATE)
    samples = stats["samples"]
    stats.update(
        medianMs=round(statistics.median(samples), 3),
        p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
        over50=sum(d > 50 for d in samples),
    )
    start = time.perf_counter()
    child.get_by_role("button", name="分析委托").click()
    child.get_by_label("当前位置侵入 2 mm", exact=True).wait_for()
    mark("analysis", start)
    start = time.perf_counter()
    with child.expect_response("**/api/practice/check") as checked:
        child.get_by_role("button", name="确认重建并核查 · 孔距 21，工具 13 mm").click()
    result = checked.value.json()
    assert result.get("state") == "pass" and result["choice"]["pitch"] == 21
    child.get_by_role("button", name="下载原生件和 STEP").wait_for()
    child.get_by_label("当前位置净距 1 mm", exact=True).wait_for()
    mark("rebuild", start)
    scene = child.request.get(BASE + "/api/practice").json()["meshes"]
    faces = {k: sum(len(f["indices"]) // 3 for f in obj["faces"]) for k, obj in scene.items()}
    value = {
        "cpu": cpu,
        "chromium": browser.version,
        "seconds": times,
        "assembly": stats,
        "facets": faces,
        "triangles": sum(faces.values()) + faces["driver"] + faces["fastener"],
        "receipt": result["receipt"],
    }
    if attitude:
        start = time.perf_counter()
        run_pose = child.get_by_role("button", name="核查测量姿态")
        run_pose.click()
        child.get_by_role("button", name="载入定位试算").click()
        child.locator(".at-agree input").check()
        mark("setup", start)
        start = time.perf_counter()
        with child.expect_response("**/api/practice/attitude") as response:
            run_pose.click()
        proof = response.value.json()
        assert proof["reasons"] == ["reserve"]
        expect(child.locator(".at-shell h2")).to_have_text("附加余量不足", timeout=30000)
        child.get_by_label("P02 测距 6.235092 mm", exact=True).wait_for()
        mark("verify", start)
        stats = child.locator(".at-shell .model-view").evaluate(ROTATE)
        samples = stats["samples"]
        facets = {
            k: sum(len(f["indices"]) // 3 for f in proof["meshes"][k]["faces"])
            for k in ("carrier", "head", "shaft")
        }
        stats.update(
            medianMs=round(statistics.median(samples), 3),
            p95Ms=sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
            over50=sum(d > 50 for d in samples),
            facets=facets,
            triangles=sum(facets.values()),
            receipt=proof["receipt"],
        )
        value["attitude"] = stats
        child.get_by_role("button", name="复位视图", exact=True).click()
        start = time.perf_counter()
        child.get_by_role("button", name="公称", exact=True).click()
        child.get_by_label("P02 测距 6.283310 mm", exact=True).wait_for()
        mark("nominal", start)
    browser.close()
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--attitude", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        data = [run(pw, cpu, attitude=args.attitude) for cpu in [False, True]]
    if args.attitude:
        assert data[0]["attitude"]["receipt"] == data[1]["attitude"]["receipt"]
    assert data[0]["receipt"] == data[1]["receipt"]
    with args.output.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    for s in data:
        print(
            s["chromium"],
            s["seconds"],
            s["assembly"]["renderer"],
            s["assembly"]["medianMs"],
            s["assembly"]["p95Ms"],
            s["receipt"][:12],
        )


if __name__ == "__main__":
    main()
