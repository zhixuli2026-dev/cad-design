"""Evaluate the two M12 sections and propose protected-head distance windows in mm."""

from itertools import product
from math import ceil, cos, floor, radians, sin, sqrt
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from .chain_plan import Input
from .changeover import EPS, browser_numbers, verdict
from .datum import Sha
from .engine import digest, encoded
from .projects import Conflict
from .reach_policy import Ref

FORMAT = "cad-design/M12-metrology-1"
CODES = ("P01", "P02")
PENDING = [
    "measurand",
    "calibration",
    "uncertainty",
    "method",
    "repeatability",
    "compliance",
    "surface",
    "limits",
    "release",
]


class Span(Input):
    near: float = Field(strict=True, ge=0, le=29)
    far: float = Field(strict=True, gt=0, le=30)

    @model_validator(mode="after")
    def order(self):
        if self.near >= self.far or any(v != round(v, 6) for v in (self.near, self.far)):
            raise ValueError("距离近端应小于远端，最多六位小数")
        return self

    def pair(self):
        return [self.near, self.far]


class Spec(Input):
    hold: Ref
    p01: Span
    p02: Span
    root20: int = Field(strict=True, ge=10, le=60)
    root32: int = Field(strict=True, ge=10, le=60)
    reserve: float = Field(strict=True, ge=0, le=0.5)

    @field_validator("reserve")
    @classmethod
    def precision(cls, x):
        if x != round(x, 3):
            raise ValueError("预留按 0.001 mm")
        return x

    def window(self, code):
        return getattr(self, code.lower()).pair()

    def tolerance(self, d):
        return self.root20 if d == 20 else self.root32


class Open(Input):
    hold: Ref
    identity: UUID | None


class Draft(Input):
    spec: Spec
    base: Ref | None


class Trial(Draft):
    intent: str = Field(default="", max_length=120)


class Save(Draft):
    operation: UUID
    expected: Sha
    note: str = Field(min_length=1, max_length=160)

    @field_validator("note")
    @classmethod
    def printable(cls, v):
        if not v.isprintable():
            raise ValueError("请用单行文字记录评审条件")
        return v


def require(ok):
    if not ok:
        raise Conflict("原评审、工作位或测量定义已变，不能沿用这条尺寸链")


def initial(hold, source):
    dev = source["root"]
    first = source["states"][0]
    values = {
        b["code"].lower(): Span(near=b["trial"][0], far=b["trial"][1]) for b in first["beams"]
    }
    return Spec(hold=hold, **values, root20=dev, root32=dev, reserve=0)


def distance(radius, z):
    require(0 < 63 - z < radius < 22)
    return 22 - sqrt(radius**2 - (63 - z) ** 2)


def sample(d, beta, root, offset):
    rad = d / 2
    # Windows and Linux libm can differ by one or two ULPs. Normalize the
    # flank direction once, before deriving any coordinates or fingerprints.
    angle = radians(beta)
    rise = round(sin(angle), 14)
    run = round(cos(angle), 14)
    z = root + rad / rise
    x = rad * run
    surface = distance(rad, z)
    return {
        "d": d,
        "beta": beta,
        "root": root,
        "offset": offset,
        "z": z,
        "x": x,
        "hitX": 22 - surface,
        "physical": surface,
        "reading": surface + offset,
    }


def chain(entry, root_um):
    d = entry["diameter"]
    root = entry["height"]
    half = entry["angle"] / 2
    grid = list(
        product(
            (d - 0.1, d + 0.1),
            (half - 0.02, half + 0.02),
            (root - root_um / 1000, root + root_um / 1000),
            (-entry["mount"], entry["mount"]),
        )
    )
    cases = [sample(*v) for v in grid]
    nominal = sample(d, half, root, 0)
    # Reading is monotone on this domain since the entire beam lies above the centre.
    near = min(cases, key=lambda x: x["reading"])
    far = max(cases, key=lambda x: x["reading"])
    zmin = min(p["z"] for p in cases)
    zmax = max(p["z"] for p in cases)
    xmin = min(p["x"] for p in cases)
    xmax = max(p["x"] for p in cases)
    require(abs(near["z"] - zmax) < 1e-8 and abs(far["z"] - zmin) < 1e-8)
    height_margin = min(zmin - 59.9, 60.1 - zmax)
    seat_margin = min(xmin - 5.5, 12 - xmax)
    mechanical = min(height_margin, seat_margin)
    critical = "far" if zmin - 59.9 <= 60.1 - zmax else "near"
    limit = floor((height_margin + root_um / 1000 - 1e-11) * 1000)
    # A fixed, disclosed order of substitution. D contributes through both r and Z.
    for p in (near, far):
        previous = nominal["reading"]
        inputs = [d, half, root, 0]
        deltas = []
        for i, k in enumerate(("d", "beta", "root", "offset")):
            inputs[i] = p[k]
            current = sample(*inputs)["reading"]
            deltas.append(current - previous)
            previous = current
        p["contributions"] = deltas
    return {
        "poses": {"near": near, "nominal": nominal, "far": far},
        "rootUm": root_um,
        "interval": [near["reading"], far["reading"]],
        "corners": len(cases),
        "heights": [zmin, zmax],
        "contacts": [xmin, xmax],
        "axisMargin": height_margin,
        "seatMargin": seat_margin,
        "limitUm": limit,
        "critical": critical,
        "axisOk": mechanical > 1e-11,
    }


def evaluate(chain, span, reserve):
    lo, hi = chain["interval"]
    nominal = chain["poses"]["nominal"]["reading"]
    a, b = span
    full = verdict(lo, hi, a, b)
    net = verdict(lo, hi, a + reserve, b - reserve)
    return {
        "nominal": verdict(nominal, nominal, a, b),
        "full": full,
        "net": net,
        "sides": [lo - a - reserve, b - hi - reserve],
    }


def propose(limits, original, reserve):
    lo = min(v[0] for v in limits) - reserve
    hi = max(v[1] for v in limits) + reserve
    return [
        min(original[0], floor((lo - 2 * EPS) * 1000) / 1000),
        max(original[1], ceil((hi + 2 * EPS) * 1000) / 1000),
    ]


def compute(q, source):
    require(q.hold.model_dump(mode="json") == source["hold"])
    states = []
    for entry in sorted(source["states"], key=lambda s: s["diameter"]):
        d = entry["diameter"]
        prior = chain(entry, source["root"])
        active = prior if q.tolerance(d) == source["root"] else chain(entry, q.tolerance(d))
        cut = entry["cut"]
        require(prior["axisOk"] and abs(entry["z"] - prior["poses"]["nominal"]["z"]) < 1e-6)
        require(
            abs(cut["zMin"] - prior["heights"][0]) < 1e-7
            and abs(cut["zMax"] - prior["heights"][1]) < 1e-7
        )
        lines = []
        for b in entry["beams"]:
            code = b["code"]
            require(
                all(
                    abs(u - v) < 1e-7 for u, v in zip(b["distance"], prior["interval"], strict=True)
                )
            )
            require(abs(b["length"] - prior["poses"]["nominal"]["reading"]) < 1e-7)
            test = q.window(code)
            lines.append(
                {
                    **b,
                    "test": test,
                    "fixed": evaluate(prior, b["window"], 0),
                    "upstream": evaluate(prior, b["trial"], 0),
                    "candidate": evaluate(active, test, q.reserve),
                    "originalTolerance": evaluate(prior, test, q.reserve),
                }
            )
        states.append(
            {
                k: entry[k]
                for k in (
                    "diameter",
                    "angle",
                    "height",
                    "mount",
                    "land",
                    "datum",
                    "side",
                    "pad",
                    "heldSha256",
                )
            }
            | {"chain": active, "original": prior, "lines": lines}
        )
    offers = []
    all_cells = [(s, b) for s in states for b in s["lines"]]
    for i, code in enumerate(CODES):
        grain = [s["chain"]["interval"] for s in states]
        previous = [s["original"]["interval"] for s in states]
        fixed = states[0]["lines"][i]["window"]
        offers.append(
            {
                "code": code,
                "span": propose(grain, fixed, q.reserve),
                "unchanged": propose(previous, fixed, q.reserve),
            }
        )
    shift = [
        max(s["chain"]["interval"][1] + q.reserve - b["window"][1] for s, b in all_cells),
        min(s["chain"]["interval"][0] - q.reserve - b["window"][0] for s, b in all_cells),
    ]
    critical = min(all_cells, key=lambda x: x[1]["candidate"]["net"]["margin"])
    axis = min(states, key=lambda s: s["chain"]["axisMargin"])
    mechanical = axis["chain"]["axisOk"]
    worst, line = critical
    net = line["candidate"]["net"]
    selected = {
        "diameter": worst["diameter"],
        "code": line["code"],
        "pose": net["side"],
        "kind": "distance",
    }
    if not mechanical:
        selected = {
            "diameter": axis["diameter"],
            "code": "P01",
            "pose": axis["chain"]["critical"],
            "kind": "height",
        }
    changed = [s["diameter"] for s in states if s["chain"]["rootUm"] != source["root"]]
    common = all(b["originalTolerance"]["net"]["state"] == "inside" for _, b in all_cells)
    report = browser_numbers(
        {
            "format": FORMAT,
            "spec": q.model_dump(mode="json"),
            "source": {k: v for k, v in source.items() if k != "states"},
            "states": states,
            "recommend": offers,
            "shift": shift,
            "shiftFits": shift[1] - shift[0] > 2 * EPS,
            "selected": selected,
            "margin": net["margin"],
            "axisOk": mechanical,
            "coverage": net["state"],
            "originalFits": common,
            "modified": changed,
            "distanceOnly": mechanical and net["state"] == "inside",
            "pending": PENDING,
            "qualified": False,
            "production": False,
        }
    )
    return {"fingerprint": digest(encoded(report)), "report": report}
