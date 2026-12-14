"""Re-read the service's sealed packages. No upload, extraction or execution of native files."""

import json
from io import BytesIO
from math import isfinite
from zipfile import BadZipFile, ZipFile

from . import fence, fence_check, fence_model, retainer_check, retainer_exports, retainer_plan
from .engine import EngineError, digest, encoded
from .storage import ObjectUnavailable


def require(ok):
    if not ok:
        raise ValueError("交付文件与该版设计不一致")


def component(items, name, amount, geometry, poses):
    key = "stem" if name == "screw" else "reach"
    with ZipFile(BytesIO(items[name + ".sc"])) as archive:
        docs = [row for row in archive.infolist() if row.filename == "document.json"]
        require(len(docs) == 1 and 0 < docs[0].file_size <= 2 * 1024**2)
        raw = archive.read(docs[0])
    doc = json.loads(raw)
    user = [row for row in doc["params"] if row["model"] is False]
    require(doc["units"] == "mm" and len(user) == 1)
    arg = user[0]
    require(arg["unit"] == "mm" and arg["name"] == key and arg["expr"].endswith(" mm"))
    value = float(arg["expr"][:-3])
    require(isfinite(value) and value == amount)
    return {
        "step": digest(items[name + ".step"]),
        "document": digest(raw),
        "parameter": key,
        "value": value,
        "volume": geometry["volume"],
        "bounds": geometry["bounds"],
        "poses": poses,
    }


def verify(payload, value, request):
    """Prove solids and placement again, including the intermediate blank and both fasteners."""
    try:
        outer, parent = retainer_exports.verified_zip(payload, value)
        report, source, lands = retainer_plan.solve(request)
        require(not report["issues"] and encoded(report) == outer["study.json"])
        require(
            encoded(source) == parent["study.json"] and parent["seed.json"] == fence_model.seed()
        )
        with fence.BUSY:
            blank = fence_check.prove(parent["fence.step"], source, lands)
            final = retainer_check.prove(
                source, report, lands, request.setup, outer["screw.step"], outer["jaw.step"]
            )
        require(encoded(blank) == parent["checks.json"] and encoded(final) == outer["checks.json"])
        screws = final["screws"]
        require(len(screws) == 2 and [s["name"] for s in screws] == ["A", "B"])
        mounting = [blank["placement"]]
        fasteners = [{"rotateZ": 0, "translate": s["xyz"]} for s in screws]
        r = report["reach"]
        return {
            "parent": digest(parent["study.json"]),
            "parts": {
                "fence": component(parent, "fence", r, blank, mounting),
                "jaw": component(outer, "jaw", r, final["jaw"], mounting),
                "screw": component(outer, "screw", request.setup.length, final["screw"], fasteners),
            },
            "thread": final["threadRepresentation"],
            "neighbor": [s["toolToNeighbor"] for s in screws],
        }
    except (
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
        ArithmeticError,
        RuntimeError,
        EngineError,
        BadZipFile,
        EOFError,
    ) as exc:
        raise ObjectUnavailable("模型、安装或固定检查与该版不一致") from exc
