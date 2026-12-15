"""The production CAD workbench must continue on the adopted workpiece, never a stale selection."""

import os

import pytest
from test_support_browser import workbench as workbench  # noqa: PLC0414

from scripts.profile_workpiece import run
from scripts.workpiece_cases import emit


@pytest.mark.skipif(os.environ.get("CAD_BROWSER_TEST") != "1", reason="Run isolated Chromium")
def test_workpiece_journey(workbench):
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
