"""Read-only changeover comparison after the original two-station decision has been saved."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server.api import create_app

from . import duty_cases as cases
from .check_reach import samples
from .export_cases import HEADERS
from .make_shaft import generate
from .reach_cases import compare

# Same as D except the high end of L2 moves by -0.5 mm in the local axial coordinate.
EXTRA = [(-36, -15, -3), (-15, -1.75, 0), (-1.75, 2.75, -1), (2.75, 36, 0)]


def run(api, out):
    parts = samples()
    c = parts["C"]
    parts["E"] = generate(32, EXTRA, (102, 36, 75))
    (out / "E.step").write_bytes(parts["E"])
    origin = cases.save(api, c, cases.confirm(cases.plan(api, c)))
    result = {"board": origin, "changes": {}}
    for k in ("D", "E"):
        raw = parts[k]
        newer = cases.plan(api, raw)
        current = []
        for s in origin["stations"]:
            item = s["item"]
            proof = compare(api, item, raw, item["land"])
            r = proof["report"]
            current.append(proof)
            print(
                k,
                item["land"],
                r["outcome"],
                r["limits"]["window"],
                r["limits"]["slack"],
                r["proposal"]["reach"],
                flush=True,
            )
        result["changes"][k] = {"reuse": current, "new": newer}
    assert cases.read(api, origin["ref"]) == origin
    assert len(api.get(cases.URL).json()["items"]) == 1
    assert len(api.get(cases.RECORDS).json()["items"]) == 2
    assert not api.get(cases.jobs.URL).json()["items"]
    cases.emit(out, "comparison.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    location = parser.parse_args().out
    location.mkdir(exist_ok=False, parents=True)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-reuse-probe-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=HEADERS) as client,
    ):
        run(client, location)
