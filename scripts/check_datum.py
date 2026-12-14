"""Offline audit of the V0.30 synthetic fixtures, with no service, mesh, solver or CAD kernel."""

import json
import re
from math import dist

from . import check_passage as prior
from .check_locator import check_receipt, fingerprint, near
from .check_practice import require, signed

ROOT = prior.ROOT.parent / "v030"
FRAME = [0, -1, 0, 12, 1, 0, 0, -5, 0, 0, 1, 2]


def transform(m, p, *, normal=False):
    return tuple(
        round(sum(m[i + j] * p[j] for j in range(3)) + (0 if normal else m[i + 3]), 8)
        for i in (0, 4, 8)
    )


def shell(raw):
    # Deliberately covers only the single-loop, straight, planar samples in this repository.
    text = re.sub(r"\s+", "", raw.decode("ascii"))
    require(text.count("=MANIFOLD_SOLID_BREP(") == 1 and "SI_UNIT(.MILLI.,.METRE.)" in text, "STEP")
    items = dict(re.findall(r"#(\d+)=([^;]+);", text))

    def refs(i, kind):
        require(items[i].startswith(kind + "("), kind)
        return re.findall(r"#(\d+)", items[i])

    def xyz(i, kind):
        require(items[i].startswith(kind + "("), kind)
        return tuple(float(x) for x in items[i].split("(")[2].split(")")[0].split(","))

    faces = next(i for i, s in items.items() if s.startswith("CLOSED_SHELL("))
    points = set()
    marks = {}
    for k, face in enumerate(refs(faces, "CLOSED_SHELL"), 1):
        boundary, surface = refs(face, "ADVANCED_FACE")
        (placement,) = refs(surface, "PLANE")
        _, normal, _ = refs(placement, "AXIS2_PLACEMENT_3D")
        sign = -1 if items[face].endswith(".F.)") else 1
        n = tuple(sign * v for v in xyz(normal, "DIRECTION"))
        (loop,) = refs(boundary, "FACE_BOUND")
        lines = []
        for segment in refs(loop, "EDGE_LOOP"):
            (edge,) = refs(segment, "ORIENTED_EDGE")
            a, b, curve = refs(edge, "EDGE_CURVE")
            line, *_ = refs(curve, "SURFACE_CURVE")
            refs(line, "LINE")
            pair = []
            for v in (a, b):
                (vertex,) = refs(v, "VERTEX_POINT")
                p = xyz(vertex, "CARTESIAN_POINT")
                points.add(p)
                pair.append([round(x * 1e6) for x in p])
            lines.append(sorted(pair))
        marks[k] = (signed(sorted(lines)), n, lines)
    return points, marks


def surfaces(raw, part):
    points, marks = shell(raw)
    require(part["count"] == len(marks) == len(part["planes"]), "planes")
    for row in part["planes"]:
        i = row["id"]
        sha, n, lines = marks[i]
        require(sha == part["edges"][str(i)], "edges")
        require(dist(row["n"], n) < 1e-10, "normal")
        for pair in lines:
            for q in pair:
                near(sum((x / 1e6 - c) * v for x, c, v in zip(q, row["center"], n, strict=True)), 0)
    return points


def poses(data, fixed, request, name):
    result = data["result"]
    source = request["source"]
    part = data["part"]
    p = request["pose"]
    key = signed({"source": source, "fixed": fixed, "part": part})
    require(key == result["basis"], "binding")
    check_receipt(result, "solution")
    require(
        result["state"] == "located"
        and result["free"] == 0
        and result["rank"] == 3
        and not result["issues"],
        "rank",
    )
    require(
        data["binding"]
        == {**result["selection"], "confirmed": True, "basis": key, "solution": result["solution"]},
        "consent",
    )
    require(result["selection"]["seed"] == {**p, "x": 70, "y": 24, "z": 31, "rz": 0}, "seed")
    require(result["pose"] == {k: p[k] for k in ("x", "y", "z", "rx", "ry", "rz")}, "position")
    ledge = name == "ledge"
    ids = (1, 3, 5) if ledge else (4, 1, 6)
    expected = (10.35, -10.65, 1) if ledge else (10.35, -17, -10)
    pairs = result["selection"]["pairs"]
    for pid, bid, direction, d, row, pair in zip(
        ids, (5, 2, 6), (-1, -1, 1), expected, result["rows"], pairs, strict=True
    ):
        rule = ("反向" if direction == -1 else "同向") + f"偏置 {d} mm"
        require(pair == {"part": pid, "base": bid, "rule": rule}, "pair")
        require(
            row
            == {
                "part": pid,
                "base": bid,
                "sign": direction,
                "offset": d,
                "normalError": 0,
                "residual": 0,
                "role": "datum",
            },
            "residual",
        )
        a = next(f for f in part["planes"] if f["id"] == pid)
        b = next(f for f in fixed["planes"] if f["id"] == bid)
        world = transform(result["matrix"], a["center"])
        n = transform(result["matrix"], a["n"], normal=True)
        require(n == tuple(direction * x for x in b["n"]), "direction")
        near(sum((x - y) * v for x, y, v in zip(world, b["center"], b["n"], strict=True)), d)


def verify(files, name):
    old = "resize" if name == "ledge" else "keep"
    sample = prior.read(prior.ROOT / (old + ".zip"))
    prior.verify(sample, 26.3 if old == "resize" else 27)
    comp = prior.comparable(files)
    for k, original in prior.comparable(sample).items():
        if k not in ("reopen.json", "passage.json"):
            require(comp[k] == original, "unchanged " + k)
    saved = json.loads(sample["passage.json"])
    record = json.loads(sample["reopen.json"])
    proof = json.loads(files["passage.json"])
    view = proof["review"]
    ticket = json.loads(files["reopen.json"])
    for item, field in ((ticket, "checksum"), (proof, "receipt"), (view, "preview")):
        check_receipt(item, field)
    r = view["registration"]
    req = view["request"]
    info = view["boundary"]
    fixed = r["fixed"]
    part = r["part"]
    require(
        fixed["sha256"] == fingerprint(files["base.step"])
        and fixed["bounds"] == [-36, -24, 20, 36.65, 24, 30],
        "fixed frame",
    )
    require(proof == {**saved, "review": view, "receipt": proof["receipt"]}, "station")
    old_view = saved["review"]
    require(
        view
        == {
            **old_view,
            "request": req,
            "registration": r,
            "preview": view["preview"],
            "boundary": info,
        },
        "sweep",
    )
    require(
        ticket
        == {
            **record,
            "format": "cad-design/passage-input-2",
            "previous": proof["receipt"],
            "datum": {"part": part, "binding": r["binding"]},
            "checksum": ticket["checksum"],
            "request": {**record["request"], "pose": req["pose"], "edition": req["edition"]},
        },
        "handoff",
    )
    path = (ROOT if name == "frame" else prior.ROOT) / (name + ".step")
    raw = path.read_bytes()
    require(info["sha256"] == part["sha256"] == req["pose"]["sha256"] == fingerprint(raw), "step")
    points = surfaces(raw, part)
    old_points = shell(
        (prior.ROOT / ("ledge.step" if name == "ledge" else "elbow.step")).read_bytes()
    )[0]
    prev = old_view["boundary"]
    if name == "frame":
        prev_receipt = json.loads(prior.read(ROOT / "elbow.zip")["passage.json"])["receipt"]
        require(
            r["reference"] == prev_receipt
            and r["history"]["state"] == "frame"
            and r["history"]["previous"] == prev["sha256"]
            and r["history"]["options"] == [{"matrix": FRAME, "pairs": r["binding"]["pairs"]}],
            "remap",
        )
        require(points == {transform(FRAME, x) for x in old_points}, "frame")
        require(
            req
            == {
                **old_view["request"],
                "edition": "R3",
                "pose": {
                    **old_view["request"]["pose"],
                    "x": 36.2,
                    "y": 12,
                    "z": 28,
                    "rz": 0,
                    "sha256": fingerprint(raw),
                },
            },
            "revision",
        )
        expected = {
            **prev,
            "size": [1.2, 16, 17],
            "local": [10.8, -5, 2, 12, 11, 19],
            "sha256": fingerprint(raw),
            "bytes": len(raw),
            "matrix": [1, 0, 0, 36.2, 0, 1, 0, 12, 0, 0, 1, 28],
        }
    else:
        require(
            req == old_view["request"] and r["history"] is None and r["reference"] is None,
            "original",
        )
        expected = prev
    require(info == expected and r["result"]["matrix"] == info["matrix"], "transform")
    require(part["bounds"] == info["local"] and part["volume"] == info["volume"], "part")
    require(
        {transform(info["matrix"], p) for p in points}
        == {transform(prev["matrix"], p) for p in old_points},
        "vertices",
    )
    poses(r, fixed, req, name)
    return proof


def examples(cases):
    for k, free in [("single", 3), ("double", 1), ("full", 0), ("repeat", 0)]:
        q = cases[k]
        check_receipt(q, "solution")
        require(q["free"] == free and q["state"] == ("partial" if free else "located"), "degrees")
    require(cases["repeat"]["rows"][-1]["role"] == "redundant", "redundancy")
    for k, i, why in [("direction", 2, "orientation"), ("offset", 3, "offset")]:
        q = cases[k]
        check_receipt(q, "solution")
        require(
            q["state"] == "conflict" and q["issues"] == [{"index": i, "reason": why}], "conflict"
        )
    old = shell((prior.ROOT / "ledge.step").read_bytes())[0]
    new = shell((ROOT / "symmetric.step").read_bytes())[0]
    solutions = cases["symmetric"]
    matrices = {tuple(s["matrix"]) for s in solutions["options"]}
    require(solutions["state"] == "ambiguous" and len(matrices) == 4, "ambiguity")
    for matrix in matrices:
        require({transform(matrix, p) for p in old} == new, "fit")
        a, b, c, _, d, e, f, _, g, h, i, _ = matrix
        near(a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g), 1)
    depths = {"delta": -8 * 1.2 * 0.01, "plain": 8 * 1.2 * 14}
    original = shell((ROOT / "frame.step").read_bytes())[0]
    for file, volume in depths.items():
        q = cases[file]
        require(q["state"] == "changed" and not q["options"], "shape")
        near(q["deltaVolume"], volume)
        shape = shell((ROOT / (file + ".step")).read_bytes())[0]
        require(
            (shape == {(x, y, 16.01 if z == 16 else z) for x, y, z in original})
            if file == "delta"
            else (len(shape) == 8 and {z for _, _, z in shape} == {2, 19}),
            "notch",
        )
    q = cases["wrong"]
    check_receipt(q, "preview")
    require(
        q["boundary"]["bounds"] == [70, 24, 31, 71.2, 34, 33]
        and q["after"]["width"] == 27
        and q["before"]["state"] == "clear"
        and q["after"]["minimum"] > 19
        and "registration" not in q
        and q["advice"] == "keep",
        "wrong position",
    )


def main():
    examples(json.loads((ROOT / "cases.json").read_bytes()))
    reports = {}
    for key in ("ledge", "elbow", "frame", "web-datum"):
        report = verify(prior.read(ROOT / (key + ".zip")), "elbow" if key == "web-datum" else key)
        reports[key] = report
        q = report["review"]
        print(key, report["receipt"][:12], q["after"]["width"], q["after"]["minimum"])
    require(reports["elbow"] == reports["web-datum"], "browser")
    require(
        (ROOT / "reopen.json").read_bytes() == prior.read(ROOT / "web-datum.zip")["reopen.json"],
        "handoff",
    )


if __name__ == "__main__":
    main()
