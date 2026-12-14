"""Compare two small boundary solids without relying on face order or screen tessellation."""

from math import hypot

from .registration import add, align, cross, dot, face, identity, matrix, mv, transpose

TOL = 1e-6


def trace(lines):
    return identity(
        sorted(sorted([[round(x * 1000000) for x in p] for p in line]) for line in lines)
    )


def compact(part):
    return {**part, "edges": {k: trace(lines) for k, lines in part["edges"].items()}}


def equivalent_edge_set(mark, others, r, t):
    inv = transpose(r)
    return trace([[mv(inv, add(point, t, -1)) for point in edge] for edge in others]) == mark


def correspondence(old, new, r, t):
    result = {}
    for f in old["planes"]:
        center = add(mv(r, f["center"]), t)
        n = mv(r, f["n"])
        hits = [
            g
            for g in new["planes"]
            if abs(g["area"] - f["area"]) < TOL
            and hypot(*add(g["center"], center, -1)) < TOL
            and hypot(*add(g["n"], n, -1)) < TOL
            and equivalent_edge_set(old["edges"][str(f["id"])], new["edges"][str(g["id"])], r, t)
        ]
        if len(hits) != 1:
            return None
        result[f["id"]] = hits[0]["id"]
    return result if len(set(result.values())) == new["count"] else None


def frames(old, new):
    if old["count"] != new["count"] or abs(old["volume"] - new["volume"]) > TOL:
        return []
    a = old["planes"][0]
    b = next((f for f in old["planes"] if hypot(*cross(a["n"], f["n"])) > 0.001), None)
    if b is None:
        return None
    solutions = []
    for f in new["planes"]:
        if abs(f["area"] - a["area"]) > TOL:
            continue
        for g in new["planes"]:
            if abs(g["area"] - b["area"]) > TOL or hypot(*cross(f["n"], g["n"])) < 0.0001:
                continue
            if abs(dot(a["n"], b["n"]) - dot(f["n"], g["n"])) > TOL:
                continue
            r = align(a["n"], b["n"], f["n"], g["n"])
            t = add(f["center"], mv(r, a["center"]), -1)
            mapping = correspondence(old, new, r, t)
            if mapping:
                solutions.append((mapping, matrix(r, t)))
    return solutions


def compare(memo, new):
    old = memo["part"]
    pairs = memo["binding"]["pairs"]
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0]
    if old["sha256"] == new["sha256"] and old == compact(new):
        state = "same"
        options = [({v["id"]: v["id"] for v in old["planes"]}, identity)]
    elif not old["edges"] or not new["edges"]:
        state = "unknown"
        options = []
    else:
        options = frames(old, new)
        if options is None:
            state = "unknown"
            options = []
        elif not options:
            state = "changed"
        elif len(options) > 1:
            state = "ambiguous"
        elif all(abs(x - y) < TOL for x, y in zip(options[0][1], identity, strict=True)):
            state = "equivalent"
        else:
            state = "frame"
    mapped = []
    for mapping, r in options:
        mapped.append(
            {"matrix": r, "pairs": [{**row, "part": mapping[row["part"]]} for row in pairs]}
        )
    flags = []
    for row in pairs:
        f = face(old, row["part"])
        matches = [p["id"] for p in new["planes"] if abs(p["area"] - f["area"]) < TOL]
        flags.append({"part": f["id"], "sameArea": matches})
    return {
        "state": state,
        "options": mapped,
        "previous": old["sha256"],
        "affected": flags,
        "deltaVolume": round(new["volume"] - old["volume"], 8),
    }
