"""Setting blocks on an unchanged assembly. Never infer fastening capability from geometry."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import monotonic
from zipfile import ZipFile

import pytest
from test_carrier import ARCHIVE, ROOT
from test_joint import JOINT, basis, pack, prepare
from test_performance import BRIEF, PATH, PROJECT, early, vote

from server import attitude, locator, locator_model, locator_plan, performance
from server.engine import digest, encoded
from server.incoming_check import Rejected, read_part
from server.locator_check import verify_profile

URL = "/api/practice/locator"
LIVE = JOINT + "/locator"
SETUP = {
    "permission": "removable",
    "authority": "装配 T12",
    "source": "配作 Q18",
    "method": "matched",
    "space": "55",
    "transfer": "0.006",
    "grind": "0.005",
    "seat": "0.004",
    "shift": "0.003",
    "land": "6",
    "spacing": "20",
}


def approve(p, **kw):
    return {"preview": p["preview"], "preload": True, "confirmed": True, "trial": True, **kw}


def decision(web, key="x", parent=None):
    url = PROJECT if parent else PATH
    payload = {
        "parent": parent or early(),
        "brief": dict(BRIEF, instruction="量程至少留0.01mm，保持原工艺") if parent else BRIEF,
    }
    p = web.post(url, json=payload).raise_for_status().json()
    res = web.post(url, json={**payload, "run": vote(p, key)}).raise_for_status().json()
    assert res["study"]["state"] == ("fail" if not parent and key == "keep" else "pass")
    return res


def unit_config():
    return {
        "x": 0.034,
        "yaw": 0.24,
        "base": 36.65,
        "skin": 39.75,
        "span": 28,
        "ySpread": 0.0244,
        "axis": 34,
        "stock": 0.1,
        "selection": "x",
    }


def test_screen():
    def check(**kw):
        return locator_plan.plan(unit_config(), locator_plan.Setup(**{**SETUP, **kw}))

    p = check()
    assert p["capacity"] == 0.033 and p["minSpacing"] == 12.8 and p["maxSpacing"] == 22.7
    assert p["advice"] == "pair" and p["bound"]["x"] == pytest.approx(0.018014925473338033)
    assert p["budget"] == 0.018 and p["bound"]["yaw"] == pytest.approx(0.13054711981558859)
    assert check(spacing="")["spacing"] == 22.7
    narrow = locator_plan.plan(
        {**unit_config(), "yaw": 0.1125}, locator_plan.Setup(**{**SETUP, "spacing": ""})
    )
    assert narrow["minSpacing"] == 22.6 and narrow["advice"] == "pair"
    assert check(spacing="12.7")["issues"] == ["capacity"]
    assert check(spacing="12.8")["issues"] == []
    assert check(spacing="22.8")["issues"] == ["edge"]
    assert check(spacing="22.7")["issues"] == []
    assert check(method="stock")["budget"] == 0.112
    assert check(method="stock")["minSpacing"] is None
    assert check(transfer="")["bound"] is None
    assert check(source="")["issues"] == ["source"]
    assert check(authority="")["blocks"] == ["authority"]
    assert check(space="54")["blocks"] == ["access"]
    assert check(space="54.05")["blocks"] == []
    assert "land" in check(land="7.9")["issues"]
    assert check(land="7.8")["issues"] == []
    assert check(permission="modify")["blocks"] == ["upstream"]
    assert check(permission="review")["blocks"] == ["readonly"]
    assert check(source="二组")["preview"] != p["preview"]


@pytest.mark.parametrize(
    "patch",
    [
        {"land": "4.01"},
        {"spacing": "-20"},
        {"spacing": 20},
        {"shift": "0.0 1"},
        {"seat": "NaN"},
        {"grind": "0.12345"},
        {"transfer": "1.01"},
        {"land": "10.1"},
        {"authority": "bad/file"},
        {"permission": "admin"},
        {"x": "0.2"},
        {"source": "../contract"},
        {"space": "120"},
    ],
)
def test_invalid(patch):
    with pytest.raises(ValueError):
        locator_plan.plan(unit_config(), locator_plan.Setup(**{**SETUP, **patch}))


def members(r):
    assert r["state"] == "conditional"
    raw = base64.b64decode(r["archive"])
    assert digest(raw) == r["sha256"]
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == 10
        files = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(files.pop("manifest.json"))
    assert manifest == {k: digest(v) for k, v in files.items()}
    assert digest(files["decision.json"]) == r["plan"]["basis"]["decision"]
    entry = json.loads(files["setting.json"])
    assert entry == {k: v for k, v in r.items() if k not in {"archive", "meshes", "sha256"}}
    assert digest(encoded({k: v for k, v in entry.items() if k != "receipt"})) == r["receipt"]
    return files


def test_authority(web, monkeypatch):
    def reject(*args, **kwargs):
        pytest.fail("unexpected re-use or rebuild")

    failed = decision(web, "keep")
    assert web.post(URL, json={"source": failed["sha256"], "setup": SETUP}).status_code == 409
    doc = decision(web)
    req = {"source": doc["sha256"], "setup": SETUP}

    def send(**edits):
        return web.post(URL, json={**req, **edits})

    monkeypatch.setattr(performance, "calculate", reject)
    assert send(source="b" * 64).status_code == 409
    assert web.post(LIVE, json=req).status_code == 409
    assert web.post(URL, json=req, headers={"X-Cad-Intent": "other"}).status_code == 403
    assert send(step="part.step").status_code == 422
    original = send().raise_for_status().json()
    assert "archive" not in original
    for controls in ({"confirmed": False}, {"confirmed": 1}, {"trial": False}, {"preload": "yes"}):
        assert send(run=approve(original, **controls)).status_code == 422
    with attitude.BUSY:
        assert send(run=approve(original)).status_code == 409
    for patch in (
        {"authority": "其他批准"},
        {"land": "9"},
        {"source": "新工艺"},
        {"spacing": "18"},
    ):
        assert send(setup={**SETUP, **patch}, run=approve(original)).status_code == 409
    for patch in (
        {"permission": "review"},
        {"permission": "modify"},
        {"authority": ""},
        {"space": "53"},
    ):
        s = {**SETUP, **patch}
        p = send(setup=s).raise_for_status().json()
        assert send(setup=s, run=approve(p)).status_code == 422


def test_actual(web, tmp_path):
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    out = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    out.mkdir(exist_ok=True, parents=True)
    doc = decision(web)
    data, timing = {}, {}

    def check(name, preload=True, **edits):
        req = {"source": doc["sha256"], "setup": {**SETUP, **edits}}
        start = monotonic()
        p = web.post(URL, json=req).raise_for_status().json()
        mark = monotonic()
        response = web.post(URL, json={**req, "run": approve(p, preload=preload)})
        assert response.status_code == 200, response.text[:160]
        r = response.json()
        timing[name] = [round(mark - start, 4), round(monotonic() - mark, 4)]
        assert p == r["plan"]
        assert set(r["meshes"]) == {"setting0", "setting1"}
        data[name] = {k: v for k, v in r.items() if k not in {"meshes", "archive", "sha256"}}
        if r["state"] != "conditional":
            assert "archive" not in r and "sha256" not in r
        return r

    good = check("valid")
    files = members(good)
    (out / "setting.zip").write_bytes(base64.b64decode(good["archive"]))
    assert good["proof"]["volume"] == 506.4
    for row in good["proof"]["placements"]:
        assert row["contacts"]["base"]["area"] == 24 and row["contacts"]["carrier"]["area"] == 32
        assert row["contacts"]["base"]["released"]["exactGap"] == pytest.approx(8)
        assert len(row["checks"]) == 9
    assert all(set(r) == {"setting0", "setting1"} for r in good["proof"]["channels"].values())
    broken = check("clash", land="9")
    assert broken["state"] == "fail" and "collision" in broken["issues"]
    for row in broken["proof"]["placements"]:
        c = row["contacts"]["carrier"]
        assert c["seat"]["volume"] == 12.4 and c["released"]["status"] == "separate"
        assert c["path"][0]["volume"] == 12.4
    changed = check("revised", land="5", spacing="18")
    alt = members(changed)
    assert changed["receipt"] != good["receipt"] and changed["proof"]["volume"] == 486
    assert changed["proof"]["placements"][0]["origin"] == [36.65, -7, 22]
    assert alt["block.sc"] != files["block.sc"]
    (out / "setting-revised.zip").write_bytes(base64.b64decode(changed["archive"]))
    assert check("unproven", preload=False, transfer="")["issues"] == ["preload", "unknown"]
    assert check("stock", method="stock", transfer="")["issues"] == ["capacity"]
    doc = decision(web, "yaw")
    angle = check("tight")
    assert angle["state"] == "review" and angle["issues"] == ["capacity"]
    assert angle["plan"]["minSpacing"] is None
    assert before == [web.get(k).json() for k in keys]

    # Re-edit a genuine saved native revision twice, not the preview mesh.
    native = files["block.sc"]
    for n in (9, 5):
        native, step = locator_model.change(native, n)
        part = tmp_path / "revision.step"
        part.write_bytes(step)
        solid, count = read_part(part, step)
        assert count == 10
        verify_profile(solid, 3.1, n)
        with pytest.raises(Rejected):
            verify_profile(solid, 3.1, 6)

    (out / "locator-cases.json").write_bytes(encoded(data))
    (out / "locator-times.json").write_bytes(encoded(timing))


def test_project(web, saved_pair, monkeypatch):
    b = basis(prepare(web, saved_pair))
    layout = web.post(JOINT + "/preview", json={"x": 28, "basis": b}).raise_for_status().json()
    original = (
        web.post(JOINT, json={"basis": b, "confirmed": True, "preview": layout["digest"]})
        .raise_for_status()
        .json()
    )
    doc = decision(web, "keep", pack(original))
    keys = [ROOT, ARCHIVE, ROOT + "/tasks"]
    before = [web.get(k).json() for k in keys]
    req = {"source": doc["sha256"], "setup": SETUP}
    assert web.post(URL, json=req).status_code == 409
    assert web.post(LIVE, json=req, headers={"X-Cad-Intent": "other"}).status_code == 403
    p = web.post(LIVE, json=req).raise_for_status().json()
    assert p["basis"]["driver"] == 16 and p["advice"] == "keep"
    req["run"] = approve(p)
    r = web.post(LIVE, json=req).raise_for_status().json()
    assert "block.step" in members(r)
    assert before == [web.get(k).json() for k in keys]
    inspect = locator.inspect_part

    def move(*args, **kw):
        evaluated = inspect(*args, **kw)
        local.setattr(locator.reviews, "head", lambda db: p["basis"]["revision"] + 1)
        return evaluated

    with monkeypatch.context() as local:
        local.setattr(locator, "inspect_part", move)
        assert web.post(LIVE, json=req).status_code == 409
        assert web.post(LIVE, json=req).status_code == 409
    assert before == [web.get(k).json() for k in keys]
