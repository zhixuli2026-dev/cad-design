"""Independent numerical checks for the public M12 board, two archives and handover."""

import json
import math
from hashlib import sha256
from zipfile import ZipFile

from .check_practice import DATA as PRIOR
from .check_practice import MEMBERS, SOURCE, TASK, near, require, sample, signed

DATA = PRIOR.parent / "v033"
PREVIEW = "0b14b118f1218e0c166952099d4c5bce664163caeaa2fcaee140f10102eeafa9"
CODES = ("P01", "P02")


def corners(d, angle, root, microns):
    # Direct tangent solution. Height decreases with half-angle and increases with D and root.
    lo = math.radians(angle / 2 - 0.020)
    hi = math.radians(angle / 2 + 0.020)
    low = root - microns / 1000 + (d - 0.1) / (2 * math.sin(hi))
    high = root + microns / 1000 + (d + 0.1) / (2 * math.sin(lo))
    return {
        "zMin": low,
        "zMax": high,
        "xMin": (d - 0.1) * math.cos(hi) / 2,
        "xMax": (d + 0.1) * math.cos(lo) / 2,
        "margin": min(60.1 - high, low - 59.9),
    }


def options(d, microns):
    # Scan the entire allowed grid independently of the application's search window.
    good = set()
    for a in (90, 100, 110, 120):
        e = corners(d, a, 0, microns)
        if e["xMin"] < 5.50 or e["xMax"] > 12.00:
            continue
        for i in range(3600, 5001):
            if e["zMin"] + i / 100 >= 59.90 and e["zMax"] + i / 100 <= 60.10:
                good.add((a, i))
    return good


def verify_section(study, microns):
    require(study["affected"] == (["32"] if microns == 32 else []), "affected")
    common = {90, 100, 110, 120}
    for d, h in [(20, 47.79), (32, 40.47)]:
        good = options(d, microns)
        common &= {a for a, _ in good}
        for key in ("current", "proposal"):
            a, z = (120, 41.52) if key == "proposal" and microns == 32 and d == 32 else (110, h)
            row = study[key][str(d)]
            require((row["d"], row["angle"], row["height"]) == (d, a, z), "section configuration")
            v = corners(d, a, z, microns)
            for k, x in v.items():
                require(abs(row[k] - x) < 1e-10, "section " + k)
            passed = (a, round(z * 100)) in good
            require(
                row["ok"] is passed and row["reason"] == ("截面满足" if passed else "轴高超限"),
                "height decision",
            )
            for prefix, sign in [("lowCase", -1), ("highCase", 1)]:
                case = row[prefix]
                near(case["root"], z + sign * microns / 1000)
                near(case["diameter"], d + sign * 0.1)
                near(case["beta"], a / 2 - sign * 0.02)
                near(case["x"], v["xMin" if sign < 0 else "xMax"])
                near(case["z"], v["zMin" if sign < 0 else "zMax"])
    require(study["common"] == [str(a) for a in sorted(common)], "angles")


def archive(folder, pitch):
    with ZipFile(folder / f"M12-{pitch}.zip") as z:
        require(len(z.namelist()) == len(MEMBERS) and set(z.namelist()) == MEMBERS, "members")
        files = {name: z.read(name) for name in z.namelist()}
    expected = json.loads(files.pop("manifest.json"))
    require({k: sha256(v).hexdigest() for k, v in files.items()} == expected, "archive bytes")
    require(files["task.json"] == (TASK / "task.json").read_bytes(), "station input")
    raw = files["review.json"]
    require(raw == (TASK.parent / f"studies/M12-{pitch}.json").read_bytes(), "published evidence")
    report = json.loads(raw)
    require(len(list(sample(str(pitch), report, authority="light"))) == 58, "positions")
    require(report["instruction"] == "允许换短工具，尽量减料", "commission")
    return report, sha256(raw).hexdigest()


def verify_row(row, report, sha):
    require(row["choice"] == report["choice"], "choice")
    h = row["history"]
    require(
        h["state"] == "reference" and h["sha256"] == sha and h["receipt"] == report["receipt"],
        "reference",
    )
    p = report["proof"]
    require(h["origins"] == [pos["origin"] for pos in p["positions"]], "placement")
    require(h["pending"] == report["pending"], "open items")
    near(h["contact"], p["contact"])
    near(h["protected"], p["protected"])
    near(h["volume"], p["plateVolume"])
    near(h["room"], 1.0)
    for i, code in enumerate(CODES):
        r = h["rays"][code]
        require(
            r["condition"] == ("bearing", "seat")[i]
            and r["source"] == ("检测方案 Q08", "检测方案 Q09")[i],
            "ray source",
        )
        # Four fixed poses. Select the lower margin (not the smaller range).
        rows = [c["rays"][i] for c in report["chain"]["cases"]]
        near(r["distance"], min(rows, key=lambda x: x["margin"])["distance"])
        near(r["margin"], min(t["margin"] for t in rows))


def verify_ticket(ticket, p, m, reports):
    raw = json.loads(ticket)
    record, _ = reports[p]
    observed = raw.pop("checksum")
    require(signed(raw) == observed, "handover digest")
    expected = {
        "format": "cad-design/station-review-1",
        "basis": "blueprint24/M12-1",
        "source": SOURCE,
        "station": "A",
        "pitch": p,
        "driver": 13,
        "microns": m,
        "geometryDiameter": 32,
        "sectionOnly": [20, 32],
        "marginsMicrons": {
            str(d): round(corners(d, 110, h, m)["margin"] * 1000, 6)
            for d, h in ((20, 47.79), (32, 40.47))
        },
        "preview": PREVIEW,
        "layout": record["choice"]["digest"],
        "history": record["receipt"],
        "compared": {str(k): v[1] for k, v in reports.items()},
    }
    require(raw == expected, "handover scope")


def audit(folder=DATA):
    board = json.loads((folder / "board.json").read_bytes())
    require(
        board["initial"] is None
        and board["basis"] == "blueprint24/M12-1"
        and board["source"] == SOURCE
        and board["preview"] == PREVIEW,
        "basis",
    )
    require(
        set(board["variants"]) == {"22", "21"} and set(board["sections"]) == {"30", "32"},
        "review space",
    )
    require(set(board["tickets"]) == {"22-30", "22-32", "21-30", "21-32"}, "ticket set")
    for m in (30, 32):
        verify_section(board["sections"][str(m)], m)
    reports = {p: archive(folder, p) for p in (22, 21)}
    for p, pair in reports.items():
        verify_row(board["variants"][str(p)], *pair)
        for m in (30, 32):
            verify_ticket(board["tickets"][f"{p}-{m}"], p, m, reports)
    require(
        (folder / "review.json").read_bytes() == board["tickets"]["21-32"].encode(),
        "browser handover",
    )
    return [reports[p][0]["receipt"][:12] for p in (22, 21)]


if __name__ == "__main__":
    print(
        "M12",
        *audit(),
        "two sources, 116 insertion checks, four section studies, four tickets and one browser download",
    )
