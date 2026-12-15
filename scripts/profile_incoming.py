"""Separate worker, HTTP and DOM times for the existing sleeve contact journey."""

from contextlib import ExitStack
from functools import wraps
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from playwright.sync_api import expect

from server import incoming
from server.support import Supports

from .profile_workpiece import main


def timed(obj, method, target):
    original = getattr(obj, method)

    @wraps(original)
    def call(*args, **kwargs):
        start = perf_counter()
        try:
            return original(*args, **kwargs)
        finally:
            target.append(round((perf_counter() - start) * 1000, 3))

    return patch.object(obj, method, call)


def run(browser, base, out, cpu, *, full=True):
    source = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011/sleeve.step"
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base + "/?support=1")
    link = page.get_by_role("link", name="STEP 评估")
    url = base + "/" + link.get_attribute("href") + ("&cpu" if cpu else "")
    results = []
    for _ in range(3):
        page.goto(url)
        page.get_by_label("外来 STEP").set_input_files(source)
        page.get_by_label("平移X").fill("22")
        page.get_by_label("平移Z").fill("55")
        trigger = page.get_by_role("button", name="检查装卸", exact=True)
        summary = page.locator(".incoming-summary")
        expect(summary).to_have_count(0)
        # Use one page clock for click, request end and the first DOM update.
        trigger.evaluate("""button => {
            performance.clearResourceTimings()
            button.addEventListener('click', () => {
                const click = performance.now()
                const observer = new MutationObserver(() => {
                    const el = document.querySelector('.incoming-summary')
                    if (el?.textContent.includes('存在接触')) {
                        window.contactObservation = {click, dom: performance.now()}
                        observer.disconnect()
                    }
                })
                observer.observe(document.body, {subtree:true, childList:true, characterData:true})
            }, {once:true, capture:true})
        }""")
        service, worker = [], []
        with ExitStack() as stack:
            stack.enter_context(timed(Supports, "inspect_incoming", service))
            stack.enter_context(timed(incoming, "launch", worker))
            trigger.click()
            page.wait_for_function("() => !!window.contactObservation", timeout=60000)
        expect(summary).to_contain_text("存在接触")
        if cpu:
            expect(page.locator(".foot-left")).to_contain_text("CPU 显示")
        assert len(worker) == len(service) == 1 and service[0] >= worker[0] > 0
        data = page.evaluate("""() => {
            const {click, dom} = window.contactObservation
            return performance.getEntriesByName(location.origin+'/api/projects/support/incoming','resource')
                .map(entry => ({clickToDom: dom-click, request: entry.duration,
                    dispatch: entry.startTime-click, responseToDom: dom-entry.responseEnd}))
        }""")
        assert len(data) == 1 and data[0]["request"] > 0
        results.append({**data[0], "service": service[0], "worker": worker[0]})
        print(results[-1], flush=True)
    assert not errors
    page.close()
    return {
        "browser": browser.version,
        "cpu": cpu,
        "placement": {"x": 22, "z": 55},
        "source": sha256(source.read_bytes()).hexdigest(),
        "samplesMs": results,
        "seconds": [round(s["clickToDom"] / 1000, 4) for s in results],
    }


if __name__ == "__main__":
    main(run)
