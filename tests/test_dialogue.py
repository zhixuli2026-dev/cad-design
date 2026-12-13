"""The short-turn language has a deliberately small, testable boundary."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.check_dialogue import compare
from server.dialogue import Pending, interpret
from server.projects import Conflict


def turn(text, pending=None, **conditions):
    request = SimpleNamespace(choice="nominal", proof="a" * 64, text=text, pending=pending)
    report = {
        "context": {
            "previous": None,
            "requirements": {
                "sample": False,
                "stroke": 2,
                "offset": None,
                "maximum": 85,
                "clearance": 1,
                **conditions,
            },
            "inputs": {"links": []},
        },
        "rows": [{"id": "nominal"}],
    }
    return interpret(request, report)


@pytest.mark.parametrize(
    "text",
    [
        "不要把上限改为 84.7 mm",
        "上限改为 84.7 mm，直接保存",
        "改其他任务上限到 84.7 mm",
        "把短程备选的上限改成 84.7 mm",
        "退销改成 3 mm",
        "退销别动，上限 84.7 mm，取消锁定",
        "退销别动，上限 84.7 mm，改一下退销",
        "上限 8 5 mm",
        "上限 84,7 mm",
        "上限 84.75 mm",
        "上限收紧到 90 mm",
        "上限放宽到 80 mm",
        "上限改到 2 cm",
        "上限 201 mm",
        "改成 80",
        "那个 0.1",
        "换成 Ø20",
        "别采用直接提交",
        "机械组 MT-02 折边 -0.1 至 0.2 mm",
        "量测组 H01-B 折边 -0.2 至 0.1",
        "量测组 H01-B 折边 -0.2 cm 至 0.1 mm",
        "量测组 H01-B 折边 -2.001 至 0.1 mm",
        "机械组 MT-02 端面定位 0.2 到 -0.1 mm",
        "控制组 CTRL-B 实际让位 -0.9501 至 0.15 mm",
        "控制组 CTRL-B 实际让位 -0.95 至 0.15 mm，直接采用",
        "量测组 H01-B",
    ],
)
def test_ambiguous_or_unsafe_turn(text):
    reply = turn(text)
    assert reply["kind"] == "clarify"
    assert not {"maximum", "patch", "pending", "trial"}.intersection(reply)


def test_lock_and_units():
    assert "未锁定" in turn("退销别动，上限收紧到 84.7 呢", stroke=None)["message"]
    assert "单位" in turn("上限 84.7", maximum=None)["message"]
    assert turn("退销别动，上限收紧到 84.7 呢？")["maximum"] == 84.7
    assert turn("更正，上限改回 85 mm", maximum=84.7)["maximum"] == 85
    assert turn("上限改为 0 mm", maximum=None)["maximum"] == 0
    assert "尚未采用" in turn("当前工位采用的是什么？")["message"]


def test_pending_binding():
    first = turn("折边偏差 −0.2 到 +0.10 毫米")
    assert first["kind"] == "clarify" and "量测组" in first["details"][0]
    pending = Pending(**first["pending"])
    assert turn("还差谁的条件", pending)["pending"] == first["pending"]
    assert "patch" not in turn("机械组 MT-02", pending)
    entry = turn("量测组 H01-B", pending)["patch"]["links"][0]
    assert entry["gain"] == 1 and entry["low"] == -0.2 and entry["reference"] == "H01-B"
    with pytest.raises(Conflict):
        turn("量测组 H01-B", pending.model_copy(update={"key": "travel"}))
    assert turn("机械组 MT-02 端面定位 -0.1 到 +0.2 mm")["patch"]["links"][0]["gain"] == -1
    assert (
        turn("控制组 CTRL-C 实际让位修正为 -0.85 到 +0.15 mm")["patch"]["links"][0]["low"] == -0.85
    )
    assert turn("量测组 H01-B 折边 -0.2 到 0.1 mm", sample=True)["kind"] == "clarify"


def test_transcript_and_probe(tmp_path):
    folder = Path(__file__).resolve().parents[1] / "docs/evidence/data/v010"
    source = folder / "talk-v010.zip"
    trace = folder / "turns.json"
    assert compare(source, trace) == (folder / "decisions.csv").read_text(encoding="ascii")
    for field in ("flip", "fold", "proof", "lock"):
        turns = json.loads(trace.read_text(encoding="utf-8"))
        if field == "flip":
            turns[4]["rows"][1]["ok"] = True
        elif field == "fold":
            for turn in (4, 5):
                turns[turn]["probe"]["pose"]["gap"] = 1.05
        elif field == "proof":
            turns[3]["links"][0]["reference"] = "H01-C"
        else:
            turns[4]["conditions"]["stroke"] = 3
        altered = tmp_path / f"{field}.json"
        altered.write_text(json.dumps(turns), encoding="utf-8")
        with pytest.raises(ValueError):
            compare(source, altered)
