"""Exercise the production workbench with real temporary PostgreSQL and S3."""

import json
import os
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts.profile_records import run


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_record_journey(workbench):
    page, base, shots, _, _, _ = workbench

    def baseline():
        return [
            page.request.get(base + "/api/projects/" + k).json()
            for k in ("bracket", "pair", "support", "support/tasks", "support/incoming/reviews")
        ]

    original = baseline()
    evidence = run(page.context.browser, base, shots, False)
    assert baseline() == original
    versions = page.request.get(base + "/api/practice/records").json()
    assert len(versions["items"]) == 4 and not versions["more"]
    for row in evidence["records"]:
        assert page.request.get(base + "/api/practice/records/" + row["ref"]["id"]).json() == row
    (shots / "journal.json").write_bytes(
        (json.dumps(evidence, ensure_ascii=False, indent=2) + "\n").encode()
    )

    # Find the oldest trial after another engineer saves between page requests.
    url = base + "/api/practice/records"
    first, _, _, branch = evidence["records"]
    cursor = branch["ref"]

    def follow(number):
        nonlocal cursor
        response = page.request.post(
            url,
            headers={"X-Cad-Intent": "local-workbench"},
            data={
                "title": f"装卸复核 {number}",
                "operation": str(uuid4()),
                "mode": "append",
                "base": cursor,
                "reason": "保留原工具，交下一班复核",
                "todo": branch["todo"],
                "view": branch["view"],
                "job": {"request": branch["report"]["request"], "expected": branch["fingerprint"]},
            },
        )
        assert response.ok, response.status
        cursor = response.json()["record"]["ref"]

    for number in range(5, 32):
        follow(number)
    page.goto(base + "/?practice=1&records=")
    choices = page.locator(".rs-choice")
    expect(choices).to_have_count(30)
    expect(choices.first).to_contain_text("装卸复核 31")
    follow(32)
    with page.expect_response(lambda r: r.url.startswith(url + "?before=")) as more:
        page.get_by_role("button", name="载入更早版本").click()
    assert [item["ref"] for item in more.value.json()["items"]] == [first["ref"]]
    expect(choices).to_have_count(31)
    choices.last.click()
    expect(page.locator(".rs-reader")).to_contain_text(first["reason"])
    assert first["ref"]["id"] in page.url
    page.get_by_role("button", name="刷新方案").click()
    expect(choices.first).to_contain_text("装卸复核 32")
    expect(page.locator(".rs-reader")).to_contain_text(first["reason"])
    assert first["ref"]["id"] in page.url
    assert baseline() == original
