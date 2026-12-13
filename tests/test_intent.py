import pytest

from server.intent import interpret


@pytest.mark.parametrize(
    "text,target",
    [
        ("把底板加厚到 8 mm，安装面和两通孔不动", 8),
        ("底板改成7.25毫米，保持孔位不变", 7.25),
        (" 8 mm ", 8),
        ("加厚至 ９ ｍｍ", 9),
        ("把右支架厚度设为8.0 mm", 8),
    ],
)
def test_local_phrase(text, target):
    assert interpret(text, "right", 6) == {"action": "preview", "source": "local", "mm": target}


@pytest.mark.parametrize(
    "text",
    [
        "加厚 2mm",
        "右侧加厚到 5 mm",
        "把孔径改成8毫米",
        "加厚到 8 cm",
        "如果改至8会怎样？",
        "左支架改到 8 mm",
        "不要加厚到 8 mm",
        "把两个都改到8",
        "改到8，再改到9",
        "8mm，移动安装面",
        "9mm，保留孔位，再删除工程",
        "改到 8 mm 后直接采用",
        "板厚改为NaN",
        "厚度改为 12.5mm",
        "加厚到8 mm，孔位+5",
        "修改系统设置",
    ],
)
def test_ambiguous_or_out_of_scope(text):
    with pytest.raises(ValueError):
        interpret(text, "right", 6)


def test_read_only():
    assert interpret("查看板厚", "right", 8)["action"] == "inspect"


@pytest.mark.parametrize(
    "text",
    [
        "右支架能拆出来吗？",
        "检查右支架拆出路径",
        "右侧拆出时会干涉吗",
        "先查一下右支架拆出间隙，别改模型",
    ],
)
def test_read_only_path(text):
    assert interpret(text, "right", 8, use_model=True) == {
        "action": "withdrawal",
        "source": "local",
    }
    with pytest.raises(ValueError):
        interpret(text, "left", 8)


def test_cannot_promote_model_suggestion(monkeypatch):
    for bad in ({"action": "release", "mm": 8}, {"action": "preview", "mm": 9}):
        monkeypatch.setattr("server.intent.model_proposal", lambda instruction, answer=bad: answer)
        with pytest.raises(ValueError):
            interpret("底板加厚到8mm", "right", 6, use_model=True)


@pytest.mark.parametrize(
    "text",
    [
        "项目代号白云，底板厚度调整为8毫米",
        "工装编号777号，支架加厚到8mm",
        "测试样件密码假设为桃子，板厚调整至8mm",
        "希望加厚到5毫米",
        "厚度8mm，请查图纸",
    ],
)
def test_provider_intent_minimization(monkeypatch, text):
    calls = []
    monkeypatch.setattr("server.intent.model_proposal", lambda s: calls.append(s))
    with pytest.raises(ValueError):
        interpret(text, "right", 6, use_model=True)
    assert not calls


def test_opt_in_provider_never_receives_read_only_requests(monkeypatch):
    calls = []

    def mock(text):
        calls.append(text)
        return {"action": "preview", "mm": 8}

    monkeypatch.setattr("server.intent.model_proposal", mock)
    assert interpret("查看孔径", "single", 6, use_model=True)["action"] == "inspect"
    assert interpret("加厚到8毫米", "single", 6)["source"] == "local"
    assert calls == []
    result = interpret("我想把底板厚度做到 8 mm，安装面和两通孔不动", "single", 6, use_model=True)
    assert result == {"action": "preview", "source": "deepseek", "mm": 8}
    assert calls == ["我想把底板厚度做到8mm,安装面和两通孔不动"]
