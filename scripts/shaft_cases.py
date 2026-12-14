"""Collect provisional, replayable M12 queries for the eight public synthetic STEP inputs."""

import argparse
from pathlib import Path

from server import practice, shaft
from server.engine import digest, encoded

# (label, zero-based target, datum, offset, overrides)
EXERCISES = [
    ("groove", None, None, 0, {}),
    ("groove", 0, None, 0, {}),
    ("groove", 0, 0, 0, {}),
    ("groove", 0, 0, -0.75, {}),
    ("groove", 0, 0, -1, {}),
    ("groove", 0, 0, 1, {}),
    ("groove", 0, 0, 1.25, {}),
    ("groove", 0, 0, 1.50, {}),
    ("groove", 0, 0, 4.75, {}),
    ("groove", 0, 0, 8, {}),
    ("groove", 1, 0, 0, {}),
    ("groove", 2, -1, -5.5, {"pitch": 21}),
    ("groove", 2, -1, 0, {}),
    ("groove", 0, 0, 4.75, {"microns": 32}),
    ("groove", 0, 0, 0, {"screen": True}),
    ("groove", 0, 0, 4.75, {"delta": 0}),
    ("groove", 0, 0, 4.75, {"mode": "shift", "delta": 6}),
    ("narrow", 1, 0, 0, {}),
    ("revision", 1, 0, 0, {}),
    ("revision", 1, 0, 3, {}),
    ("revision", 3, -1, -3, {}),
    ("shoulder", 1, -1, 0, {}),
    ("shoulder", 1, -1, 0.5, {}),
    ("shoulder", 1, -1, 1, {}),
    ("shoulder", 1, -1, 2, {}),
    ("shoulder", 1, -1, -8, {}),
]


def collect():
    output = []
    for d in (20, 32):
        entries = {}
        for label, i, j, offset, changes in EXERCISES:
            if label not in entries:
                step = shaft.example(d, label)
                req = shaft.Read(source=practice.SOURCE, diameter=d, sha256=digest(step))
                entries[label] = shaft.inspect(req, step)
            entry = entries[label]
            part = entry["part"]
            trial = {
                **{k: entry[k] for k in ("source", "sha256", "diameter", "basis")},
                "target": part["lands"][i]["key"] if i is not None else None,
                "datumKey": part["planes"][j]["key"] if j is not None else None,
                "offset": offset,
                "pitch": 22,
                "microns": 30,
                "screen": False,
                "mode": "extend",
                "delta": 5.645 if d == 20 else 0,
                **changes,
            }
            output.append(shaft.evaluate(shaft.Trial(**trial)))
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    records = collect()
    with args.output.open("xb") as f:
        f.write(encoded(records) + b"\n")
    print("records", len(records), digest(args.output.read_bytes()))
