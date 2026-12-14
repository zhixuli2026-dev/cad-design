"""Limited, read-only M12 changeover. The head stays put even in counterfactual trials."""

import json
from math import ceil, cos, isclose, radians, sin, sqrt
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import chain_plan, practice, reviews, section
from .engine import digest, encoded
from .projects import Conflict

FIXTURE = Path(__file__).with_name("studies") / "changeover.json"
SHA = "348420d853cfc9ea9290a372c13385eeef50d4de468c662656692cce62ec34dd"
EPS = 1e-6  # mm. Review band at a range edge, not a manufacturing allowance.


class Study(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    pitch: Literal[21, 22]
    diameter: Literal[20, 32]
    microns: Literal[30, 32]
    axial: Literal["unknown", "proxy72"]
    screen: bool = Field(strict=True)
    mode: Literal["extend", "shift"]
    delta: float = Field(strict=True, ge=0, le=7)


def station(source):
    task, _ = practice.load(source)
    try:
        raw = FIXTURE.read_bytes()
    except OSError as exc:
        raise Conflict("缺换型几何，请恢复原件后重试") from exc
    if digest(raw) != SHA:
        raise Conflict("换型依据已变化，请核对几何版本")
    assets = json.loads(raw)
    if assets["source"] != source:
        raise Conflict("换型依据与工位不一致")
    return task, assets, practice.stack(task)["inputs"]["mount"]


def target(start, radius, z):
    """Front lateral intersection for a ray parallel to −X, with the Y test separate."""
    x, _, beam = start
    h = abs(beam - z)
    if x <= radius + EPS or h >= radius - EPS:
        raise Conflict("无法确认外圆首次命中，需复核起点与切线")
    return x - sqrt((radius - h) * (radius + h))


def verdict(lo, hi, near, far):
    margin = min(lo - near, far - hi)
    return {
        "margin": margin,
        "state": "outside" if margin < -EPS else "edge" if margin <= EPS else "inside",
        "side": "near" if lo - near < far - hi else "far",
    }


def beam_limits(ray, cut, mount):
    # Diameter and centre height are correlated. At 63 > zMax increasing
    # diameter also reduces vertical offset, so the nearest corner has both
    # the largest radius and the highest centre. Mount offset is independent.
    x, y, beam = ray["origin"]
    info = ray["source"]
    if not (
        ray["direction"] == [-1, 0, 0]
        and beam > cut["zMax"]
        and float(info["yLow"]) + EPS < y < float(info["yHigh"]) - EPS
    ):
        raise Conflict("测量方向、轴心或测点条件已变，需要重新求界")
    high, low = cut["highCase"], cut["lowCase"]
    lo = target(ray["origin"], high["diameter"] / 2, high["z"]) - mount
    hi = target(ray["origin"], low["diameter"] / 2, low["z"]) + mount
    near, far = float(info["near"]), float(info["far"])
    return {
        "code": ray["code"],
        "origin": [x, round(y, 9), beam],
        "band": [float(info["yLow"]), float(info["yHigh"])],
        "window": [near, far],
        "distance": [lo, hi],
        "shiftBounds": [hi - far, lo - near],
        "fixed": verdict(lo, hi, near, far),
    }


def aim(row, req):
    offset = req.delta if req.mode == "shift" else 0
    near, far = row["window"]
    trial = [near + offset, far + req.delta]
    return {**row, "trial": trial, "coverage": verdict(*row["distance"], *trial)}


def first(row, evidence, radius, z, req):
    start = row["origin"]
    nominal = target(start, radius, z)
    if not isclose(nominal, evidence["distance"], abs_tol=EPS, rel_tol=0) or any(
        c["status"] != "clear" for c in evidence["channels"]
    ):
        raise Conflict("解析点与实体通道不一致，暂停换型判断")
    mask = evidence["screen"]
    hidden = req.screen and mask["status"] == "blocked"
    if hidden:
        obj, distance = "screen", mask["at"]
    elif req.axial == "proxy72":
        obj, distance = "shaft", nominal
    else:
        obj, distance = "unknown", None
    point = [start[0] - distance, *start[1:]] if distance is not None else None
    return {
        **row,
        "hit": obj,
        "length": distance,
        "point": point,
        "nominal": verdict(nominal, nominal, *row["window"]) if obj == "shaft" else None,
        "seatGap": next(c["gap"] for c in evidence["channels"] if c["id"] == "seat"),
    }


def envelope(diameter, rays, req, mount):
    spec = section.BASE[str(diameter)]
    cut = section.limits(diameter, spec["angle"], spec["height"], req.microns / 1000)
    rows = [aim(beam_limits(r, cut, mount), req) for r in rays]
    return {
        "cut": cut,
        "rays": rows,
        "lower": max(r["shiftBounds"][0] for r in rows),
        "upper": min(r["shiftBounds"][1] for r in rows),
        "inWindow": all(r["coverage"]["state"] == "inside" for r in rows),
    }


def browser_numbers(value):
    # JSON.stringify emits 3, not 3.0. Re-reading a downloaded study must
    # produce the same canonical bytes used for the evidence checksum.
    if isinstance(value, dict):
        return {k: browser_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [browser_numbers(v) for v in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def evaluate(req):
    task, assets, mount = station(req.source)
    d = req.diameter
    part = assets["parts"][str(d)]
    spec = section.BASE[str(d)]
    if any(part[k] != v for k, v in spec.items()):
        raise Conflict("支承名义参数与换型实体不一致")
    result = envelope(d, task["rays"], req, mount)
    alternate = next(size for size in section.DIAMETERS if size != d)
    other = envelope(alternate, task["rays"], req, mount)
    cut = result["cut"]
    beta = radians(cut["angle"] / 2)
    z = cut["height"] + d / (2 * sin(beta))
    # Highest lip at x=14 in the original insert profile. Root/angle
    # tolerances are the only allowed profile perturbations in this study.
    acute = beta - radians(0.02)
    top = cut["height"] + req.microns / 1000 + 14 * cos(acute) / sin(acute)
    if (
        not isclose(z, part["z"], abs_tol=EPS)
        or part["top"] > top
        or any(r["origin"][2] <= top + EPS for r in result["rays"])
    ):
        raise Conflict("支承或轴件已越出限定包络，请重新检查遮挡")
    witnesses = part["pitches"][str(req.pitch)]
    rows = [first(r, witnesses[r["code"]], d / 2, z, req) for r in result["rays"]]
    lower = max(result["lower"], other["lower"])
    upper = min(result["upper"], other["upper"])
    # For UI entry round inward to the next .001 mm outside the numerical band.
    smallest = ceil((lower + 2 * EPS) * 1000) / 1000
    trial = {
        "format": "cad-design/M12-window-study-1",
        "conditions": req.model_dump(),
        "geometry": SHA,
        "step": part["step"],
        "mount": mount,
        "axisY": assets["axisY"] if req.axial == "proxy72" else None,
        "screen": assets["screen"] if req.screen else None,
        "centerZ": z,
        "lipMax": top,
        "radialBound": min(r["origin"][0] for r in rows) - mount - (d + 0.1) / 2,
        "shiftIntersection": [lower, upper],
        "smallestExtension": smallest,
        **result,
        "rays": rows,
        "other": other,
        "provisional": True,
    }
    trial = browser_numbers(trial)
    meshes = assets["meshes"]
    return {
        "trial": trial,
        "checksum": digest(encoded(trial)),
        "meshes": {
            **({"seat": meshes["seat"]} if d == 20 else {}),
            **({"shaft": meshes["shaft"]} if d == 20 and trial["axisY"] else {}),
            **({"screen": meshes["screen"]} if req.screen else {}),
        },
    }
