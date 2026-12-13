"""A limited local command language and validated, non-authoritative model proposals."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import unicodedata
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from .bracket import normalized_thickness

MOUNT = "mount"
NUM = r"([0-9]{1,2}(?:\.[0-9]{1,2})?)"
CHANGE = re.compile(
    r"(?:请)?(?:帮我)?(?:只)?(?:把|将|让)?(?:这[个块])?(?:左|右)?(?:侧|边)?"
    r"(?:支架)?(?:的)?(?:底板|底座|板)?(?:的)?(?:厚度|板厚|厚)?"
    r"(加厚|减薄|改厚|调厚|改薄|更改|调整|设置|改|设|调|变|试算|做到|试试|=)?"
    r"(?:到|至|为|成|是)?" + NUM + r"(?:毫米|mm)?"
)
PRESERVED = re.compile(
    r"(?:请)?(?:保持|保留|锁定|不要改变|不要动|不动|固定)?"
    r"(?:(?:原有|原|两个|两|2个|2)?(?:安装面|基准面|通孔|孔位|孔径|孔|贯穿|贯通)"
    r"(?:及|和|与|跟|、|以及)?)+(?:位置)?(?:不动|不改|不变|固定|保持|保持不变|保持贯通|仍贯通|贯通|不许动)?"
)
QUERY = re.compile(
    r"(?:请问|检查|查询|查看|测量|查一下)?(?:当前|现在|这个)?(?:支架)?(?:的)?(?:底板)?"
    r"(?:厚度|板厚|孔径|孔位|通孔|安装面|尺寸|校核结果)(?:是|为|有)?(?:多少|如何|吗|是否贯通)?[?]?"
)
PATH_QUERY = re.compile(
    r"(?:请)?(?:先)?(?:检查|查看|帮我看看|看看|分析|查一下|校核)?(?:一下)?"
    r"(?:右(?:侧|边)?(?:的)?(?:支架)?|这个支架)?(?:的)?"
    r"(?:能(?:不能|否)?拆出(?:来)?|拆出(?:路径|间隙|过程|去|来|时)?(?:会不会|会|是否|有没有|有无|有)?(?:干涉|碰撞)?)"
    r"(?:吗|么)?(?:,?(?:先)?(?:别改模型|不要改模型|只检查))?\??"
)
INVALID = (
    "请给出一个目标板厚，例如「底板加厚到 8 mm，安装面和两通孔不动」。当前样件不支持其他几何修改。"
)

# The provider receives at most a single target and this limited vocabulary.
# A non-matching phrase stays on the workstation even if external mode is on.
MODEL_WORDS = re.compile(
    r"请|帮忙|麻烦|帮我|希望|我想|想要|需要|只|先|试算|试看|试试|一下|把|将|让|这个|这块|"
    r"左侧|右侧|左边|右边|右|左|支架|底板|底座|的|厚度|板厚|加厚|调厚|减薄|改厚|改薄|厚|"
    r"更改|调整|设置|调|改|变|设|做到|为|成|到|至|是|保留|保持|锁定|原有|原|固定|"
    r"安装面|基准面|两个|两|通孔|孔位|孔径|孔|位置|贯穿|贯通|不动|不变|不改|仍|和|与|及|以及|跟|、|,"
)


def allowed_model_text(cleaned, target, current):
    without_number, n = re.subn(r"(?<![.\d])[0-9]{1,2}(?:\.[0-9]{1,2})?(?:mm|毫米)", "", cleaned)
    if n != 1 or MODEL_WORDS.sub("", without_number):
        raise ValueError("文字含额外内容或缺少单位。未发给模型，请只描述支架、最终板厚和保留项。")
    thicker = bool(re.search("加厚|调厚|改厚", cleaned))
    thinner = bool(re.search("减薄|改薄", cleaned))
    if (thicker and target < current) or (thinner and target > current) or (thicker and thinner):
        raise ValueError("修改方向与目标板厚矛盾，未发给模型")


def agent_available() -> bool:
    return bool(
        os.getenv("CAD_ENABLE_DEEPSEEK") == "1"
        and os.getenv("DEEPSEEK_API_KEY")
        and find_spec("deepseek_harness")
    )


def model_proposal(instruction: str) -> dict:
    if not agent_available():
        raise ValueError("尚未启用 DeepSeek。可改用本地指令或直接填写参数。")
    child = Path(__file__).with_name("harness_task.py")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMROOT",
            "WINDIR",
            "PATH",
            "COMSPEC",
            "PATHEXT",
            "LANG",
            "LD_LIBRARY_PATH",
        }
    }
    with TemporaryDirectory(prefix="cad-intent-") as tmp:
        for key in ["USERPROFILE", "HOME", "TEMP", "TMP", "TMPDIR", "LOCALAPPDATA", "APPDATA"]:
            env[key] = tmp
        env["PYTHONUTF8"] = "1"
        try:
            process = subprocess.run(
                [sys.executable, "-I", str(child)],
                env=env,
                cwd=tmp,
                input=json.dumps(
                    {"instruction": instruction, "token": os.environ["DEEPSEEK_API_KEY"]}
                ),
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=65,
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            result = json.loads(process.stdout)
        except (subprocess.SubprocessError, ValueError, OSError):
            raise ValueError("模型未能返回可靠结果。未创建试算，可继续手动编辑。") from None
        if not isinstance(result, dict) or set(result) != {"action", "mm"}:
            raise ValueError("无法核对模型建议，未创建试算")
        return result


def interpret(
    text: str, instance: str, current: float, *, use_model: bool = False, editable: bool = True
) -> dict:
    raw = unicodedata.normalize("NFKC", text).strip().lower()
    cleaned = re.sub(r"\s+", "", raw).strip("。.!！")
    if PATH_QUERY.fullmatch(cleaned):
        if instance != "right":
            raise ValueError("当前仅支持双支架中右支架的拆出检查。请先选右支架。")
        return {"action": "withdrawal", "source": "local"}
    if QUERY.fullmatch(cleaned):
        return {"action": "inspect", "source": "local"}
    if not editable:
        raise ValueError("当前选中的面不支持改厚。请选安装面或整个支架后再发送。")
    if (
        not cleaned
        or len(cleaned) > 200
        or re.search(
            r"不加厚|不减薄|不改厚|不要改|不要加|不要减|[?？]|是否|能否|如果|先别|只问|只查|先查|能不能|不要执行|取消|不需要|暂不|不想|无需|不要把|不开|不做|全部|两边|同时改|所有|共享|删除|移动|挪|切深|盲孔|扩孔|直径|(?:孔|面)改|(?<![0-9])[+-][0-9]",
            cleaned,
        )
    ):
        raise ValueError("没有创建试算。请明确目标支架和板厚，安装面与孔位将保持。")
    if ("左" in cleaned and instance != "left") or ("右" in cleaned and instance != "right"):
        raise ValueError("文字指向与当前选择不一致，请先在装配中选定要修改的实例")
    parts = [p for p in re.split(r"[,，。;；]", cleaned) if p]
    changes = [m for p in parts if (m := CHANGE.fullmatch(p))]
    if len(changes) == 1 and all(CHANGE.fullmatch(p) or PRESERVED.fullmatch(p) for p in parts):
        verb, number = changes[0].groups()
        if not verb and not any(word in cleaned for word in ("厚", "底板", "mm", "毫米")):
            raise ValueError(INVALID)
        target = normalized_thickness(float(number))
        if verb in ("加厚", "改厚", "调厚", "减薄", "改薄") and not re.search(
            r"(到|为|成|至)\d", cleaned
        ):
            raise ValueError("请区分增量与最终尺寸，例如「加厚到 8 mm」。")
        if (verb in ("加厚", "改厚", "调厚") and target < current) or (
            verb in ("减薄", "改薄") and target > current
        ):
            raise ValueError("修改方向与目标板厚矛盾，请核对当前值和目标值")
    elif not use_model:
        raise ValueError(INVALID)
    else:
        # The external path is opt-in. Exclude part identifiers, attachments and unbounded text.
        matches = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:mm|毫米)", cleaned)
        if (
            len(matches) != 1
            or not re.fullmatch(r"[\u4e00-\u9fff0-9.,、mm]+", cleaned)
            or "厚" not in cleaned
        ):
            raise ValueError(INVALID)
        target = normalized_thickness(float(matches[0]))
    if use_model:
        allowed_model_text(cleaned, target, current)
        plan = model_proposal(cleaned)
        if (
            plan["action"] != "preview"
            or type(plan["mm"]) not in (int, float)
            or plan["mm"] != target
        ):
            raise ValueError("模型建议与原始目标不一致，已停止试算")
    return {"action": "preview", "source": "deepseek" if use_model else "local", "mm": target}
