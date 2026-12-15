"""Drive both retainer hands, both shafts and limiting cases from fresh public samples."""

import argparse
import base64
from pathlib import Path

from server import fence_plan as fp
from server import practice, retainer, shaft
from server import retainer_plan as rp
from server.engine import digest, encoded
from server.retainer_model import edit, screw

from .fence_cases import members


def job(d=32, right=False, label="groove", target=0, access="both", **patch):
    raw = shaft.example(d, label)
    form = shaft.Read(source=practice.SOURCE, sha256=digest(raw), diameter=d)
    entry = shaft.inspect(form, raw)
    part = entry["part"]
    end = part["planes"][-1 if right else 0]
    trial = shaft.Trial(
        **form.model_dump(),
        basis=entry["basis"],
        pitch=21 if right else 22,
        delta=5.645 if d == 20 else 0,
        mode="extend",
        microns=30,
        offset=0,
        screen=False,
        target=part["lands"][target]["key"],
        datumKey=end["key"],
    )
    query = fp.Ask(
        trial=trial,
        checksum=shaft.evaluate(trial)["checksum"],
        access=access,
        reach=None,
        budget={"part": 400, "mount": 100, "cut": 100, "repeat": 100, "beam": 50, "common": 200},
        end=None,
    )
    parent = fp.Generate(request=query, expected=digest(encoded(fp.solve(query)[0])))
    setup = {
        "thread": True,
        "length": 11,
        "diameter": 13,
        "setback": 12,
        "drop": 33,
        "advance": 3,
        "drive": "separate",
        "spread": 200,
        "relief": 0.6,
    } | patch
    return rp.Ask(parent=parent, setup=setup)


VARIANTS = (
    {},
    {"length": 9.9},
    {"length": 12.7},
    {"length": 9.899},
    {"length": 12.701},
    {"drive": "together"},
    {"drive": "together", "diameter": 11.5},
    {"setback": 10},
    {"setback": 0},
    {"drop": 31.3},
    {"drop": 31.299},
    {"advance": 2.6},
    {"spread": 500},
    {"relief": 1},
    {"relief": 0.95},
    {"thread": False},
    {"diameter": 14},
    {"diameter": 13.762},
    {"diameter": 13.763},
    {"length": 9},
    {"length": 15},
    {"diameter": 12, "drive": "together"},
    {"setback": 11.5},
    {"length": 10, "drop": 30, "spread": 400},
)


def collect():
    cases = []
    for d in (20, 32):
        for right in (False, True):
            req = job(d, right)
            for patch in VARIANTS:
                setup = rp.Setup.model_validate(req.setup.model_dump() | patch)
                record = rp.solve(req.model_copy(update={"setup": setup}))[0]
                cases.append(record)
    return cases


def trip():
    native, step = screw(11)
    results = []
    for i, n in enumerate([11, 11.5, 11]):
        if i:
            native, step = edit(native, n)
        results.append(
            {
                "length": n,
                "native": digest(native),
                "members": members(native),
                "step": digest(step),
            }
        )
    a, b, c = results
    assert (
        a["members"] == c["members"]
        and a["members"]["document.json"] != b["members"]["document.json"]
    )
    assert a["step"] == c["step"] != b["step"]
    return results


def export(folder, name, req, record):
    result = retainer.generate(rp.Generate(request=req, expected=digest(encoded(record))))
    raw = base64.b64decode(result["archive"])
    assert digest(raw) == result["sha256"]
    with (folder / (name + ".zip")).open("xb") as f:
        f.write(raw)
    print(name, digest(raw), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    folder = parser.parse_args().out
    folder.mkdir(exist_ok=False, parents=True)
    data = collect()
    (folder / "cases.json").write_bytes(encoded(data) + b"\n")
    print(len(data), "cases", flush=True)
    for idx, record in enumerate(data):
        if idx % len(VARIANTS) not in (0, 6):
            continue
        c = rp.Ask.model_validate(record["request"])
        label = (
            f"{c.parent.request.trial.diameter}-"
            + ("left" if record["sign"] < 0 else "right")
            + "-"
            + c.setup.drive
        )
        export(folder, label, c, record)
    first = rp.solve(job(drop=30.201))[0]
    assert first["issues"] == ["floor"] and first["limits"]["suggested"] == 9.9
    small = job(drop=30.201, length=first["limits"]["suggested"])
    export(folder, "micron-9.9", small, rp.solve(small)[0])
    (folder / "round-trip.json").write_bytes(encoded(trip()) + b"\n")


if __name__ == "__main__":
    main()
