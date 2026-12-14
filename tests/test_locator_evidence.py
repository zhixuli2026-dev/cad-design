"""Tamper tests for fixed public evidence, including files with recomputed checksums."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from scripts import check_locator as audit
from scripts.check_practice import signed
from server import locator
from server.projects import Conflict


def sample():
    return json.loads((audit.ROOT / "locator-cases.json").read_bytes())["valid"]


def test_readback():
    audit.main()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("plan.capacity", 0.0331),
        ("plan.maxSpacing", 22.8),
        ("plan.minSpacing", 12.7),
        ("plan.bound.yaw", 0.13),
        ("plan.setup.permission", "modify"),
        ("transforms.setting1", [1, 0, 0, 36.65, 0, 1, 0, 11, 0, 0, 1, 22]),
        ("proof.placements.1.contacts.carrier.path", []),
        ("proof.placements.0.contacts.base.area", 23.9),
        ("proof.placements.0.checks.driver0.lower", -0.1),
        ("proof.channels.P02.setting1.gap", 30),
        ("pending", []),
        ("preload", False),
    ],
)
def test_resigned(path, value):
    r = sample()
    node = r
    *items, key = path.split(".")
    for part in items:
        node = node[int(part) if part.isdigit() else part]
    node[key] = value
    for data, field in [(r["plan"], "preview"), (r, "receipt")]:
        data.pop(field)
        data[field] = signed(data)
    with pytest.raises(ValueError):
        audit.verify_case("valid", r)


@pytest.mark.parametrize(
    "member",
    ["block.sc", "block.step", "decision.json", "carrier.step", "setting.json", "unexpected"],
)
def test_repacked(member):
    with ZipFile(audit.ROOT / "setting.zip") as z:
        files = {n: z.read(n) for n in z.namelist() if n != "manifest.json"}
    if member in {"block.step", "block.sc", "setting.json"}:
        with ZipFile(audit.ROOT / "setting-revised.zip") as alt:
            files[member] = alt.read(member)
    else:
        files[member] = files.get(member, b"") + b" "
    stream = BytesIO()
    with ZipFile(stream, "w") as z:
        for k, b in files.items():
            z.writestr(k, b)
        z.writestr("manifest.json", json.dumps({k: audit.fingerprint(b) for k, b in files.items()}))
    with pytest.raises(ValueError):
        audit.inspect_package(stream, sample())


def test_live_verdict():
    def check(r):
        return locator.verdict(
            r["plan"], r["proof"], {"neighbors": [{}]}, {"stop": None, "points": [0, 1]}, True
        )

    assert check(sample()) == ("conditional", [])
    r = sample()
    r["proof"]["placements"][1]["checks"].pop("shank0")
    with pytest.raises(Conflict):
        check(r)
    r = sample()
    r["proof"]["channels"]["P01"].pop("setting1")
    with pytest.raises(Conflict):
        check(r)
    r = sample()
    r["proof"]["placements"][1]["contacts"]["base"]["path"][1]["status"] = "unknown"
    with pytest.raises(Conflict):
        check(r)
    r = sample()
    r["plan"]["bound"] = None
    with pytest.raises(Conflict):
        check(r)
    r = sample()
    r["proof"]["placements"][1]["checks"]["driver1"]["lower"] = -0.1
    r["proof"]["channels"]["P01"]["setting0"]["lower"] = 0
    r["proof"]["between"]["status"] = "contact"
    assert check(r) == ("review", ["clearance", "pair", "sight"])
