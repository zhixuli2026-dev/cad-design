"""Read-only local rendering checks. No frame-rate or physical GPU claims."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def exercise(pw, port):
    browser = pw.chromium.launch(args=["--enable-unsafe-swiftshader"])
    rows = []
    try:
        for path in ("webgl2", "cpu", "no-context", "context-lost"):
            page = browser.new_page(viewport={"width": 1366, "height": 768}, device_scale_factor=1)
            errors = []
            page.on("pageerror", lambda exc, log=errors: log.append(str(exc)))
            if path == "no-context":
                page.add_init_script("""const real=HTMLCanvasElement.prototype.getContext;
                  HTMLCanvasElement.prototype.getContext=function(name,...args){
                    return name==='webgl2'?null:real.call(this,name,...args)
                  }""")
            page.goto(f"http://127.0.0.1:{port}/" + ("?cpu" if path == "cpu" else ""))
            canvas = page.locator(".model-view canvas")
            canvas.wait_for()
            status = page.locator("footer")
            if path in ("webgl2", "context-lost"):
                expect(status).to_contain_text("WebGL 2")
                assert canvas.evaluate("(el)=>!!el.getContext('webgl2')")
            if path == "context-lost":
                canvas.evaluate("""el=>{
                   const ext=el.getContext("webgl2").getExtension("WEBGL_lose_context")
                   if(!ext)throw Error("Cannot simulate loss")
                   ext.loseContext()
                }""")
            if path != "webgl2":
                expect(status).to_contain_text("CPU 显示")
                assert canvas.evaluate("(el)=>!!el.getContext('2d')")
            page.locator(".model-view").press("ArrowLeft")
            expect(page.locator(".view-button")).to_contain_text("自定义视图")
            page.locator(".model-view").press("0")
            expect(page.locator(".view-button")).to_contain_text("轴测视图")
            page.get_by_role("button", name="正对安装面查看").click()
            page.wait_for_timeout(200)
            canvas.click()
            expect(page.locator(".part-heading small")).to_contain_text("安装面")
            pixels = canvas.evaluate("(el)=>[el.width,el.height]")
            size = page.evaluate("() => [innerWidth,innerHeight,devicePixelRatio]")
            if path != "webgl2":
                # A filled opaque sample on the actual center of the mounting surface.
                assert (
                    canvas.evaluate(
                        "(el)=>el.getContext('2d').getImageData(el.width/2,el.height/2,1,1).data[3]"
                    )
                    > 0
                )
            # Read-only query while an actual face is selected.
            page.get_by_label("设计指令", exact=True).fill("查看板厚")
            page.get_by_role("button", name="发送设计指令").click()
            expect(page.locator(".notice")).to_contain_text("均贯通")
            expect(page.get_by_role("button", name="采用修改")).to_have_count(0)
            if errors:
                raise RuntimeError("Unexpected page error")
            rows.append(
                {
                    "case": path,
                    "browser": "Chromium " + browser.version,
                    "viewport": size,
                    "drawingPixels": pixels,
                    "display": page.locator(".foot-left").inner_text().split("\n")[0],
                    "rotateReset": True,
                    "selectAndQueryMount": True,
                    "pageErrors": len(errors),
                }
            )
            page.close()
    finally:
        browser.close()
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=7310)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with sync_playwright() as pw:
        report = exercise(pw, args.port)
    with args.output.open("x", encoding="utf-8") as fp:
        print(json.dumps(report, ensure_ascii=False, indent=2), file=fp)
    print(f"Checked {len(report)} paths")


if __name__ == "__main__":
    main()
