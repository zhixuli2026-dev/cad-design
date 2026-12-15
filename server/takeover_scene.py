"""Reopen the issued, placed STEP bodies. Only derived display meshes are cached."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.TopAbs import TopAbs_SOLID

from .chain_check import mesh
from .engine import EngineError, digest
from .inspection import parts
from .mechanism_geometry import read, solid_info
from .metrology_source import unpack
from .projects import Conflict

HARDWARE = {"frame", "anchor0", "anchor1", "pad", "bridge", "cap0", "cap1", "end"}


def check(ok):
    if not ok:
        raise Conflict("原保持工作位与安装基准不一致，无法定位零件")


def identify(solids, state, port):
    """Use the original working coordinates, never the ordering inside a STEP file."""
    seat = state["interface"]
    radius = max(row[2] for row in seat["rings"])
    z = seat["z"]
    lo, hi = seat["limits"]
    expected = {k: port[k] for k in ("base", "carrier", "head", "jaw", "seat")}
    expected["shaft"] = [-radius, lo, z - radius, radius, hi, z + radius]
    expected.update({k: state["geometry"][k] for k in sorted(HARDWARE)})
    check(len(solids) == 24)
    values = [solid_info(s) for s in solids]
    names = {}
    for key, goal in expected.items():
        hits = [
            i
            for i, a in enumerate(values)
            if all(abs(x - y) < 0.0001 for x, y in zip(a[: len(goal)], goal, strict=True))
        ]
        check(len(goal) in {6, 7} and len(hits) == 1 and hits[0] not in names)
        names[hits[0]] = key
    remaining = sorted((i for i in range(len(solids)) if i not in names), key=values.__getitem__)
    # The surrounding fasteners and neighbor remain visible but carry no inferred part identity.
    for n, i in enumerate(remaining):
        names[i] = f"context-{n}"
    return {key: solids[i] for i, key in names.items()}, {
        key: values[i][:6] for i, key in names.items()
    }


def placed(raw, source, memo, *, fresh=False):
    files = unpack(raw, source["sha256"])
    proof = json.loads(files["holding.json"])["proof"]
    mount = unpack(files["mounting.zip"], proof["report"]["sourceSha256"])
    interfaces = {
        x["diameter"]: x["interface"]
        for x in json.loads(mount["mounting.json"])["proof"]["report"]["states"]
    }
    scope = source["sha256"]
    ticket = memo.begin(scope, fresh)
    views = {}
    boxes = {}
    reuse = []
    pending = {}
    with TemporaryDirectory(prefix="cad-reopen-") as tmp:
        for state in proof["report"]["states"]:
            d = state["diameter"]
            buf = files[f"held-{d}.step"]
            sha = digest(buf)
            ref = next(s for s in source["states"] if s["diameter"] == d)
            check(sha == ref["heldSha256"])
            saved = memo.get(scope, ticket, sha)
            if saved is not None:
                reuse.append(d)
            else:
                try:
                    at = memo.clock()
                    body = read(Path(tmp), f"assembly-{d}.step", buf)
                    nodes, limits = identify(list(parts(body, TopAbs_SOLID)), state, interfaces[d])
                    saved = {"limits": limits, "meshes": {k: mesh(v) for k, v in nodes.items()}}
                    pending[sha] = (at, saved)
                except (OSError, RuntimeError, KeyError, TypeError, ValueError, EngineError) as exc:
                    raise Conflict("无法复原保存的工作位，请重新核对上游版本") from exc
            views[str(d)] = saved["meshes"]
            boxes[str(d)] = saved["limits"]
    memo.publish(scope, ticket, pending)
    return {**proof, "views": views, "reused": sorted(reuse)}, boxes
