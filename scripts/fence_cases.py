"""Collect end-fence alternatives and native round trips for the public M12 samples only."""

import argparse
import base64
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from server import fence, fence_model, practice, shaft
from server import fence_plan as fp
from server.engine import digest, encoded

BASE = {"part": 400, "mount": 100, "cut": 100, "repeat": 100, "beam": 50, "common": 200}


def collect():
    rows = []
    for d in (20, 32):
        for label, goal in [("groove", 0), ("revision", 1), ("shoulder", 1), ("narrow", 1)]:
            raw = shaft.example(d, label)
            form = shaft.Read(source=practice.SOURCE, sha256=digest(raw), diameter=d)
            entry = shaft.inspect(form, raw)
            part = entry["part"]
            for right in (False, True):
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
                    target=part["lands"][goal]["key"],
                    datumKey=end["key"],
                )
                query = fp.Ask(
                    trial=trial,
                    checksum=shaft.evaluate(trial)["checksum"],
                    access="both",
                    reach=None,
                    budget=BASE,
                    end=None,
                )
                default = fp.solve(query)[0]
                rows.append(default)
                if label == "narrow":
                    continue
                opt = default["options"][default["selected"]]
                for e in [*opt["limits"], opt["limits"][1] + 0.01]:
                    rows.append(fp.solve(query.model_copy(update={"reach": e}))[0])
                if label == "groove":
                    for e in [13.5 if right else 10.5, 16 if right else 8]:
                        rows.append(fp.solve(query.model_copy(update={"reach": e}))[0])
                    for key, value in [("common", 1000), ("repeat", 0), ("mount", 300)]:
                        budget = fp.Budget(**(BASE | {key: value}))
                        rows.append(fp.solve(query.model_copy(update={"budget": budget}))[0])
                    rows.append(fp.solve(query.model_copy(update={"access": "none"}))[0])
    return rows


def assembly(report, out):
    query = fp.Ask.model_validate(report["request"])
    data = fence.generate(fp.Generate(request=query, expected=digest(encoded(report))))
    raw = base64.b64decode(data["archive"])
    assert digest(raw) == data["sha256"]
    with out.open("xb") as f:
        f.write(raw)
    return raw


def members(raw):
    def stable(v):
        if isinstance(v, list):
            return [stable(k) for k in v]
        if isinstance(v, dict):
            return {k: stable(x) for k, x in v.items() if k != "ms"}
        return v

    with ZipFile(BytesIO(raw)) as z:
        return {
            n: digest(encoded(stable(json.loads(z.read(n)))) if n.endswith(".json") else z.read(n))
            for n in z.namelist()
        }


def round_trip(reach):
    # A fresh server-built native, never a file provided on the command line.
    rows = []
    native, step = fence_model.build(reach)
    for i, current in enumerate((reach, round(reach + 0.25, 6), reach)):
        if i:
            native, step = fence_model.edit(native, current)
        rows.append(
            {
                "reach": current,
                "step": digest(step),
                "native": digest(native),
                "normalized": members(native),
            }
        )
    assert rows[0]["step"] == rows[2]["step"] != rows[1]["step"]
    assert rows[0]["normalized"]["document.json"] != rows[1]["normalized"]["document.json"]
    return rows


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    rows = collect()
    (args.out / "cases.json").write_bytes(encoded(rows) + b"\n")
    print(len(rows), "cases", flush=True)
    trips = {}
    for d in (20, 32):
        for side in (0, 1):
            t = next(
                r
                for r in rows
                if r["request"]["trial"]["diameter"] == d
                and r["selected"] == side
                and not r["issues"]
            )
            name = f"fence-{d}-" + ("right" if side else "left")
            archive = assembly(t, args.out / (name + ".zip"))
            if d == 32:
                trips[name] = round_trip(t["reach"])
            print(name, t["reach"], digest(archive), flush=True)
    (args.out / "round-trip.json").write_bytes(encoded(trips) + b"\n")


if __name__ == "__main__":
    main()
