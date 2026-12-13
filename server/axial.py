"""One signed axial chain for Ø32 as its axis passes the return lip on the B detour."""

import re
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from math import isfinite

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt

from .assembly import relation
from .engine import digest, encoded, geometry_lock
from .route import cylinder, recipe

RULE = "H01-B-Y-v1"
GAINS = {"edge": 1, "travel": 1, "locate": -1, "length": -0.5}
OWNERS = {"edge": "量测组", "travel": "控制组", "locate": "机械组", "length": "来料图纸"}
SAMPLE = {
    "edge": (-0.20, 0.10),
    "travel": (-0.35, 0.15),
    "locate": (-0.15, 0.30),
    "length": (-0.40, 0.60),
}


def dec(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError("尺寸链输入需为有限数值")
    return Decimal(str(value))


def terms(datum):
    if datum not in ("center", "end"):
        raise ValueError("请选择中心或 +Y 端面定位")
    return [k for k in GAINS if datum == "center" or k != "length"]


def example(datum):
    rows = []
    for key in terms(datum):
        lo, hi = (-0.10, 0.20) if key == "locate" and datum == "end" else SAMPLE[key]
        rows.append({"key": key, "gain": GAINS[key], "low": lo, "high": hi, "source": "sample"})
    return {"datum": datum, "direction": "+Y", "links": rows}


def identifier(value):
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or not re.fullmatch(r"[\w .+（）()、-]+", value)
        or not any(c.isalnum() for c in value)
    ):
        raise ValueError("请填写责任方与版本或会议编号，只使用名称和简短标识")
    return value


def inputs(data):
    if (
        not isinstance(data, dict)
        or set(data) != {"direction", "datum", "links"}
        or data["direction"] != "+Y"
    ):
        raise ValueError("功能间隙从轴端指向折边，本演练仅支持总装 +Y")
    datum = data["datum"]
    expected = terms(datum)
    samples = {r["key"]: r for r in example(datum)["links"]}
    if not isinstance(data["links"], list) or len(data["links"]) > 4:
        raise ValueError("请按环给出尺寸来源")
    rows = {}
    for link in data["links"]:
        fields = {"key", "gain", "low", "high", "source"}
        project = isinstance(link, dict) and link.get("source") == "project"
        if project:
            fields.update(("owner", "reference"))
        if not isinstance(link, dict) or set(link) != fields:
            raise ValueError("每一环都需要方向、上下偏差和来源")
        k = link["key"]
        if k not in expected:
            raise ValueError("只能使用当前定位方式允许的环，端面定位不叠加长度")
        if k in rows:
            raise ValueError("同一尺寸不能重复计入")
        if dec(link["gain"]) != dec(GAINS[k]):
            raise ValueError("尺寸链方向或倍率与 +Y 定义不一致")
        if project and (
            datum != "end"
            or len(identifier(link["owner"])) > 24
            or len(identifier(link["reference"])) > 56
        ):
            raise ValueError("项目条件仅支持端面定位，责任方限 24 字，依据限 56 字")
        if link["source"] not in ("sample", "manual", "project") or (
            link["source"] == "sample" and link != samples[k]
        ):
            raise ValueError("偏差来源不符。修改演练数据后须标明手改")
        lo = dec(link["low"])
        hi = dec(link["high"])
        if (
            lo > hi
            or max(abs(lo), abs(hi)) > 2
            or any(x != x.quantize(Decimal("0.001")) for x in (lo, hi))
        ):
            raise ValueError("请核对上下偏差，限 ±2 mm，最多三位小数")
        rows[k] = {**link, "gain": GAINS[k], "low": float(lo) or 0.0, "high": float(hi) or 0.0}
    return {"datum": datum, "direction": "+Y", "links": [rows[k] for k in expected if k in rows]}


def station(edge, end, length):
    return {
        "foldY": float(edge),
        "endY": float(end),
        "length": float(length),
        "gap": float(edge - end),
    }


def verify_fold(pose):
    # Local fold patch only. The rest of the head and all installation references stay fixed.
    with geometry_lock:
        edge = pose["foldY"]
        fold = BRepPrimAPI_MakeBox(gp_Pnt(12, edge, 90), 8, 48 - edge, 4).Shape()
        shaft = cylinder(92, pose["endY"] - pose["length"], pose["length"])
        result = relation(shaft, fold)
    gap = pose["gap"]
    predicted = "interference" if gap < 0 else "contact" if gap == 0 else "separate"
    if result["status"] != predicted or abs(result["gap"] - max(gap, 0)) > 1e-6:
        raise ValueError("折边实体与尺寸链不一致，停止评价")
    return result


def evaluate(route, data):
    if not route or not route["detour"]["ok"]:
        raise ValueError("需要已采用的 Ø32 绕让路径，请先复核并采用路径")
    normalized = inputs(data)
    edge = dec(route["suggestion"]["edge"])
    half = dec(route["suggestion"]["half"])
    move = dec(route["offset"])
    target = dec(route["clearance"])
    nominal = edge + move - half
    links = normalized["links"]
    low = high = nominal
    worst = {}
    detail = []
    for row in links:
        key = row["key"]
        a, b = dec(row["low"]), dec(row["high"])
        gain = dec(row["gain"])
        x, y = sorted([a * gain, b * gain])
        low += x
        high += y
        worst[key] = a if gain > 0 else b
        detail.append(
            {
                "key": key,
                "owner": row.get("owner", OWNERS[key]),
                "min": float(x),
                "max": float(y),
                "atMin": float(worst[key]),
            }
        )
    missing = [k for k in terms(normalized["datum"]) if k not in worst]
    result = {
        "inputs": normalized,
        "rule": RULE,
        "basis": digest(encoded([RULE, recipe(route), normalized])),
        "target": float(target),
        "offset": float(move),
        "nominal": station(edge, half - move, 2 * half),
        "budget": float(nominal - target),
        "remaining": float(low - target),
        "missing": missing,
        "contributions": detail,
        "status": "unknown",
        "ok": False,
    }
    if missing:
        return result
    # At the +Y end datum, display nominal length and keep its far end out of this chain.
    length = 2 * half + worst.get("length", Decimal(0))
    end = worst["locate"] + length / 2 - move - worst["travel"]
    pose = station(edge + worst["edge"], end, length)
    if pose["gap"] != float(low):
        raise ValueError("轴端与折边坐标未闭合")
    result.update(
        minimum=float(low),
        maximum=float(high),
        worst=pose,
        solid=verify_fold(pose),
        ok=low >= target,
        status="pass"
        if low >= target
        else "interference"
        if low < 0
        else "contact"
        if low == 0
        else "short",
    )
    if low < target:
        need = (move + target - low).quantize(Decimal("0.1"), rounding=ROUND_CEILING)
        limit = (worst["locate"] + low - target).quantize(Decimal("0.001"), rounding=ROUND_FLOOR)
        lower = next(dec(r["low"]) for r in links if r["key"] == "locate")
        result["options"] = {
            "offset": float(need) if need <= 24 else None,
            "addedTravel": float((need - move) * 2) if need <= 24 else None,
            "locateHigh": float(limit) if limit >= lower else None,
        }
    return result


def stored(report):
    return {"inputs": report["inputs"], "basis": report["basis"]}


def recover(saved, route):
    if saved is None:
        return None
    report = evaluate(route, saved["inputs"])
    if not report["ok"] or stored(report) != saved:
        raise ValueError("轴向尺寸链依据变更，请重新复核")
    return report
