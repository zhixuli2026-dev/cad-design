"""Review a removable end fence, and generate only a checked, independent candidate."""

import base64
from io import BytesIO
from threading import Lock
from zipfile import ZIP_DEFLATED, ZipFile

from . import fence_check, fence_model, fence_plan
from .engine import VERSION, digest, encoded
from .projects import Conflict

BUSY = Lock()


def plan(request):
    report, lands = fence_plan.solve(request)
    with BUSY:
        meshes = fence_check.meshes(report, lands)
    return {"report": report, "fingerprint": digest(encoded(report)), "meshes": meshes}


def generate(job):
    report, lands = fence_plan.solve(job.request)
    if digest(encoded(report)) != job.expected:
        raise Conflict("止挡条件或来源已变，请重新试算")
    if report["issues"] or not report["poses"]:
        raise ValueError("仍有未解决的几何或接口问题，不能出件")
    with BUSY:
        native, step = fence_model.build(report["reach"])
        proof = fence_check.prove(step, report, lands)
    bundle = {
        "fence.sc": native,
        "fence.step": step,
        "seed.json": fence_model.seed(),
        "study.json": encoded(report),
        "checks.json": encoded(proof),
    }
    manifest = {
        "format": "cad-design/M12-fence-candidate-1",
        "engine": VERSION,
        "parameter": "reach",
        "mm": report["reach"],
        "provisional": True,
        "sha256": {key: digest(raw) for key, raw in bundle.items()},
    }
    bundle["manifest.json"] = encoded(manifest)
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for k, v in bundle.items():
            z.writestr(k, v)
    raw = out.getvalue()
    return {
        "manifest": manifest,
        "checks": proof,
        "archive": base64.b64encode(raw).decode(),
        "sha256": digest(raw),
    }
