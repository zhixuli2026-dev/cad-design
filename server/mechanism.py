"""Continue a pinned review as a two-state assembly without assuming a different head."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator

from . import batch_plan as batch
from . import changeover, fence, fence_model, mechanism_geometry, retainer_model, shaft
from . import fence_plan as fp
from . import retainer_plan as rp
from .chain_plan import Input
from .datum import Sha
from .engine import VERSION, digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .station_start import BUDGET
from .workpiece_change import signature

FORMAT = "cad-design/M12-assembly-1"
Group = Literal["common", "20", "32"]
Reach = Annotated[float, Field(strict=True, ge=4, le=20)]


class Spec(Input):
    review: Ref
    drives: dict[Group, Reach]
    mode: Literal["separate", "together"]
    tool: float = Field(strict=True)

    @field_validator("drives")
    @classmethod
    def precision(cls, values):
        if any(v != round(v, 3) for v in values.values()):
            raise ValueError("止挡外伸限 0.001 mm 步距")
        return values

    @field_validator("tool")
    @classmethod
    def socket(cls, v):
        if v not in (13, 11.5):
            raise ValueError("本例只可比较 Ø13 和 Ø11.5 的工具外廓")
        return v


class Open(Input):
    review: Ref
    identity: UUID | None


class Save(Input):
    operation: UUID
    base: Ref | None
    spec: Spec
    expected: Sha
    note: str = Field(min_length=1, max_length=160)

    @field_validator("note")
    @classmethod
    def plain(cls, text):
        if not text.isprintable():
            raise ValueError("请用单行文字记录接手事项")
        return text


def stable(v):
    if isinstance(v, float):
        return round(v, 6)
    if isinstance(v, dict):
        return {k: stable(x) for k, x in v.items()}
    if isinstance(v, list):
        return [stable(x) for x in v]
    return v


def drivers(report, overrides):
    d = report["decision"]
    if d["outcome"] not in ("conditional", "range") or d["stop"] not in ("shared", "separate"):
        raise Conflict("原评审仍有安装、定位或测量路径问题，请先回到方案核对")
    groups = {}
    for s in sorted(report["states"], key=lambda r: r["diameter"]):
        key = "common" if d["stop"] == "shared" else str(s["diameter"])
        limits = d["intersection"] if key == "common" else s["limits"]
        reach = overrides.get(key, s["reach"])
        if not limits or reach is None or not limits[0] <= reach <= limits[1]:
            raise ValueError(
                f"Ø{s['diameter']} 的外伸必须在 {limits[0]} 至 {limits[1]} mm 内，不能越过原约束"
            )
        if s["terms"].get("reach", reach) != reach:
            raise Conflict("不得改写原委托的固定外伸")
        group = groups.setdefault(
            key,
            {"limits": limits, "start": s["reach"], "value": reach, "uses": [], "frozen": False},
        )
        group["uses"].append(s["diameter"])
        group["frozen"] |= "reach" in s["terms"] or limits[0] == limits[1]
    if overrides and overrides.keys() != groups.keys():
        raise Conflict("外伸驱动与原评审的共用或换型方式不符")
    return groups


def install(report, row, reach, setup):
    q = report["query"]
    trial = shaft.Trial(
        source=report["source"],
        sha256=row["source"],
        basis=row["basis"],
        diameter=row["diameter"],
        target=row["land"]["key"],
        datumKey=row["end"]["key"],
        offset=0,
        pitch=q["pitch"],
        microns=q["microns"],
        screen=q["screen"],
        mode="extend",
        delta=q["extension"],
    )
    req = fp.Ask(
        trial=trial,
        checksum=shaft.evaluate(trial)["checksum"],
        access="both",
        budget=BUDGET,
        end=row["end"]["key"],
        reach=reach,
    )
    study, lands = fp.solve(req)
    poses = study["poses"]
    # Range is external. Check seating, hits and every mechanical prerequisite independently
    # even when the conventional single-station workflow would stop at a range fault.
    if (
        len(poses) != 4
        or set(study["issues"]) - {"range"}
        or study["slack"] < 0
        or study["target"] != row["land"]
        or study["options"][study["selected"]]["end"] != row["end"]
        or any(
            p["support"]["state"] != "seated"
            or abs(p["midY"]) > 8 + fp.EPS
            or any(b["hit"] != "target" or b["name"] != row["land"]["name"] for b in p["rays"])
            for p in poses[:3]
        )
        or poses[3]["support"]["state"] in ("edge", "interference")
    ):
        raise Conflict("外伸改变后无法保持支承、行程或测量段，不能继续装配")
    parent = fp.Generate(request=req, expected=digest(encoded(study)))
    joint = rp.interface(study, rp.Ask(parent=parent, setup=setup))
    return study, lands, joint


def tooling(q):
    return rp.Setup(
        length=11,
        diameter=q.tool,
        setback=12,
        drop=33,
        drive=q.mode,
        advance=3,
        spread=200,
        relief=0.6,
        thread=True,
    )


def build_state(q, report, row, groups, files, *, display, export):
    setup = tooling(q)
    d = row["diameter"]
    key = "common" if "common" in groups else str(d)
    study, lands, joint = install(report, row, groups[key]["value"], setup)
    if export and joint["issues"]:
        raise Conflict("装卸空间不足，先调整工具或操作次序")
    with fence.BUSY:
        checks, vis = mechanism_geometry.build(
            study, lands, joint, setup, key, files, display, export
        )
    result = {
        "diameter": d,
        "group": key,
        "seatStep": row["seatStep"],
        "startY": row["midY"],
        "startSlack": row["slack"],
        "axial": study,
        "joint": joint,
        "checks": stable(checks),
    }
    return result, vis


def assemble(q, report, proof, groups, rows, views):
    common = "common" in groups
    blocked = any(r["joint"]["issues"] for r in rows)
    if not common and report["query"]["oneStop"]:
        raise Conflict("原委托不允许分挡")
    package = {
        "format": FORMAT,
        "engine": VERSION,
        "provisional": True,
        "production": False,
        "spec": q.model_dump(mode="json"),
        "origin": proof["fingerprint"],
        "head": report["decision"],
        "mechanical": "blocked" if blocked else "checked",
        "groups": groups,
        "states": rows,
        "seeds": {k: digest(v) for k, v in seeds().items()},
        "inventory": {
            "common": ["base", "carrier", "head", "neighbor"] + (["stop-common"] if common else []),
            "exchange": ["seat-20", "seat-32"] + ([] if common else ["stop-20", "stop-32"]),
            "perStop": {"jaw": 1, "screw": 2},
            "screwCount": len(groups) * 2,
            "inactive": ["blank", "tool"],
            "external": ["head", "neighbor", "shaft"],
        },
        "pending": [
            "workpiece-restraint",
            "socket-spec",
            "thread-strength",
            "full-change-path",
            "seat-fastening",
            "material",
            "calibration",
            "metrology-release",
            "production-release",
        ],
    }
    package = changeover.browser_numbers(package)
    result = {"report": package, "fingerprint": signature(package)}
    if views:
        result["views"] = views
    return result


def design(q, report, proof, *, display, export):
    groups = drivers(report, q.drives)
    rows = []
    views = []
    files = {}
    for row in report["states"]:
        state, vis = build_state(q, report, row, groups, files, display=display, export=export)
        rows.append(state)
        if display:
            views.append(vis)
    return assemble(q, report, proof, groups, rows, views), files


def seeds():
    return {
        "jaw-seed.json": retainer_model.jaw_seed(),
        "blank-seed.json": fence_model.seed(),
        "screw-seed.json": retainer_model.screw_seed(),
    }


def verify_source(q, value, body):
    original = batch.Accept.model_validate(value["form"])
    proof = batch.plan(original.query, body, display=False)
    batch.confirm(original, proof)
    if proof != value["proof"] or str(original.operation) != str(q.review.id):
        raise Conflict("原件或计算与评审版本不一致")
    return proof


@shaft.record_session()
def calculate(q, value, body, *, display=True, export=False):
    proof = verify_source(q, value, body)
    return design(q, proof["report"], proof, display=display, export=export)
