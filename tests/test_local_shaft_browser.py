"""Real Chromium handover and out-of-order local files on temporary storage."""

import json
import os
from hashlib import sha256
from time import perf_counter

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts.local_shaft_cases import make_inputs
from scripts.profile_local_shaft import run
from scripts.workpiece_cases import URL, baseline, emit


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_local_journey(workbench):
    page, base, shots, _, _, _ = workbench

    def state():
        return [
            page.request.get(base + "/api/projects/" + s).json()
            for s in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    before = state()
    trace = run(page.context.browser, base, shots, False)
    assert state() == before
    assert trace["derived"]["revision"] == 3 and trace["original"]["revision"] == 2
    emit(shots, "journal.json", trace)


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_slow_old_response_cannot_replace_current_file(workbench):
    import httpx

    page, base, shots, btn, snap, _ = workbench
    with httpx.Client(
        base_url=base, headers={"X-Cad-Intent": "local-workbench"}, timeout=120, trust_env=False
    ) as web:
        start = baseline(web)
    parts = make_inputs()

    def sha(key):
        return sha256(parts[key]).hexdigest()

    page.goto(base + "/?practice=1&records=" + start["ref"]["id"])
    expect(btn("评估工件换版")).to_be_enabled(timeout=90000)
    btn("评估工件换版").click()
    expect(btn("选择新版 L4")).to_be_enabled(timeout=90000)
    # Delay the first complete response even if AbortController has already cancelled it.
    page.evaluate("""()=>{
      const oldFetch=window.fetch
      let first=true
      window.fetch=async (url,options)=>{
        if(!url.endsWith('/records/files/compare')) return oldFetch(url,options)
        if(!first) {
          window.secondBlob=options.body
          return oldFetch(url,options)
        }
        first=false
        const result=await oldFetch(url,{...options,signal:undefined})
        await new Promise(ok=>window.releaseReply=ok)
        window.slowReturned=true
        return result
      }
    }""")

    def load(key):
        page.locator('input[type="file"]').set_input_files(
            {"name": "station.step", "mimeType": "application/octet-stream", "buffer": parts[key]}
        )

    page.set_default_timeout(90000)
    load("B")
    page.wait_for_function("()=>!!window.releaseReply")
    with page.expect_request("**/records/files/compare") as hit:
        begin = perf_counter()
        load("A")
    sent = perf_counter()
    request = hit.value
    # Chromium does not expose Blob upload bytes on Request.post_data_buffer.
    sent_bytes = page.evaluate(
        "async()=>Array.from(new Uint8Array(await window.secondBlob.arrayBuffer()))"
    )
    assert bytes(sent_bytes) == parts["A"]
    meta = json.loads(request.headers["x-cad-placement"])
    assert meta["sha256"] == sha("A") and "station.step" not in request.headers["x-cad-placement"]
    expect(btn("选择新版 L4")).to_be_enabled(timeout=90000)
    shown = perf_counter()
    expect(page.locator(".wc-local")).to_contain_text(sha("A")[:12])
    page.evaluate("()=>window.releaseReply()")
    page.wait_for_function("()=>window.slowReturned")
    page.evaluate(
        "()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok(1))))"
    )
    expect(page.locator(".wc-local")).to_contain_text(sha("A")[:12])
    assert not page.get_by_role("alert").count()
    with page.expect_download() as draft:
        btn("评估记录").click()
    draft.value.save_as(shots / "delayed.json")
    data = json.loads((shots / "delayed.json").read_bytes())
    assert data["report"]["new"]["sha256"] == sha("A")
    assert data["report"]["current"]["target"] is None
    snap("delayed")
    btn("不采纳").click()
    expect(btn("评估工件换版")).to_be_enabled(timeout=60000)
    assert len(page.request.get(base + URL).json()["items"]) == 2
    emit(
        shots,
        "phases.json",
        {
            "selectUntilRequest": round(sent - begin, 4),
            "requestUntilVisible": round(shown - sent, 4),
            "deferred": sha("B"),
            "selected": sha("A"),
            "report": data["fingerprint"],
        },
    )
