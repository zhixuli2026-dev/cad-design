"""Check recorded work and reject fabricated progress, stale reports and skipped reads."""

import json

import pytest

from scripts import check_part_progress as c


def test_compare_studies_and_check_counts():
    assert c.audit(c.ROOT) == c.load(c.ROOT / "independent.json")


@pytest.mark.parametrize("seq", ["cold", "warm", "force"])
def test_reject_mixed_progress(seq):
    proof = c.load(c.ROOT / "cpu/journal.json")["checked"]
    path = c.ROOT / "cpu" / (seq + ".json")
    for mutate in [
        lambda r: r.pop(-1),
        lambda r: r[1].update(index=1),
        lambda r: r[1].update(when="after"),
        lambda r: r[2].update(ref=r[1]["ref"]),
        lambda r: r[2].update(evidence=r[1]["evidence"]),
        lambda r: r[3].update(lines=[]),
        lambda r: r[3].update(state="unavailable"),
        lambda r: r[4].update(mode="computed" if seq == "warm" else "retained"),
        lambda r: r[0].update(fresh=seq != "force"),
        lambda r: r[-1]["proof"].update(fingerprint="0" * 64),
    ]:
        rows = c.load(path)
        mutate(rows)
        with pytest.raises((AssertionError, ValueError)):
            c.stream(rows, proof, seq)


@pytest.mark.parametrize("case", c.SCENARIOS)
@pytest.mark.parametrize("key", ["inspect", "read_export", "read_review", "verify", "calculate"])
def test_reject_silent_skips(case, key):
    r = c.load(c.ROOT / "after" / (case + ".json"))
    r["trials"][0][1]["calls"][key].pop()
    with pytest.raises(AssertionError):
        c.validate_trial(r, case, True)


@pytest.mark.parametrize("case", c.SCENARIOS)
def test_missing_evidence_cannot_hide_extra_or_omitted_reads(case):
    r = c.load(c.ROOT / "after" / (case + ".json"))
    counts = r["missing"]["calls"]["read_export"]
    if case == "stem":
        counts.clear()
    else:
        counts.append(0.01)
    with pytest.raises(AssertionError):
        c.validate_trial(r, case, True)


def test_corruption_or_missing_control_cannot_be_marked_complete():
    p = c.ROOT / "after/E.json"
    r = json.loads(p.read_bytes())
    r["trials"][0][4]["states"][0] = "verified"
    with pytest.raises(AssertionError):
        c.validate_trial(r, "E", True)
    r = c.load(p)
    r["trials"][0][3]["receipt"] = "a" * 64
    with pytest.raises(AssertionError):
        c.validate_trial(r, "E", True)
