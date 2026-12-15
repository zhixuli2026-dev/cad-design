"""Recompute both notices from immutable input and compare all package entries without live services."""

import json

from server import metrology as m
from server import metrology_source as source
from server import takeover_impact as i
from server import takeover_records as rec

from .check_takeover import ROOT, sha, unpack


def rebuild(root=ROOT):
    folder = root / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    rec1 = j["first"]
    primary = unpack((folder / "root.zip").read_bytes(), j["root"]["sha256"])["source.zip"]
    files = unpack(primary, rec1["sha256"])
    original = files["holding.zip"]
    src = source.extract(original, j["parent"], j["mount"], j["mechanical"], j["review"])
    basis = m.compute(m.Save.model_validate(rec1["form"]).spec, src)
    assert basis == j["initial"]["data"]["preview"] == json.loads(files["metrology.json"])["proof"]
    results = []
    for k in ("root", "line"):
        target = j[k]
        form = i.Save.model_validate(target["form"])
        reply = i.understand(form.query, basis, src)
        assert reply == j["cases"][k] and reply["analysis"]["fingerprint"] == form.expected
        sealed = unpack((folder / (k + ".zip")).read_bytes(), target["sha256"])
        fresh = rec.package(form, reply, primary, rec1)
        assert unpack(fresh, sha(fresh)) == sealed
        r = reply["analysis"]["report"]
        results.append(
            {
                "kind": k,
                "fingerprint": form.expected,
                "payload": sha(sealed["impact.json"]),
                "affected": r["affected"],
                "covered": r["after"]["report"]["distanceOnly"],
                "cause": r["primary"],
            }
        )
    assert [x["cause"] for x in results] == ["height", "coverage"]
    return {"parent": rec1["sha256"], "editions": results}


if __name__ == "__main__":
    print(json.dumps(rebuild(), indent=2, sort_keys=True))
