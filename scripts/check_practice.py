"""Recompute the fixed M12 task from the public samples. Standard library only."""

import argparse
import csv
import json
import math
import sys
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "docs/evidence/data/v023"
TASK = REPO / "server/lessons"
SOURCE = "1cfd60d38e6b757c2ca15b7a5ee11d16dca3d6e7727cf4724286b1c02172db7f"
MEMBERS = {
    "base.sc",
    "carrier.sc",
    "carrier.step",
    "base.step",
    "F2.step",
    "task.json",
    "review.json",
    "carrier-seed.json",
    "base-seed.json",
    "manifest.json",
}
ARCHIVES = {
    "practice-v023.zip": ("21", "fe96d54abae3a33ffab6d48d7fe10c7f8ec64fcedda1aa53580a9002cd0f3c34"),
    "practice-web.zip": ("20", "598716199cc27c73c81aef2d45da22608b1300d637dfb91d2ef66cad6bb6b0df"),
}
FIELDS = (
    "case",
    "y_mm",
    "feed_mm",
    "driver_mm",
    "pitch_mm",
    "span_mm",
    "tool_end_z_mm",
    "signed_gap_mm",
    "fit_mm",
    "turn_deg",
    "saved_mm3",
    "p01_min_mm",
    "p02_min_mm",
    "state",
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def near(value, expected):
    require(math.isclose(value, expected, rel_tol=0, abs_tol=1e-6), "numeric mismatch")


def signed(data):
    raw = json.dumps(
        data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()
    return sha256(raw).hexdigest()


def sample(key, data, *, authority=None):
    p, length = (22, 16) if key == "original" else (int(key), 13)
    require(signed({k: v for k, v in data.items() if k != "receipt"}) == data["receipt"], "receipt")
    require(data["format"] == "cad-design/practice-M12-1" and data["source"] == SOURCE, "task")
    require(data["mode"] == (authority or ("tool" if key == "22" else "light")), "authority")
    layout, proof = data["layout"], data["proof"]
    choice = data["choice"]
    span = {19: 24, 20: 26, 21: 26, 22: 28}[p]
    # Work from the exercise drawing. Spacing is between axes, not outer edges.
    fit = (2.78 - 2.41) / 2 - 0.10 - 2 * 0.02
    angle = 360 / math.pi * math.asin(((2.82 - 2.39) / 2 + 0.04) / p)
    saving = (28 - span) * (46 * 5.75 + 2.7 * 5.75)
    floor = 20 - 30
    tip = 20 - 13 - 1 - 2 - length
    blocked = tip - floor < 0.5
    state = "fail" if blocked else "review" if angle > 1.5 else "pass"
    require(data["state"] == state and not layout["blocked"], "conclusion")
    require(data["failed"] == (["depth", "floor"] if blocked else []), "physical failure")
    require(data["unproven"] == (["turn"] if angle > 1.5 else []), "turn limit")
    require(
        {"metrology", "driverAvailability", "strength", "threads", "torque"}
        <= set(data["pending"]),
        "scope",
    )
    for row in [choice, layout]:
        require(
            (row["pitch"], row["span"], row.get("driver", 16), row["axis"])
            == (p, span, length, 34),
            "layout",
        )
        near(row["room"], tip - floor)
        near(row["fit"], fit)
        near(row["play"], angle)
    near(choice["saved"], saving)
    near(data["saved"], saving)
    near(proof["plateVolume"], span * 5.75 * 48.7 - math.pi * (5.75 * 2.5**2 + 2 * 4))
    near(proof["baseVolume"], 72.65 * 48 * 10 - 2 * math.pi * 1.4**2 * 10)
    near(proof["protected"], (36.65 - 34 + 2.7) * 16)
    near(proof["contact"], span * 5.35 - 2 * math.pi * 1.4**2)
    require(proof["plate"] == [-1, 0, 0, 39.75, 0, -1, 0, -span / 2, 0, 0, 1, 30], "mount frame")
    require(proof["base"] == [1, 0, 0, -36, 0, 1, 0, -24, 0, 0, 1, 20], "base frame")
    require([r["code"] for r in proof["rays"]] == ["P01", "P02"], "assigned points")
    require(all(r["status"] == "clear" and r["gap"] > 0 for r in proof["rays"]), "sight")
    for source, count in ((proof, 14), (data["chain"], 12)):
        cert = source["certificates"]
        require(
            len(cert) == count
            and all(v["safe"] and v["lower"] >= v["required"] for v in cert.values()),
            "envelopes",
        )

    cases = data["chain"]["cases"]
    require(
        [c["name"] for c in cases] == ["nominal", "seat", "bearing", "outside"], "stack corners"
    )
    near(min(c["width"] for c in cases), 5.10)
    near(min(c["bounds"][0] for c in cases) - 30, 1.1)
    near(max(c["bounds"][3] for c in cases), 39.90)
    margins = [[], []]
    for case, u in zip(cases, (0, -0.1, 0.1, 0.1), strict=True):
        for i, (ray, (lo, hi)) in enumerate(zip(case["rays"], [(3, 7), (6, 10)], strict=True)):
            require(ray["code"] == "P0" + str(i + 1) and ray["status"] == "pass", "reading")
            distance = 22 + u - math.sqrt(16**2 - (63 - 60.002393420183296) ** 2)
            near(ray["distance"], distance)
            near(ray["origin"][1], 2 * i)
            margin = min(distance - lo, hi - distance)
            near(ray["margin"], margin)
            margins[i].append(margin)
    require(
        len(proof["positions"]) == 2
        and len(proof["through"]) == 2
        and len(proof["blindAndHead"]) == 3,
        "pair",
    )
    for index, y in enumerate((-p / 2, p / 2)):
        pos = proof["positions"][index]
        require(pos["origin"] == [34, y, 20], "seat origin")
        for bounds, r, z, z1 in (
            (proof["through"][index], 1.4, 20, 30),
            (proof["blindAndHead"][index + 1], 1, 30, 34),
        ):
            for actual, wanted in zip(bounds, [34 - r, y - r, z, 34 + r, y + r, z1], strict=True):
                near(actual, wanted)
        require(pos["floor"]["status"] == ("interference" if blocked else "separate"), "floor")
        near(pos["floor"]["exactGap"], max(0, tip - floor))
        near(pos["floor"]["volume"], math.pi * (2.5 + 0.10 + 0.02) ** 2 if blocked else 0)
        for tick in range(29):
            feed = tick / 2
            yield (
                key,
                y,
                feed,
                length,
                p,
                span,
                tip + feed,
                tip + feed - floor,
                round(fit, 6),
                round(angle, 9),
                round(saving, 6),
                *(round(min(v), 9) for v in margins),
                state,
            )


def audit(folder=DATA):
    files = {p.name: sha256(p.read_bytes()).hexdigest() for p in TASK.glob("*") if p.is_file()}
    require(signed(files) == SOURCE, "source or geometry changed")
    batch = json.loads((folder / "practice-cases.json").read_bytes())
    cases = batch["cases"]
    require(set(cases) == {"original", "22", "21", "20", "19"}, "cases")
    plan = batch["plan"]
    require(plan["source"] == SOURCE and plan["mode"] == "light", "scope")
    require(signed({k: v for k, v in plan.items() if k != "preview"}) == plan["preview"], "preview")
    require(len(plan["rows"]) == 8 and plan["suggested"] == cases["21"]["choice"], "proposal")
    for key in ("original", "22", "21", "20", "19"):
        require(cases[key]["choice"] in plan["rows"], "preview differs")
        yield from sample(key, cases[key])
    for name, (key, checksum) in ARCHIVES.items():
        raw = (folder / name).read_bytes()
        require(sha256(raw).hexdigest() == checksum, "unrecognized archive")
        with ZipFile(BytesIO(raw)) as z:
            require(
                set(z.namelist()) == MEMBERS and len(z.namelist()) == len(MEMBERS),
                "archive members",
            )
            require(
                json.loads(z.read("manifest.json"))
                == {k: sha256(z.read(k)).hexdigest() for k in MEMBERS - {"manifest.json"}},
                "manifest",
            )
            require(z.read("task.json") == (TASK / "task.json").read_bytes(), "file provenance")
            require(json.loads(z.read("review.json")) == cases[key], "proof differs from live case")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DATA)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    rows = [FIELDS, *audit(args.folder)]
    if args.output:
        with args.output.open("x", encoding="ascii", newline="") as f:
            csv.writer(f).writerows(rows)
    else:
        csv.writer(sys.stdout, lineterminator="\n").writerows(rows)


if __name__ == "__main__":
    main()
