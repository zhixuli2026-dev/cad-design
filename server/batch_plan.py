"""Evaluate mutually exclusive batches on a single protected M12 frame."""

from math import ceil, floor
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from . import changeover as window
from . import fence, fence_check, incoming, practice, shaft
from . import fence_plan as fp
from . import retainer_records as records
from . import station_start as start
from . import workpiece_change as work
from .assembly import relation
from .chain_plan import Input
from .datum import Sha
from .engine import digest
from .projects import Conflict
from .reach_policy import Ref

FORMAT = "cad-design/M12-batches-1"
Pitch = Literal[21, 22]
PHASES = ("interface", "select", "stop", "geometry", "height", "screen", "range")
PENDING = ["head-accuracy", "change-repeat", "tooling", "full-path", "interlock", "physical-test"]


class Pick(Input):
    basis: Sha
    target: Sha | None
    end: Sha | None


class Part(Input):
    sha256: Sha
    size: int = Field(strict=True, gt=0, le=incoming.MAX_BYTES)
    brief: str = Field(max_length=96)
    pick: Pick | None
    requiredPitch: Pitch | None


class Query(Input):
    parts: list[Part] = Field(min_length=2, max_length=2)
    pitch: Pitch
    oneStop: bool = Field(strict=True)
    microns: Literal[30, 32]
    screen: bool = Field(strict=True)
    extension: float = Field(strict=True, ge=0, le=7)
    declined: bool = Field(strict=True)

    @model_validator(mode="after")
    def settings(self):
        if self.declined and self.extension:
            raise ValueError("已拒绝协调，不能同时试用扩程")
        if self.extension != round(self.extension, 6):
            raise ValueError("试算最多六位小数")
        return self


class Accept(Input):
    operation: UUID
    base: Ref | None
    title: str = Field(min_length=1, max_length=48)
    query: Query
    expected: Sha
    decision: Literal["study"]
    confirm: list[Sha] = Field(min_length=2, max_length=2)

    @field_validator("title")
    @classmethod
    def plain(cls, s):
        if not s.isprintable():
            raise ValueError("标题限单行")
        return s


def split(q, body):
    n = q.parts[0].size
    files = [body[:n], body[n:]]
    for spec, raw in zip(q.parts, files, strict=True):
        if spec.size != len(raw) or spec.sha256 != digest(raw):
            raise Conflict("两份工件的顺序、大小或内容已变，请重新读入")
    return files


def midpoint(limits):
    if not limits:
        return None
    low = ceil(1000 * limits[0] - 1e-9)
    high = floor(1000 * limits[1] + 1e-9)
    return (low + high) // 2 / 1000 if low <= high else None


def prepare(q, spec, entry):
    part = entry["part"]
    if abs(part["length"] - 72) > shaft.EPS:
        raise ValueError("共用工位仅接受总长 72 mm 的实心阶梯轴")
    d = entry["diameter"]
    terms = start.interpret(spec.brief)
    if terms.keys() - {"diameter", "land", "side", "reach"}:
        raise ValueError("双规格委托请只指定测量段、直径、定位侧或固定外伸")
    if terms.get("diameter", d) != d:
        raise ValueError(f"委托与来件 Ø{d} 不符")
    ends = [part["planes"][0], part["planes"][-1]]
    choices = [s for s in part["lands"] if s["diameter"] == d]
    pick = spec.pick
    if pick:
        if pick.basis != entry["basis"]:
            raise Conflict("所选外圆或端面属于另一版工件")
        if pick.target:
            start.put(terms, "land", shaft.selected(choices, pick.target)["name"])
        if pick.end:
            start.put(terms, "side", shaft.selected(ends, pick.end)["side"])
    goal = next((s for s in choices if s["name"] == terms.get("land")), None)
    if "land" in terms and not goal:
        raise ValueError(f"图样指定的外圆不在本件 Ø{d} 候选中")
    if len(choices) == 1:
        goal = choices[0]
    end = next(e for e in ends if e["side"] == terms.get("side", "left"))
    trial = shaft.Trial(
        source=entry["source"],
        sha256=spec.sha256,
        basis=entry["basis"],
        diameter=d,
        target=goal["key"] if goal else None,
        datumKey=end["key"],
        pitch=q.pitch,
        microns=q.microns,
        offset=0,
        screen=q.screen,
        mode="extend",
        delta=q.extension,
    )
    centered = shaft.evaluate(trial)
    ask = fp.Ask(
        trial=trial,
        end=end["key"],
        checksum=centered["checksum"],
        access="both",
        reach=terms.get("reach"),
        budget=start.BUDGET,
    )
    option = fp.restrict(part["lands"], centered["study"], end, ask) if goal else None
    limits = option["limits"] if option else None
    # The axial interval is usable for diagnosis even if the head is out of range.
    # A locked stop is a singleton, never rounded or moved to fit a candidate.
    if ask.reach is not None:
        limits = [ask.reach] * 2 if limits and limits[0] <= ask.reach <= limits[1] else None
    return {
        "entry": entry,
        "ask": ask,
        "terms": terms,
        "option": option,
        "end": end,
        "goal": goal,
        "centered": centered["study"],
        "limits": limits,
        "result": work.result_for(trial),
    }


def common(parts):
    a, b = parts
    if any(not p["limits"] for p in parts) or a["end"]["side"] != b["end"]["side"]:
        return None, None
    limits = [max(p["limits"][0] for p in parts), min(p["limits"][1] for p in parts)]
    reach = midpoint(limits)
    return (limits, reach) if reach is not None else (None, None)


def geometry(station, entry, scene, reach, display):
    proof, clip = work.exact(station, entry, scene, reach)
    # The two workpieces never meet. Check the stop against the actual fixture
    # in this configuration, independently of its contact with the workpiece.
    fixed = {k: relation(clip, body)["status"] for k, body in station.items()}
    proof["stop"] = fixed
    proof["ok"] &= all(
        state == ("contact" if k == "base" else "separate") for k, state in fixed.items()
    )
    return proof, fence_check.mesh(clip) if display else None


def config(q, spec, p, shared, root, display):
    entry, ask, goal, end = p["entry"], p["ask"], p["goal"], p["end"]
    trial = ask.trial
    d = trial.diameter
    station = p["result"]["trial"]
    problems = []

    def flag(stage, code, item, ray=None):
        problems.append({"stage": stage, "code": code, "item": item, "diameter": d, "ray": ray})

    if spec.requiredPitch and spec.requiredPitch != q.pitch:
        flag("interface", "pitch", "carrier")
    scene = p["centered"]
    proof = stop = y = reach = slack = None
    extremes = []
    opt = p["option"]
    if not goal:
        flag("select", "land", "shaft")
    else:
        reach = ask.reach if ask.reach is not None else shared
        if reach is None:
            reach = midpoint(p["limits"])
        if not p["limits"] or reach is None:
            code = (
                opt["reason"]
                if not opt["limits"]
                else "locked"
                if ask.reach is not None
                else "grid"
            )
            flag("stop", code, "stop")
        if reach is not None:
            check, _ = fp.solve(ask.model_copy(update={"reach": reach}))
            y, slack = check["position"], check["slack"]
            extremes = work.compact_poses(check)
            if not check["poses"]:
                flag("stop", "invalid", "stop")
            else:
                _, placed = work.at_position(trial, entry, end, trial.target, y)
                scene = placed["study"]
                bodies = fence_check.station(root, trial.model_dump())
                proof, stop = geometry(bodies, entry, scene, reach, display)
                if not proof["ok"]:
                    flag("geometry", "contact", "shaft")
                if any(v["support"] != "seated" for v in extremes[:3]) or extremes[-1][
                    "support"
                ] in ("edge", "interference"):
                    flag("geometry", "support", "seat")
                for i, ray in enumerate(scene["rays"]):
                    if any(v["hits"][i] not in ("target", "screen") for v in extremes[:3]):
                        flag("geometry", "wrong", "shaft", ray["code"])
                if any(v not in ("height", "screen", "range") for v in check["issues"]) and not any(
                    f["stage"] in ("stop", "geometry") for f in problems
                ):
                    flag("stop", "outside", "stop")
    cut = station["cut"]
    if not cut["ok"]:
        flag("height", "height", "seat")
    beams = []
    for ref, hit in zip(station["rays"], scene["rays"], strict=True):
        r = {k: ref[k] for k in ("code", "window", "trial", "distance", "fixed", "coverage")}
        r.update({k: hit[k] for k in ("hit", "length", "point", "name", "edgeMargin", "origin")})
        beams.append(r)
        if r["hit"] == "screen":
            flag("screen", "screen", "screen", r["code"])
        if r["coverage"]["state"] != "inside":
            flag("range", r["coverage"]["state"], "head", r["code"])
    info = entry["part"]
    row = {
        "diameter": d,
        "source": spec.sha256,
        "basis": entry["basis"],
        "axis": info["axis"],
        "rotation": info["rotation"],
        "land": goal,
        "end": end,
        "terms": p["terms"],
        "placement": scene["placement"],
        "contact": scene["support"],
        "cut": cut,
        "mount": station["mount"],
        "beams": beams,
        "reach": reach,
        "limits": p["limits"],
        "slack": slack,
        "midY": y,
        "option": opt,
        "extremes": extremes,
        "geometry": proof,
        "problems": problems,
        "seatStep": station["step"],
    }
    return row, {
        "part": entry,
        "scene": scene,
        "result": p["result"],
        "stop": stop,
    } if display else None


def conclusion(q, rows, intersection, shared):
    # Rank prerequisite failures before downstream performance. Stable ordering
    # also makes swapping the two uploads immaterial to the engineering verdict.
    ordered = sorted(rows, key=lambda r: r["diameter"])
    faults = [item for row in ordered for item in row["problems"]]
    independent = all(r["limits"] and r["reach"] is not None for r in rows)
    if q.oneStop and shared is None and independent:
        faults.append(
            {"stage": "stop", "code": "split", "item": "stop", "diameter": None, "ray": None}
        )
    faults.sort(key=lambda e: (PHASES.index(e["stage"]), e["diameter"] or 0, e["ray"] or ""))
    spans = [(r["diameter"], b) for r in ordered for b in r["beams"]]
    d, worst = min(spans, key=lambda row: row[1]["fixed"]["margin"])
    low = max(b["distance"][1] - b["window"][1] for _, b in spans)
    high = min(b["distance"][0] - b["window"][0] for _, b in spans)
    smallest = ceil((low + 2 * window.EPS) * 1000) / 1000
    possible = not any(f["stage"] != "range" for f in faults)
    can_extend = (
        possible
        and 0 < smallest <= 7
        and all(
            window.verdict(*b["distance"], b["window"][0], b["window"][1] + smallest)["state"]
            == "inside"
            for _, b in spans
        )
    )
    # A single seat cannot cover both required centre heights in this V family.
    seats = [r["cut"] for r in ordered]
    spread = fp.mm(seats[0]["height"] - seats[1]["height"])
    return {
        "outcome": "blocked" if not possible else "range" if faults else "conditional",
        "first": faults[0] if faults else None,
        "faults": faults,
        "common": ["base", "head", "carrier", "neighbor"]
        + (["stop"] if shared is not None else []),
        "exchange": ["seat"] + (["stop"] if independent and shared is None else []),
        "stop": "unresolved" if not independent else "shared" if shared is not None else "separate",
        "intersection": intersection,
        "shared": shared,
        "heightDifference": spread,
        "range": {
            "diameter": d,
            "ray": worst["code"],
            "distance": worst["distance"][1],
            "far": worst["window"][1],
            "required": low,
            "shift": [low, high],
            "suggestion": smallest if can_extend else None,
            "currentMargin": min(b["coverage"]["margin"] for _, b in spans),
            "owner": "metrology",
            "status": "declined" if q.declined else "trial" if q.extension else "original",
        },
        "pending": PENDING,
    }


def confirmation(row):
    return work.signature({k: row[k] for k in ("source", "axis", "basis", "land", "end")})


def identify(q, body):
    files = split(q, body)
    with records._reading:
        entries = [shaft.discover(raw) for raw in files]
    if {e["diameter"] for e in entries} != {20, 32}:
        raise ValueError("请选择 Ø20 和 Ø32 各一份工件，两次上件分别评审")
    if any(abs(e["part"]["length"] - 72) > shaft.EPS for e in entries):
        raise ValueError("共用工位仅接受总长 72 mm 的实心阶梯轴")
    return entries


@shaft.record_session()
def plan(q, body, *, display=True):
    entries = identify(q, body)
    return evaluate_entries(q, entries, display)


def evaluate_entries(q, entries, display):
    parts = [prepare(q, s, e) for s, e in zip(q.parts, entries, strict=True)]
    limits, shared = common(parts)
    with fence.BUSY, TemporaryDirectory(prefix="cad-pair-") as tmp:
        runs = [
            config(q, s, p, shared, Path(tmp), display) for s, p in zip(q.parts, parts, strict=True)
        ]
    rows = [r for r, _ in runs]
    report = window.browser_numbers(
        {
            "format": FORMAT,
            "query": q.model_dump(mode="json"),
            "provisional": True,
            "source": practice.SOURCE,
            "geometry": window.SHA,
            "budget": start.BUDGET.model_dump(),
            "states": rows,
            "decision": conclusion(q, rows, limits, shared),
        }
    )
    reply = {
        "report": report,
        "fingerprint": work.signature(report),
        "confirm": [confirmation(r) for r in report["states"]],
    }
    if display:
        reply.update(data=practice.start(), views=[v for _, v in runs])
    return reply


def confirm(form, proof):
    report = proof["report"]
    if (
        report["format"] != FORMAT
        or not report["provisional"]
        or report["query"] != form.query.model_dump(mode="json")
        or form.expected != proof["fingerprint"]
        or work.signature(report) != form.expected
        or form.confirm != proof["confirm"]
        or form.confirm != [confirmation(r) for r in report["states"]]
        or len(report["states"]) != 2
        or any(not r["land"] for r in report["states"])
    ):
        raise Conflict("请核实两个工况的来源、轴向、外圆和端面后重新评审")
