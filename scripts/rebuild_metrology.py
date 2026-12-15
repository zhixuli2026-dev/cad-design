"""Regenerate range studies from one saved holding assembly without any project services."""

import json

from server import metrology as model
from server import metrology_plan as planner
from server import metrology_source as source

from .check_metrology import ROOT
from .check_mounting import sha, unpack


def rebuild(root=ROOT):
    folder = root / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    parent = j["parent"]
    original = unpack((folder / "first.zip").read_bytes(), j["first"]["sha256"])["holding.zip"]
    assert sha(original) == parent["sha256"]
    base = source.extract(original, parent, j["mount"], j["mechanical"], j["review"])
    hold = model.Ref.model_validate(parent["ref"])
    start = model.initial(hold, base)
    proof = model.compute(start, base)
    assert proof == j["initial"]
    for trial in j["tests"].values():
        if "intent" in trial:
            p, a = planner.plan(start, base, trial["intent"])
            assert p == trial["proof"] and a == trial["advice"]
    results = []
    for key in ("first", "second", "third"):
        item = j[key]
        form = model.Save.model_validate(item["form"])
        package = unpack((folder / (key + ".zip")).read_bytes(), item["sha256"])
        assert package["holding.zip"] == original
        current = model.compute(form.spec, base)
        assert (
            current["fingerprint"] == form.expected
            and json.loads(package["metrology.json"])["proof"] == current
        )
        rebuilt = unpack_copy(source.package(form, item["revision"], original, current))
        assert rebuilt == package
        results.append(
            {
                "revision": item["revision"],
                "fingerprint": form.expected,
                "csv": sha(package["limits.csv"]),
                "covered": current["report"]["distanceOnly"],
            }
        )
    a, b, c = results
    assert (
        a["fingerprint"] == c["fingerprint"] != b["fingerprint"]
        and a["csv"] == c["csv"] != b["csv"]
    )
    assert [a["covered"], b["covered"], c["covered"]] == [False, True, False]
    return {"parent": parent["sha256"], "editions": results}


def unpack_copy(raw):
    return unpack(raw, sha(raw))


if __name__ == "__main__":
    print(json.dumps(rebuild(), indent=2, sort_keys=True))
