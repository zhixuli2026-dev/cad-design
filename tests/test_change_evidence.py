"""Independent replay guards, including substituted artifacts with recalculated hashes."""

import json
from io import BytesIO
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from scripts import check_changes as audit
from scripts.check_practice import signed
from server import change_plan
from server.engine import encoded


def test_all_changes():
    audit.main()


@pytest.mark.parametrize(
    ("dotted", "value"),
    [
        ("revision.control.lockSpacing", False),
        ("revision.control.gap", 0),
        ("revision.gaps.1", 2.66),
        ("revision.effects.carrier", "edit"),
        ("revision.before.block.step", "5" * 64),
        ("revision.room", 2.6),
        ("revision.parent", "a" * 64),
        ("revision.oldLand", 6),
        ("revision.fromReceipt", "a" * 64),
        ("proof.placements.0.contacts.base.area", 20),
        ("proof.placements.1.contacts.carrier.path.0.exactGap", 2.7),
        ("proof.placements.1.checks.driver1.lower", 0),
        ("proof.channels.P01.setting1.safe", False),
        ("plan.bound.yaw", 0.1999),
        ("plan.capacity", 0.0340),
        ("transforms.setting0.7", -7.5),
        ("pending", []),
        ("preload", False),
    ],
)
def test_rewritten(dotted, value):
    base = audit.read(audit.BASE / "setting-web.zip", True)
    parent = audit.read(audit.ROOT / "reshape.zip")
    files = audit.read(audit.ROOT / "next.zip")
    r = json.loads(files["setting.json"])
    node = r
    *steps, last = dotted.split(".")
    for part in steps:
        node = node[int(part) if part.isdigit() else part]
    key = int(last) if last.isdigit() else last
    assert node[key] != value
    node[key] = value
    for d, k in [(r["plan"], "preview"), (r, "receipt")]:
        d.pop(k)
        d[k] = signed(d)
    record = json.loads(files["change.json"])
    record["updates"][-1]["checksum"] = signed(r)
    files.update({"change.json": encoded(record), "setting.json": encoded(r)})
    with pytest.raises(ValueError):
        audit.verify("next", files, parent, base)


@pytest.mark.parametrize(
    "name",
    ["decision.json", "change.json", "block.sc", "block.step", "base.step", "carrier.sc", "extra"],
)
def test_modified_package(name):
    base = audit.read(audit.BASE / "setting-web.zip", True)
    files = audit.read(audit.ROOT / "reshape.zip")
    if name in {"block.sc", "block.step"}:
        files[name] = base[name]
    elif name == "change.json":
        files[name] = audit.read(audit.ROOT / "move.zip")[name]
    elif name == "carrier.sc":
        files[name] = base["base.sc"]
    else:
        files[name] = files.get(name, b"") + b" "
    stream = BytesIO()
    with ZipFile(stream, "w") as f:
        for k, v in files.items():
            f.writestr(k, v)
        f.writestr("manifest.json", encoded({k: audit.fingerprint(v) for k, v in files.items()}))
    with pytest.raises(ValueError):
        audit.verify("reshape", audit.read(stream), base, base)


def test_record_has_bounded_inputs():
    ticket = json.loads((audit.ROOT / "web-change.json").read_bytes())
    assert len(change_plan.Record.model_validate(ticket).updates) == 1
    for bad in (
        {"updates": ticket["updates"] * 9},
        {"script": "seed.json"},
        {"first": "0" * 63},
        {
            "updates": [
                {
                    **ticket["updates"][0],
                    "action": {**ticket["updates"][0]["action"], "lockLand": 0},
                }
            ]
        },
    ):
        with pytest.raises(ValidationError):
            change_plan.Record.model_validate({**ticket, **bad})
