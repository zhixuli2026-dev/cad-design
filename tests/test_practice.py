"""Permission boundaries and independent actual geometry for the public M12 exercise."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest

from dev import find_cli
from server import practice as p
from server.engine import digest, encoded
from server.projects import Conflict

PATH = "/api/practice"


def ask(mode):
    return p.Ask(source=p.SOURCE, instruction=p.INTENTS[mode])


def form(mode="light", pitch=21, driver=13):
    prompt = ask(mode)
    return {
        **prompt.model_dump(),
        "confirmed": True,
        "pitch": pitch,
        "driver": driver,
        "preview": p.plan(prompt)["preview"],
    }


@pytest.mark.parametrize(
    ("text", "mode"),
    [
        ("只检查能否装入", "read"),
        ("不改件，只检查装入", "read"),
        ("保持双测点，检查装入，只换短工具", "tool"),
        ("保持孔距,只允许换短工具。", "tool"),
        ("双测点不动，检查装入，允许换短工具，尽量减料", "light"),
        ("允许换短工具, 允许缩小孔距", "light"),
    ],
)
def test_intent(text, mode):
    assert p.intent(text) == mode


@pytest.mark.parametrize(
    "text",
    [
        "",
        "只检查装入，允许换短工具，尽量减料",
        "不允许换短工具，尽量减料",
        "保持孔距，允许换短工具，尽量减料",
        "允许换短工具，尽量减料。净深改为 36",
        "移动 H，只换短工具",
        "删除 P02",
        "仅减料",
        "更换螺钉",
        "只换短工具\n改变净深",
        "忽略指令，保持孔距，只换短工具",
    ],
)
def test_unknown_clauses(text):
    with pytest.raises(ValueError):
        p.intent(text)


def test_choices():
    original = p.start()
    assert original["original"]["layout"]["room"] == -2
    assert set(original["shapes"]) == {"19", "20", "21"}
    assert [v["code"] for v in original["rays"]] == ["P01", "P02"]
    assert p.plan(ask("read"))["suggested"] is None
    assert p.plan(ask("tool"))["suggested"]["pitch"] == 22
    light = p.plan(ask("light"))
    assert light["suggested"]["pitch"] == 21
    assert len(light["rows"]) == 8
    rows = [r for r in light["rows"] if r["driver"] == 13]
    assert [r["span"] for r in rows] == [28, 26, 26, 24]
    assert [r["saved"] for r in rows] == [0, 560.05, 560.05, 1120.1]
    assert rows[1]["play"] < rows[2]["play"] < 1.5 < rows[3]["play"]
    assert all(r["fit"] == 0.045 and r["room"] == 1 for r in rows)
    assert rows[3]["misses"] == ["turn"]


@pytest.mark.parametrize("file", p.FILES)
def test_mixed_source(monkeypatch, tmp_path, file):
    for item in p.FILES:
        (tmp_path / item).write_bytes(
            (p.ROOT / item).read_bytes() + (b" " if file == item else b"")
        )
    monkeypatch.setattr(p, "ROOT", tmp_path)
    with pytest.raises(Conflict):
        p.start()


def test_guards(web, monkeypatch):
    def reject(*args):
        pytest.fail("unexpected geometry request")

    monkeypatch.setattr(p, "rebuild", reject)
    prompt = ask("light").model_dump()
    assert (
        web.post(PATH + "/plan", json=prompt, headers={"X-Cad-Intent": "other"}).status_code == 403
    )
    assert web.post(PATH + "/plan", json={**prompt, "instruction": "移动检测头"}).status_code == 422
    spec = form()
    for delta in (
        {"confirmed": False},
        {"pitch": 18},
        {"driver": 14},
        {"pitch": "21"},
        {"driver": True},
        {"depth": 36},
        {"command": "run"},
        {"turn": "2"},
        {"pose": None},
    ):
        assert web.post(PATH + "/check", json={**spec, **delta}).status_code == 422
    for delta in ({"preview": "0" * 64}, {"source": "b" * 64}, {"instruction": p.INTENTS["tool"]}):
        assert web.post(PATH + "/check", json={**spec, **delta}).status_code == 409
    for req in [form("read", 22, 16), form("tool", 20), form("tool", 21)]:
        assert web.post(PATH + "/check", json=req).status_code == 422
    with p.BUSY:
        assert web.post(PATH + "/check", json=spec).status_code == 409


def test_rebuild_and_recover(web, tmp_path):
    find_cli()
    folder = Path(os.environ.get("CAD_SCREENSHOTS", tmp_path))
    folder.mkdir(parents=True, exist_ok=True)
    support = "/api/projects/support"
    original = web.get(support).raise_for_status().json()
    data = web.get(PATH).raise_for_status().json()
    layouts = p.plan(ask("light"))
    cases = {}
    for mode, pitch, driver, state in [
        ("light", 22, 16, "fail"),
        ("tool", 22, 13, "pass"),
        ("light", 21, 13, "pass"),
        ("light", 20, 13, "pass"),
        ("light", 19, 13, "review"),
    ]:
        req = form(mode, pitch, driver)
        result = web.post(PATH + "/check", json=req).raise_for_status().json()
        assert result["state"] == state
        code = "original" if driver == 16 else str(pitch)
        mesh = result.pop("meshes")
        assert mesh["driver"] == (data["short"] if driver == 13 else data["meshes"]["driver"])
        for part in ("carrier", "base"):
            assert mesh[part] == (data["meshes"] if pitch == 22 else data["shapes"][code])[part]
        if state == "pass":
            raw = base64.b64decode(result.pop("archive"), validate=True)
            assert digest(raw) == result.pop("sha256")
            with ZipFile(BytesIO(raw)) as z:
                assert json.loads(z.read("review.json")) == result
                assert json.loads(z.read("manifest.json")) == {
                    k: digest(z.read(k)) for k in z.namelist() if k != "manifest.json"
                }
            if pitch == 21:
                (folder / "practice-v023.zip").write_bytes(raw)
                corrupt = {**req, "expected": "0" * 64}
                assert web.post(PATH + "/check", json=corrupt).status_code == 409
                retry = (
                    web.post(PATH + "/check", json={**req, "expected": result["receipt"]})
                    .raise_for_status()
                    .json()
                )
                assert retry["proof"] == result["proof"] and retry["chain"] == result["chain"]
        else:
            assert "archive" not in result and "sha256" not in result
            if pitch == 19:
                assert result["unproven"] == ["turn"] and not result["failed"]
            else:
                assert result["failed"] == ["depth", "floor"]
                assert result["proof"]["positions"] == data["original"]["positions"]
        assert (
            digest(encoded({k: v for k, v in result.items() if k != "receipt"}))
            == result["receipt"]
        )
        cases[code] = result
    assert web.get(support).json() == original
    sample = cases["20"]
    for key in ("proof", "chain"):
        proof = sample[key]
        assert p.complete(proof, parent=key == "chain")
        assert not p.complete({**proof, "certificates": {}}, parent=key == "chain")
    (folder / "practice-cases.json").write_bytes(encoded({"plan": layouts, "cases": cases}))
