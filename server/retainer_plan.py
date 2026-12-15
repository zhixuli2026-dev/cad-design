"""Axial and radial clearance of two independent, pre-fitted retainers in one M12 fence."""

from math import ceil, floor, sqrt
from typing import Literal

from pydantic import Field, model_validator

from . import chain_plan, datum, fence_plan
from .changeover import browser_numbers
from .engine import digest, encoded
from .projects import Conflict

FORMAT = "cad-design/M12-retainer-1"
RESERVE = 0.5
FLATS = 8
HEAD = FLATS / sqrt(3)
PITCH = 12
GAP = 3
PARK = 0.5
TRAVEL = GAP - PARK
TOOL = 12
FREE = 5
ENGAGE = 4
LEAD = 1
EPS = 1e-8


class Setup(chain_plan.Input):
    length: float = Field(strict=True, ge=8, le=16)
    diameter: float = Field(strict=True, ge=11, le=18)
    setback: float = Field(strict=True, ge=0, le=20)
    drop: float = Field(strict=True, ge=12, le=50)
    drive: Literal["separate", "together"]
    advance: float = Field(strict=True, ge=0, le=5)
    spread: int = Field(strict=True, ge=0, le=500)
    relief: float = Field(strict=True, ge=0, le=2)
    thread: bool = Field(strict=True)

    @model_validator(mode="after")
    def precision(self):
        if any(
            abs(x - round(x, 3)) > 1e-10
            for x in (
                self.length,
                self.diameter,
                self.setback,
                self.drop,
                self.advance,
                self.relief,
            )
        ):
            raise ValueError("装卸尺寸最多三位小数")
        return self


class Ask(chain_plan.Input):
    parent: fence_plan.Generate
    setup: Setup


class Generate(chain_plan.Input):
    request: Ask
    expected: datum.Sha


def mm(n):
    return round(n, 8)


def sequence(sign, setup):
    # Reversing the installation replays each actual pose, including axial socket withdrawal.
    path = []

    def add(stage, turns, out=0, tool=None, withdraw=0):
        path.append(
            {
                "stage": stage,
                "out": out,
                "slide": sign * out,
                "toolSlide": 30 * sign if stage in ("approach", "away") else 0,
                "advance": list(turns),
                "drivers": tool or [],
                "withdraw": withdraw,
            }
        )

    pos = [0, 0]
    add("outside", pos, 10)
    add("sliding", pos, 5)
    add("seated", pos)
    for group in [[0], [1]] if setup.drive == "separate" else [[0, 1]]:
        add("approach", pos, tool=group, withdraw=FREE)
        add("ready", pos, tool=group, withdraw=FREE)
        add("socket", pos, tool=group)
        for i in group:
            pos[i] = TRAVEL / 2
        add("turn", pos, tool=group)
        for i in group:
            pos[i] = TRAVEL
        add("touch", pos, tool=group)
        add("withdraw", pos, tool=group, withdraw=FREE)
        add("away", pos, tool=group, withdraw=FREE)
        add("parked", pos)
    add("work", pos)
    return path


def margins(s):
    # Z20 is the base underside. The lip top floats with the effective gap.
    gmin = GAP - s.spread / 1000
    gmax = GAP + s.spread / 1000
    thin, thick = 5.9, 6.1
    short, long = s.length - 0.1, s.length + 0.1
    wall = s.setback - 4.5
    r = s.diameter / 2
    rows = []

    def row(key, actual, required, where):
        rows.append(
            {
                "id": key,
                "actual": mm(actual),
                "required": required,
                "slack": mm(actual - required),
                "stage": where,
            }
        )

    row("lip", s.setback - 9, RESERVE, "seated")
    row("head", wall - HEAD, RESERVE, "socket")
    row("bodyFloor", s.drop - gmax + PARK - long - 4, RESERVE, "seated")
    row("entry", gmin - PARK, RESERVE, "sliding")
    row("neck", short - thick - gmax, RESERVE, "touch")
    # Full-depth shank must bridge the free span. End relief is charged at both ends.
    row("engagement", min(thin, short - gmax) - 2 * s.relief, ENGAGE, "touch")
    row("travel", s.advance, gmax - PARK, "touch")
    row("wall", wall - r, RESERVE, "socket")
    row("adjacent", PITCH - r - (r if s.drive == "together" else HEAD), RESERVE, "turn")
    row("floor", s.drop - gmax + PARK - long - FREE - TOOL, RESERVE, "ready")
    lo = max(8, gmax + 0.1 + max(RESERVE + thick, ENGAGE + 2 * s.relief))
    hi = min(16, s.drop - gmax + PARK - 0.1 - FREE - TOOL - RESERVE)
    # Limits refer to the length-dependent checks only. A tool collision can still block them.
    # A longer stem cannot replace missing usable wall thickness.
    band = None if lo > hi + EPS or thin - 2 * s.relief < ENGAGE - EPS else [mm(lo), mm(hi)]
    a, b = ceil(lo - EPS), floor(hi + EPS)
    # Select the lower of the two central input ticks when there is no whole mm.
    pick = None
    if band:
        pick = (a + b) // 2 if a <= b else (round(lo * 1000) + round(hi * 1000)) // 2 / 1000
    max_radius = min(
        wall - RESERVE, (PITCH - RESERVE) / 2 if s.drive == "together" else PITCH - HEAD - RESERVE
    )
    limits = {
        "gap": [mm(gmin), mm(gmax)],
        "length": band,
        "suggested": pick,
        "maxDiameter": floor((max_radius * 2 + EPS) * 1000) / 1000 if max_radius >= 5.5 else None,
        "minSetback": mm(max(9, 4.5 + r) + RESERVE),
        "minDrop": mm(gmax - PARK + long + FREE + TOOL + RESERVE),
        "advance": [mm(gmin - PARK), mm(gmax - PARK)],
    }
    return rows, limits


def solve(req):
    study, lands = fence_plan.solve(req.parent.request)
    if digest(encoded(study)) != req.parent.expected:
        raise Conflict("止挡来源已变，需重新试算")
    if study["issues"] or len(study["poses"]) != 4:
        raise ValueError("先解决端面、测线与安装条件，再验证固定")
    return interface(study, req), study, lands


def interface(study, req):
    """The lower joint alone. Each caller must first validate its own placement rules."""
    opt = study["options"][study["selected"]]
    sign = opt["sign"]
    s = req.setup
    rows, limits = margins(s)
    problems = [] if s.thread else ["thread"]
    problems.extend(row["id"] for row in rows if row["slack"] < 0)
    report = browser_numbers(
        {
            "format": FORMAT,
            "request": req.model_dump(),
            "provisional": True,
            "sign": sign,
            "datum": opt["end"]["name"],
            "land": study["target"]["name"],
            "reach": study["reach"],
            "reserve": RESERVE,
            "lead": LEAD,
            "park": PARK,
            "pitch": PITCH,
            "axes": [[x, sign * 19.5] for x in (-6, 6)],
            "limits": limits,
            "checks": rows,
            "issues": problems,
            "critical": min(rows, key=lambda r: r["slack"])["id"],
            "path": sequence(sign, s),
            "witness": [
                [p["support"]["state"], *[r["hit"] for r in p["rays"]]] for p in study["poses"]
            ],
        }
    )
    return report
