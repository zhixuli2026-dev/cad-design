"""Mutations rebuild the checksums first so independent geometry and scope checks are exercised."""

import json

import pytest

from scripts import check_passage as check
from scripts.check_practice import signed


def test_packages():
    check.main()


@pytest.mark.parametrize(
    "key",
    [
        "matrix",
        "placement",
        "scope",
        "volume",
        "entry",
        "coverage",
        "gap",
        "finger",
        "receipt",
        "ticket",
        "origin",
    ],
)
def test_corruption(key):
    data = check.read(check.ROOT / "resize.zip")
    proof = json.loads(data["passage.json"])
    review = proof["review"]
    handoff = json.loads(data["reopen.json"])
    if key == "matrix":
        review["boundary"]["matrix"][5] = -1
    elif key == "placement":
        review["boundary"]["bounds"][1] += 1.0
    elif key == "scope":
        review["request"]["locked"] = True
    elif key == "volume":
        review["before"]["exit"]["pose"]["volume"] = 0.5
    elif key == "entry":
        review["before"]["entry"]["progress"] = [0.05, 0.051]
    elif key == "coverage":
        proof["checks"].pop("leg-0")
    elif key == "gap":
        proof["channels"]["P02"]["lower"] = 0
    elif key == "finger":
        review["after"]["rows"]["jaw0"]["openProtected"]["gap"] = 0
    elif key == "receipt":
        proof["saddle"] = "0" * 64
    elif key == "ticket":
        handoff["request"]["design"]["width"] = "27"
    else:
        data["base.step"] = data["saddle.step"]

    def seal(v, k):
        v[k] = signed({a: b for a, b in v.items() if a != k})

    seal(review, "preview")
    seal(proof, "receipt")
    handoff["previous"] = proof["receipt"]
    seal(handoff, "checksum")
    data["passage.json"] = json.dumps(proof).encode()
    data["reopen.json"] = json.dumps(handoff).encode()
    with pytest.raises(ValueError):
        check.verify(data, 26.3)


@pytest.mark.parametrize(
    "change", ["omit", "clearance", "wrong_part", "blocked_lane", "foreign", "datum"]
)
def test_delivery_requires_full_checks(change):
    from server.passage import deliver
    from server.projects import Conflict

    files = check.read(check.ROOT / "resize.zip")
    proof = json.loads(files["passage.json"])
    review = proof["review"]
    record = json.loads(files["change.json"])
    origin = json.loads(files["setting.json"])
    report = json.loads(files["saddle.json"])
    raw = (check.ROOT / "ledge.step").read_bytes()
    evidence = {
        "boundary": review["boundary"],
        "motion": review["after"],
        "checks": proof["checks"],
        "channels": proof["channels"],
    }

    def send():
        return deliver(
            {"raw": raw, "preview": review}, {"boundary": evidence}, report, record, origin
        )

    assert send()[1]["reopen.json"] == files["reopen.json"]
    if change == "omit":
        evidence["checks"].pop("head")
    elif change == "clearance":
        evidence["checks"]["base"]["lower"] = 0
    elif change == "wrong_part":
        evidence["motion"] = review["before"]
    elif change == "blocked_lane":
        evidence["channels"]["P01"]["safe"] = False
    elif change == "foreign":
        raw = (check.ROOT / "elbow.step").read_bytes()
    else:
        origin["plan"]["spacing"] = 20
    with pytest.raises(Conflict):
        send()


def test_mixed_rotation():
    """Check a general placement by sequentially rotating each vertex, separate from the worker."""
    from itertools import product
    from math import cos, radians, sin

    from server.incoming import inspect_boundary

    files = check.read(check.ROOT / "keep.zip")
    plan = json.loads(files["saddle.json"])["plan"]
    p = json.loads(files["setting.json"])["plan"]
    req = json.loads(files["reopen.json"])["request"]
    req["pose"].update(x=76, y=11, z=32, rx=15, ry=-35, rz=65)
    q = {"saddle": plan, "setting": p, "request": req, "manual": None, "gap": 0.1, "mode": "auto"}
    item = inspect_boundary((check.ROOT / "elbow.step").read_bytes(), q)["review"]
    assert item["advice"] == "keep"

    def rotate(x, y, a):
        return (x * cos(a) - y * sin(a), x * sin(a) + y * cos(a))

    def apply(x, y, z):
        y, z = rotate(y, z, radians(15))
        z, x = rotate(z, x, radians(-35))
        x, y = rotate(x, y, radians(65))
        return x + 76, y + 11, z + 32

    pts = [
        apply(x, y, z)
        for (x, z), y in product(((8, 0), (16, 0), (16, 17), (0, 17), (0, 14), (8, 14)), (0, 1.2))
    ]
    assert item["boundary"]["bounds"] == pytest.approx(
        [op(pt[k] for pt in pts) for op in (min, max) for k in range(3)], abs=1e-6
    )
    m = item["boundary"]["matrix"]
    for point in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (8, 1.2, 14)):
        target = [sum(m[row * 4 + k] * u for k, u in enumerate((*point, 1))) for row in range(3)]
        assert apply(*point) == pytest.approx(target, abs=1e-9)
