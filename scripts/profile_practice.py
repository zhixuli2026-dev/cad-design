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


def run(pw, cpu):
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
    browser.close()
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with sync_playwright() as pw:
        data = [run(pw, cpu) for cpu in [False, True]]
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
