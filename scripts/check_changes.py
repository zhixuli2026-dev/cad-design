"""Offline audit for M12 setting changes. Read data only, no kernel or web service."""

import json
import math
from zipfile import ZipFile

from .check_locator import (
    MEMBERS,
    ORIGINALS,
    PENDING,
    check_receipt,
    check_step,
    fingerprint,
    native,
    near,
)
from .check_locator import ROOT as BASE
from .check_practice import require, signed

ROOT = BASE.parent / "v027"
# Independent known demands of the four change orders, in mm.
ORDERS = {
    "keep": ("台肩让位至少 1.8 mm", 1.8, 0.006, 6, 20, "keep"),
    "reshape": ("台肩让位至少 2.5 mm", 2.5, 0.006, 5.4, 20, "reshape"),
    "move": ("配作残差改为 0.0215 mm", 0, 0.0215, 6, 20.2, "move"),
    "next": ("配作残差改为 0.0215 mm", 2.5, 0.0215, 5.4, 21, "move"),
}


def read(stream, legacy=False):
    names = MEMBERS if legacy else MEMBERS | {"change.json"}
    with ZipFile(stream) as z:
        require(set(z.namelist()) == names and len(z.namelist()) == len(names), "file set")
        files = {n: z.read(n) for n in names}
    manifest = json.loads(files.pop("manifest.json"))
    require(manifest == {k: fingerprint(v) for k, v in files.items()}, "member digest")
    return files


def profile(files):
    return {
        key: {
            "document": signed(native(files[key + ".sc"])),
            "step": fingerprint(files[key + ".step"]),
        }
        for key in ("base", "carrier", "block")
    }


def first(source):
    j = json.loads(source["decision.json"])
    p = json.loads(source["setting.json"])
    require(
        fingerprint(source["decision.json"]) == p["plan"]["basis"]["decision"]
        and j["held"]["state"] == "pass",
        "decision",
    )
    check_receipt(p)
    return {
        "format": "cad-design/change-1",
        "origin": "practice",
        "scope": j["scope"],
        "decision": {
            "expected": signed(j),
            "brief": j["brief"],
            "choice": j["choice"],
            "preview": j["preview"],
        },
        "setup": p["plan"]["setup"],
        "first": signed(p),
        "updates": [],
    }


def limits(p, s, transfer):
    e = transfer + 0.005 + 0.004 + 0.003
    near(p["budget"], e)

    def interval(t, w):
        slope = 2 * w / (t - 4.2)
        return w + 5.75 * (math.hypot(1, slope) - 1), math.degrees(math.atan(slope))

    def ok(t, w):
        x, yaw = interval(t, w)
        return x <= 0.034 and yaw <= 0.24

    x, angle = interval(s, e)
    res = p["bound"]
    near(res["x"], x)
    near(res["yaw"], angle)
    near(res["effective"], s - 4.2)
    require(res["ok"] is True and ok(s, e), "service limits")
    require(ok(s, p["capacity"]) and not ok(s, p["capacity"] + 0.0001), "capacity grid")
    required = next(i / 10 for i in range(80, 228) if ok(i / 10, e))
    require(p["minSpacing"] == required <= s <= p["maxSpacing"] == 22.7, "spacing grid")
    return required


def geometry(r, h, s):
    q, t = r["proof"], r["transforms"]
    near(q["volume"], 4 * (9.1 * h + 4 * (12 - h) + 6 * 8))
    require(
        q["bounds"] == [0, -4, 0, 9.1, 0, 20] and q["count"] == len(q["placements"]) == 2,
        "two instances",
    )
    near(q["between"]["lower"], s - 4.2)
    require(q["between"]["safe"] is True, "between")
    require(set(q["channels"]) == {"P01", "P02"}, "points")
    for sight in q["channels"].values():
        require(set(sight) == {"setting0", "setting1"}, "checks per point")
        for k, item in sight.items():
            require(
                item["id"] == k
                and item["status"] == "clear"
                and item["safe"] is True
                and item["lower"] > 0,
                "sight",
            )
            near(item["gap"] - item["movement"], item["lower"])
    for i, row in enumerate(q["placements"]):
        y = (2 * i - 1) * s / 2
        require(row["origin"] == r["plan"]["origins"][i] == [36.65, y + 2, 22], "origin")
        require(t[f"setting{i}"] == [1, 0, 0, 36.65, 0, 1, 0, y + 2, 0, 0, 1, 22], "transform")
        for actual, target in zip(
            row["envelope"], [36.35, y - 2.1, 21.9, 54.05, y + 2.1, 42.1], strict=True
        ):
            near(actual, target)
        need = {"shaft", "leg-0", "seat", "neighbor"}
        require(
            set(row["checks"]) == need | {"head", "shank0", "shank1", "driver0", "driver1"},
            "obstacles",
        )
        for key, x in row["checks"].items():
            require(
                x["safe"] is True
                and x["status"] == "separate"
                and x["lower"] >= x["required"] == int(key in need)
                and x["lower"] > 1e-6,
                "clearance",
            )
        for key in ("base", "carrier"):
            c = row["contacts"][key]
            base = key == "base"
            near(c["area"], 4 * h if base else 32)
            require(
                c["seat"]["status"] == "contact" and c["released"]["status"] == "separate",
                "seating",
            )
            near(c["released"]["exactGap"], 8 if base else math.hypot(4.9, 8 - h))
            expected = (
                ["contact", "separate", "separate"] if base else ["separate", "separate", "contact"]
            )
            require(
                [leg["status"] for leg in c["path"]] == expected
                and all(leg["volume"] == 0 for leg in c["path"]),
                "sweep",
            )
            if not base:
                near(c["path"][0]["exactGap"], 8 - h)
                near(r["revision"]["gaps"][i], 8 - h)


def verify(name, files, parent, base):
    demand, gap, transfer, h, s, outcome = ORDERS[name]
    old = json.loads(parent["setting.json"])
    r = json.loads(files["setting.json"])
    p = r["plan"]
    check_receipt(r)
    check_receipt(p, "preview")
    require(
        r["state"] == "conditional"
        and not r["issues"]
        and not p["blocks"]
        and not p["issues"]
        and r["preload"] is r["confirmed"] is r["trial"] is True
        and r["pending"] == PENDING,
        "limits of trial",
    )
    ticket = json.loads(files["change.json"])
    require(
        signed(ticket) == fingerprint(files["change.json"])
        and signed(r) == fingerprint(files["setting.json"]),
        "record bytes",
    )
    prior = json.loads(parent["change.json"]) if "change.json" in parent else first(base)
    rev = r["revision"]
    action = rev["action"]
    require(
        rev["index"] == len(prior["updates"]) + 1
        and rev["outcome"] == outcome
        and rev["parent"] == signed(prior)
        and rev["fromReceipt"] == old["receipt"],
        "parent",
    )
    require(
        (rev["oldVolume"], rev["oldSpacing"], rev["oldLand"])
        == (old["proof"]["volume"], old["plan"]["spacing"], old["plan"]["land"]),
        "prior dimensions",
    )
    require(
        action
        == {
            "instruction": demand,
            "owner": "配作 Q19" if outcome == "move" else "装配 T13",
            "lockLand": False,
            "lockSpacing": False,
            "manual": "21" if name == "next" else "",
            "veto": "",
        },
        "order",
    )
    require(
        ticket
        == {**prior, "updates": [*prior["updates"], {"action": action, "checksum": signed(r)}]},
        "ticket chain",
    )
    require(
        rev["control"] == {"gap": gap, "lockLand": False, "lockSpacing": name == "next"}, "locks"
    )
    require(
        rev["effects"]
        == {
            "base": "keep",
            "carrier": "keep",
            "pattern": "keep",
            "block": "edit" if outcome == "reshape" else "keep",
            "instances": "edit" if outcome == "move" else "keep",
            "fit": "check",
            "withdrawal": "check",
            "channels": "check",
        },
        "scope",
    )
    require(
        files["decision.json"] == base["decision.json"] and p["basis"] == old["plan"]["basis"],
        "performance",
    )
    setup = {**old["plan"]["setup"], "land": f"{h:g}", "spacing": f"{s:g}"}
    if outcome == "move":
        setup.update(transfer="0.0215", source="配作 Q19")
    require(p["setup"] == setup and (p["land"], p["spacing"], p["step"]) == (h, s, 3.1), "design")
    require(
        (p["width"], p["zTol"], p["yTol"], p["release"], p["space"]) == (4, 0.1, 0.1, 8, 54.05),
        "fixed parameters",
    )
    require(
        rev["before"] == profile(parent) and rev["after"] == profile(files), "revision fingerprints"
    )
    for key in ("base", "carrier"):
        require(
            twin(r, old, key)
            and rev["after"][key]["document"] == ORIGINALS[key + ".sc"]
            and rev["after"][key]["step"] == ORIGINALS[key + ".step"],
            "original",
        )
    for key in ("setting0", "setting1"):
        require(twin(r, old, key) == (outcome != "move"), "placement change")
    for part in ("document", "step"):
        require(
            (rev["after"]["block"][part] != rev["before"]["block"][part]) == (outcome == "reshape"),
            "block change",
        )
    require(files["block-seed.json"] == base["block-seed.json"], "seed")
    vals = {v["name"]: v["expr"] for v in native(files["block.sc"])["params"]}
    require(vals["land"] == f"{h:g} mm" and vals["d6"] == "land", "driver")
    check_step(files["block.step"], h)
    geometry(r, h, s)
    minimum = limits(p, s, transfer)
    if name == "move":
        near(minimum, s)
    near(rev["room"], 7.9 - h)
    require(
        rev["room"] >= gap and (outcome != "reshape" or 7.9 - (h + 0.1) < gap), "height boundary"
    )


def twin(current, old, key):
    return current["transforms"][key] == old["transforms"][key]


def main():
    base = read(BASE / "setting-web.zip", True)
    files = {k: read(ROOT / (k + ".zip")) for k in ORDERS}
    for k, v in files.items():
        verify(k, v, files["reshape"] if k == "next" else base, base)
    for k in ("reshape", "next"):
        web = read(ROOT / ("web-" + k + ".zip"))
        verify(k, web, files["reshape"] if k == "next" else base, base)
        for n in ("change.json", "setting.json", "block.step"):
            require(web[n] == files[k][n], "browser cross-check")
    require(files["reshape"]["change.json"] == (ROOT / "web-change.json").read_bytes(), "download")
    stop = json.loads((ROOT / "rejected.json").read_bytes())
    errors = {
        "range": ["gap", "range"],
        "space": ["access"],
        "size": ["capacity", "locked"],
        "lock": ["gap", "locked"],
        "veto": ["veto"],
        "manual": ["gap"],
    }
    require(set(errors) == set(stop), "refusal cases")
    for name, x in stop.items():
        check_receipt(x["plan"], "preview")
        require(
            x["issues"] == errors[name] and x["outcome"] == "stop" and "archive" not in x, "refusal"
        )
        require(
            x["preview"]
            == signed(
                {"source": signed(first(base)), **{k: v for k, v in x.items() if k != "preview"}}
            ),
            "refusal link",
        )
    print(
        "M12: four changes, six packages, two generations, six refusals, original members preserved"
    )


if __name__ == "__main__":
    main()
