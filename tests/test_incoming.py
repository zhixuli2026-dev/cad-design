"""External STEP placement is read-only and scoped to one exact support revision."""

import json
import math
import os
import subprocess
from pathlib import Path

import httpx
import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.gp import gp_Pnt
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

from scripts.make_incoming import bridge, sleeve
from server import incoming
from server.engine import digest
from server.incoming_check import segment
from server.projects import Conflict
from server.support import Supports

SAMPLES = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011"
ROOT = "/api/projects/support"
ENDPOINT = ROOT + "/incoming"
POSITION = {"x": 25, "y": 0, "z": 60, "rx": 0, "ry": 0, "rz": 90}


def send(client, raw, **changes):
    placement = {**POSITION, "base": 1, "sha256": digest(raw), **changes}
    return client.post(
        ENDPOINT,
        content=raw,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Cad-Placement": json.dumps(placement),
            "X-Cad-Intent": "local-workbench",
        },
    )


def test_check_without_writing(tmp_path, monkeypatch, web):
    client = web
    initial = client.get(ROOT).raise_for_status().json()
    tasks = client.get(ROOT + "/tasks").raise_for_status().json()
    assert initial["revision"] == 1
    records = []

    def evaluate(filename, **changes):
        data = (SAMPLES / filename).read_bytes()
        r = send(client, data, **changes)
        assert r.status_code == 200, r.text[:180]
        d = r.json()
        assert d["base"] == 1 and d["sha256"] == digest(data)
        assert d["unit"] == "mm" and d["solids"] == 1
        assert d["axisChain"] == "unverified"
        assert d["station"]["points"] == [[0, 0], [0, 64]] and not d["station"]["adopted"]
        mesh = d.pop("mesh")
        assert len(mesh["faces"]) == d["faces"] and mesh["edges"]
        assert all(f["role"] == "surface" for f in mesh["faces"])
        records.append({"file": filename, "pose": {**POSITION, **changes}, "report": d})
        return d

    main = evaluate("bridge.step")
    assert main["size"] == [12, 15.5, 32] and main["bounds"] == [15.5, -6, 60, 31, 6, 92]
    assert main["matrix"] == [0, -1, 0, 25, 1, 0, 0, 0, 0, 0, 1, 60]
    assert math.isclose(
        main["volume"], 12 * 12 * 32 + 8 * 3.5 * 2 - 12 * math.pi * 2.5**2, abs_tol=1e-5
    )
    assert len(main["samples"]) == 6 and all(p["status"] == "separate" for p in main["samples"])
    assert all(v["status"] == "separate" for v in main["installed"].values())
    leg = main["segments"][0]
    assert leg["status"] == "interference" and leg["volume"] == 8 and not leg["meets"]
    assert leg["witness"]["status"] == "interference" and 7 < leg["witness"]["volume"] < 8
    touch = evaluate("bridge.step", x=25.5)
    assert touch["segments"][0]["status"] == "contact"
    clear = evaluate("bridge.step", x=27)
    assert clear["segments"][0]["gap"] == 1.5 and clear["segments"][0]["meets"]
    ring = evaluate("sleeve.step", x=22, z=55, rz=0)
    assert ring["installed"]["shaft"]["status"] == "contact"
    assert ring["bounds"] == [16, -6, 55, 28, 6, 75] and math.isclose(
        ring["volume"], 640 * math.pi, abs_tol=1e-5
    )
    turned = evaluate("sleeve.step", x=0, z=24, rx=90, rz=0)
    assert turned["bounds"] == [-6, -20, 18, 6, 0, 30]
    assert turned["installed"]["base"]["status"] == "interference"
    assert len({r["report"]["basis"] for r in records}) == len(records)
    raw = (SAMPLES / "bridge.step").read_bytes()
    assert send(client, raw, base=2).status_code == 409
    assert send(client, raw, sha256="0" * 64).status_code == 422
    assert send(client, raw, rx=361).status_code == 422
    assert send(client, raw, scale=1).status_code == 422
    assert send(client, b"x" * (incoming.MAX_BYTES + 1)).status_code == 413
    assert (
        httpx.post(client.base_url.join(ENDPOINT), content=raw, trust_env=False).status_code == 403
    )
    assert send(client, b"not a STEP").status_code == 422
    multi = tmp_path / "pair.step"
    w = STEPControl_Writer()
    for shape in bridge(), sleeve():
        assert w.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone
    assert w.Write(str(multi)) == IFSelect_RetDone
    for invalid, reason in (
        (multi.read_bytes(), "多实体"),
        (raw.replace(b"LENGTH_UNIT", b"LENGTH_LOST"), "毫米"),
        (raw.replace(b".MILLI.", b".CENTI."), "毫米"),
        (raw.replace(b"ENDSEC;", b"EXTERNAL_SOURCE;ENDSEC;", 1), "外部引用"),
        (raw.replace(b"ENDSEC;", b"ADVANCED_FACE();" * 241 + b"ENDSEC;", 1), "拓扑"),
    ):
        fail = send(client, invalid)
        assert fail.status_code == 422 and reason in fail.json()["detail"]
    assert client.get(ROOT).json() == initial and client.get(ROOT + "/tasks").json() == tasks

    # Inject a competing commit between the two version checks.
    def race(*args):
        def stale(*args):
            raise Conflict("工程已更新")

        monkeypatch.setattr(Supports, "_head", staticmethod(stale))
        return main

    monkeypatch.setattr(incoming, "inspect_part", race)
    assert send(client, raw).status_code == 409
    if dest := os.getenv("CAD_SCREENSHOTS"):
        output = Path(dest) / "placements.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(records, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )


def test_gap_before_rounding():
    part = BRepPrimAPI_MakeBox(gp_Pnt(16.9999996, -4, 83), 2, 8, 2).Shape()
    leg = segment(60, [0, 0], [0, 64], part, 1)
    assert leg["gap"] == 1 and leg["status"] == "separate" and not leg["meets"]


def test_worker_timeout(monkeypatch):
    raw = b"synthetic"
    monkeypatch.setenv("CAD_PG_DSN", "fixture")
    monkeypatch.setenv("CAD_S3_SECRET", "fixture")

    def timeout(args, **options):
        assert "CAD_PG_DSN" not in options["env"] and "CAD_S3_SECRET" not in options["env"]
        assert "-I" in args and options["timeout"] == incoming.TIMEOUT
        assert (options["cwd"] / "part.step").read_bytes() == raw
        raise subprocess.TimeoutExpired(args, options["timeout"])

    monkeypatch.setattr(incoming.subprocess, "run", timeout)
    p = incoming.Placement(**POSITION, base=1, sha256=digest(raw))
    with pytest.raises(ValueError, match="超时"):
        incoming.inspect_part(p, raw, b"seat", {})
