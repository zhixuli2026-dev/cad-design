"""Study detachable pressure screws in a temporary assembly. No writes to project or inventory."""

import base64
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from . import fence, retainer_check, retainer_model, retainer_plan
from .engine import VERSION, digest, encoded
from .projects import Conflict


def plan(req):
    report, _, _ = retainer_plan.solve(req)
    with fence.BUSY:
        meshes = retainer_check.preview(report, req.setup)
    return {"report": report, "fingerprint": digest(encoded(report)), "meshes": meshes}


def generate(job, *, progress=None):
    req = job.request
    report, study, lands = retainer_plan.solve(req)
    if digest(encoded(report)) != job.expected:
        raise Conflict("止挡固定条件已变，请重新试算")
    if report["issues"]:
        raise ValueError("固定、装入或工具条件未满足，停止出件")
    # Also require a fresh independent regeneration of the untouched source candidate.
    if progress:
        progress("fence")
    source = fence.generate(req.parent)
    if progress:
        progress("parts")
    with fence.BUSY:
        jaw, jaw_step = retainer_model.jaw(study["reach"])
        pin, pin_step = retainer_model.screw(req.setup.length)
        if progress:
            progress("checking")
        checks = retainer_check.prove(study, report, lands, req.setup, pin_step, jaw_step)
    files = {
        "original.zip": base64.b64decode(source["archive"]),
        "jaw.sc": jaw,
        "jaw.step": jaw_step,
        "screw.sc": pin,
        "screw.step": pin_step,
        "jaw-seed.json": retainer_model.jaw_seed(),
        "screw-seed.json": retainer_model.screw_seed(),
        "study.json": encoded(report),
        "checks.json": encoded(checks),
    }
    manifest = {
        "format": "cad-design/M12-retainer-candidate-1",
        "engine": VERSION,
        "provisional": True,
        "jaw": source["checks"]["placement"],
        "screwCount": 2,
        "stem": req.setup.length,
        "sha256": {k: digest(v) for k, v in files.items()},
    }
    files["manifest.json"] = encoded(manifest)
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    payload = out.getvalue()
    return {
        "sha256": digest(payload),
        "archive": base64.b64encode(payload).decode(),
        "checks": checks,
        "manifest": manifest,
    }
