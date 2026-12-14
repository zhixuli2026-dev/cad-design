"""Check a downloaded M12 trial against the archived STEP inputs, without the web solver."""

import argparse
import hashlib
import json
import math
from itertools import product
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/evidence/data"
ASSETS = ROOT / "server/studies/changeover.json"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def signed(value):
    return sha(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode()
    )


def close(u, v):
    assert math.isclose(u, v, abs_tol=1e-10, rel_tol=0), (u, v)


def first_x(radius, z):
    # Bisect on the front half of the circle, never the far intersection.
    inside, outside = 0, 22
    assert abs(63 - z) < radius
    for _ in range(60):
        mid = (inside + outside) / 2
        if math.hypot(mid, 63 - z) < radius:
            inside = mid
        else:
            outside = mid
    return outside


def cases(d, tolerance):
    h = {20: 47.79, 32: 40.47}[d]
    values = []
    # Centre is offset from the support plane by one radius along its normal.
    for a, b, c, u in product((-1, 0, 1), repeat=4):
        slope = math.tan(math.radians(35 + 0.02 * b))
        radius = d / 2 + 0.05 * a
        z = h + tolerance * c / 1000 + radius * math.hypot(1, slope)
        values.append((22 + 0.1 * u - first_x(radius, z), z))
    return values


def verify_margin(row, low, high, start, end):
    margin = min(low - start, end - high)
    close(row["margin"], margin)
    assert row["state"] == ("inside" if margin > 1e-6 else "outside" if margin < -1e-6 else "edge")
    assert row["side"] == ("near" if low - start < end - high else "far")


def verify(record):
    trial = record["trial"]
    assert set(record) == {"trial", "checksum"}
    assert signed(trial) == record["checksum"]
    assert trial["format"] == "cad-design/M12-window-study-1"
    assert trial["provisional"] is True
    assert not ({"confirmed", "receipt", "accepted", "approve", "released"} & trial.keys())
    c = trial["conditions"]
    assert set(c) == {"pitch", "microns", "diameter", "axial", "source", "screen", "mode", "delta"}
    assert c["pitch"] in (21, 22) and c["microns"] in (30, 32) and c["diameter"] in (20, 32)
    assert c["mode"] in ("extend", "shift") and 0 <= c["delta"] <= 7
    assert c["axial"] in ("unknown", "proxy72") and isinstance(c["screen"], bool)
    assert trial["axisY"] == ([-36, 36] if c["axial"] == "proxy72" else None)
    assert trial["screen"] == ([[18, 1.5, 62], [19, 2.5, 64]] if c["screen"] else None)
    assert trial["geometry"] == sha(ASSETS.read_bytes())
    assert trial["mount"] == 0.1
    with ZipFile(DATA / f"v033/M12-{c['pitch']}.zip") as f:
        job = json.loads(f.read("review.json"))
        assert c["source"] == job["source"] == json.loads(ASSETS.read_bytes())["source"]
        assert job["choice"]["pitch"] == c["pitch"]
        baseline = job["chain"]["cases"]
        assert len(baseline) == 4
        for i, b in enumerate(baseline):
            for j, r in enumerate(b["rays"]):
                assert r["code"] == ("P01", "P02")[j]
                close(r["origin"][0], (22, 21.9, 22.1, 22.1)[i])
                close(r["origin"][1], 2 * j)
                close(r["origin"][2], 63)
    with ZipFile(DATA / "v02/support-v02.zip") as f:
        assert trial["step"] == sha(f.read(f"baseline/{c['diameter']}/design.step"))
    spans = []
    counts = []
    for t, d in ((trial, c["diameter"]), (trial["other"], 32 if c["diameter"] == 20 else 20)):
        cut = t["cut"]
        assert cut["d"] == d and cut["angle"] == 110 and cut["height"] == {20: 47.79, 32: 40.47}[d]
        vals = cases(d, c["microns"])
        counts.append(len(vals))
        nominal, z = vals[len(vals) // 2]
        ds, zs = zip(*vals, strict=True)
        low, high = min(ds), max(ds)
        close(cut["zMin"], min(zs))
        close(cut["zMax"], max(zs))
        reserve = min(min(zs) - 59.9, 60.1 - max(zs))
        close(cut["margin"], reserve)
        assert cut["ok"] == (reserve > 0)
        if t is trial:
            close(trial["centerZ"], z)
            close(trial["radialBound"], 21.9 - (d + 0.1) / 2)
            close(
                trial["lipMax"],
                cut["height"] + c["microns"] / 1000 + 14 * math.tan(math.radians(35.02)),
            )
        assert len(t["rays"]) == 2
        limits = []
        for i, r in enumerate(t["rays"]):
            near, far = 3 + 3 * i, 7 + 3 * i
            assert r["code"] == ("P01", "P02")[i] and r["origin"] == [22, 2 * i, 63]
            assert r["band"] == ([-2, 2], [1, 3])[i]
            assert r["window"] == [near, far]
            close(r["distance"][0], low)
            close(r["distance"][1], high)
            close(r["shiftBounds"][0], high - far)
            close(r["shiftBounds"][1], low - near)
            close(r["trial"][0], near + (c["delta"] if c["mode"] == "shift" else 0))
            close(r["trial"][1], far + c["delta"])
            verify_margin(r["fixed"], low, high, near, far)
            verify_margin(r["coverage"], low, high, *r["trial"])
            limits.append((high - far, low - near))
            if t is trial:
                hit = (
                    "screen" if i == 1 and c["screen"] else "shaft" if trial["axisY"] else "unknown"
                )
                assert r["hit"] == hit
                if hit == "unknown":
                    assert r["point"] is r["length"] is None
                else:
                    length = 3 if hit == "screen" else nominal
                    close(r["length"], length)
                    close(r["point"][0], 22 - length)
                    assert r["point"][1:] == [2 * i, 63]
                if hit == "shaft":
                    verify_margin(r["nominal"], nominal, nominal, near, far)
                else:
                    assert r["nominal"] is None
        assert t["inWindow"] == all(r["coverage"]["state"] == "inside" for r in t["rays"])
        lower = max(l[0] for l in limits)
        upper = min(l[1] for l in limits)
        close(t["lower"], lower)
        close(t["upper"], upper)
        spans.append((lower, upper))
    lo = max(s[0] for s in spans)
    hi = min(s[1] for s in spans)
    close(trial["shiftIntersection"][0], lo)
    close(trial["shiftIntersection"][1], hi)
    assert hi < lo and trial["smallestExtension"] == 5.645 and 5.644 < lo < 5.645 - 1e-6
    return {"checksum": record["checksum"], "placements": sum(counts), "intersection": [lo, hi]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?", default=DATA / "v034/window.json")
    args = parser.parse_args()
    print(verify(json.loads(args.file.read_bytes())))


if __name__ == "__main__":
    main()
