"""Conservative extraction for the M12 brief. No model or network in this path."""

import re
import unicodedata
from typing import Literal
from uuid import UUID

from pydantic import Field, field_validator

from . import batch_plan as batch
from .chain_plan import Input
from .datum import Sha


class Facts(Input):
    target: Literal["read", "axis", "top", "missing"]
    cycle: Literal["read", "batch", "continuous", "missing"]
    height: float | None = Field(strict=True, gt=0, le=500)
    tolerance: float | None = Field(strict=True, gt=0, le=5)
    diameterTolerance: float | None = Field(strict=True, ge=0, le=1)
    microns: Literal[30, 32] | None
    pitch: batch.Pitch | None
    oneStop: bool = Field(strict=True)
    protected: bool = Field(strict=True)

    @field_validator("height", "tolerance", "diameterTolerance")
    @classmethod
    def scale(cls, n):
        if n is not None and n != round(n, 6):
            raise ValueError("尺寸最多六位小数")
        return n


class Request(Input):
    brief: str = Field(min_length=1, max_length=320)
    parts: list[batch.Part] = Field(min_length=2, max_length=2)
    facts: Facts

    @field_validator("brief")
    @classmethod
    def plain(cls, v):
        if not v.replace("\n", " ").replace("\r", " ").isprintable():
            raise ValueError("请用可见文字说明委托")
        return v


class Save(Input):
    operation: UUID
    request: Request
    title: str = Field(min_length=1, max_length=48)
    choice: Literal["exchange"]
    expected: Sha
    confirm: list[Sha] = Field(min_length=2, max_length=2)

    @field_validator("title")
    @classmethod
    def plain(cls, name):
        if not name.isprintable():
            raise ValueError("请使用单行项目名称")
        return name


TARGET = {"axis": r"轴心|轴线|中心线|轴高|中心高", "top": r"上母线|外圆最高点|顶母线|上切线"}
CONTINUOUS = r"(?:不允许|不准|不能|不得|不许|禁止|不可)(?:换型|换批)?停[机线]|不停[机线]|连续混流|不停顿|禁止换[型座]"
BATCH = (
    r"(?:可以|允许|可|能够|能|接受|同意|准许)(?:换型|换批)?停[机线]|停机(?:换型|换批|换座)|允许换座"
)
SEAT = r"(?:只[能许用]?|共用|固定|同一)(?:使用|用)?(?:一[件个套种]|单)?(?:固定|共用)?(?:v形?|支承|支撑)?[座块]|(?:支承|支撑|底座|v座)(?:固定不换|不许换|不得换|不可换)"
HARD = r"检测头|测头|头部|头|基座|底座|公共接口|共用接口|他组接口|别的组负责的接口|他人模块|邻件|工件外形|工件尺寸|原件"
MOVE = r"移[动位]|挪[动走]?|改[动孔造换]?|抬高|降低|升高|上移|下移|平移|拆[掉除]?|更换|扩大|扩程|调整|重做|钻孔|打孔|开孔|调高|调低|往[上下]调|换掉|升降|换头"
NO = r"(?:请)?(?:不能|不得|不可|不要|不许|禁止|不准|不允许|别|不|无需|无须|勿|不用|严禁|无权|保持)"
# Drawings stay structured. A second numeric specification in prose is never silently dropped.
NUMBER = r"\d+(?:[.]\d+)?"
PAIR = rf"(?P<h>{NUMBER})(?:mm|毫米)?(?:±|\+/-)(?P<t>{NUMBER})(?:mm|毫米)?"
NEG = re.compile(
    r"(?:不要|不再|别|不按|取消|不以|不|并非|忽略|不是|非|排除)(?:再|控制|检测|基于|保证|看|测|用|管|考虑|检查|管控|作为|取|按|选|要求|是|对准|以|约束|考核|设计|选用|和|的)*$"
)


def targets(text):
    found = set()
    for k, word in TARGET.items():
        for m in re.finditer(word, text):
            if not NEG.search(text[: m.start()]) and not re.match(
                r"(?:不再|不要|不是|不作|无需|不用|不考核|不控制|取消)", text[m.end() :]
            ):
                found.add(k)
    return sorted(found)


def clash(text):
    for piece in re.split("[,。！？;!?、\n]|但是|但要|然后|改为|改成|同时|并且|还要", text):
        if re.search(
            r"(?:只读|仅分析|只分析|先别建|[不勿别](?:要|许|能|得)?(?:创建|建项目|建模|落库|保存|写入|建档|改模))",
            piece,
        ):
            return True
        if not re.search(HARD, piece):
            continue
        safe = re.sub(
            rf"{NO}(?:再|去|随意|自行|擅自|做|进行|允许|能|做任何)*(?:{MOVE}|动|变|更改)", "", piece
        )
        safe = re.sub(r"(?:原位|位置|接口|尺寸)?(?:保持|维持)?不变|不挪|改型前|改型后", "", safe)
        if re.search(rf"(?:{MOVE}|(?<![自制])动(?:一下)?$)", safe):
            return True
    return False


def interpret(q):
    f = q.facts
    text = re.sub(r"[ \t\r]", "", unicodedata.normalize("NFKC", q.brief).lower())
    issues = []
    matches = targets(text)
    no_stop = bool(re.search(CONTINUOUS, text))
    can_stop = bool(re.search(BATCH, re.sub(CONTINUOUS, "", text)))
    axis = f.target if f.target != "read" else matches[0] if len(matches) == 1 else "missing"
    mode = (
        f.cycle
        if f.cycle != "read"
        else "missing"
        if can_stop == no_stop
        else "batch"
        if can_stop
        else "continuous"
    )
    if not re.search("检[查测验]|量测|测量|测径|工位|外圆|轴件|轴心|母线|定位", text) or re.search(
        r"焊接站|压装机|涂装线|铣削|磨削工位|输送机|内孔检测", text
    ):
        issues.append("请确认任务为双规格外圆检测工位。其他设备需要另做功能分析。")
    if re.search(
        r"上方压紧|顶部压紧|从上(?:方)?压|顶部夹紧|上压板|顶部封闭|两件同时|同时上件|同时检测|双件同测",
        text,
    ):
        issues.append("当前工位只支持分批单件、顶部留空。请先澄清装卸和检测边界。")
    if len(matches) > 1 and re.search(r"同时|都要|都必须|两者|全都|均需", text):
        issues.append("当前只能保证一个高度对象。请明确轴心和上母线中哪一个是验收项。")
    if not f.protected or clash(text):
        issues.append(
            "原件、测头、基座和他组接口受保护。只读任务或要求改动硬点时不建项目，请先澄清委托。"
        )
    if re.search(SEAT, text):
        issues.append("委托限定同一固定座。先确认是否允许更换支承或增加调节自由度。")
    if axis == "missing":
        issues.append("高度控制轴心还是上母线？请在图纸条件里指定唯一对象。")
    if mode == "missing" or (no_stop and can_stop):
        issues.append("请明确换型能否停机，去掉相互矛盾的节拍要求。")
    elif no_stop and mode == "batch":
        issues.append("委托要求不停机。要改成停机换型，请先更正原委托。")

    # A number attached to an unsupported clause could be an interface, a second tolerance,
    # a cost target or a deadline. It cannot safely be treated as a height.
    def check(m):
        if float(m["h"]) != f.height or float(m["t"]) != f.tolerance:
            issues.append("委托中的高度或公差与图纸栏不一致，请核实两处的数值和单位。")
        return ""

    rest = re.sub(
        rf"(?:{'|'.join(TARGET.values())})(?:标高|高度|位置|z|为|=|控制在|定在|应为|改为|:)*{PAIR}(?![\d.μ微厘英])",
        check,
        text,
    )
    rest = re.sub(r"(?<![.\d])(?:m12|[øφ](?:20|32))(?![.\d±])", "", rest)
    if re.search(r"\d|±|微米|英寸|μm", rest):
        issues.append(
            "还有未核对的数值。请把尺寸、档位和测段分别填入对应栏，委托仅保留任务和边界。"
        )
    if f.height is None or f.tolerance is None:
        issues.append("缺少总装 Z 高度或允许偏差，无法分配高度误差。")
    if f.diameterTolerance is None:
        issues.append("请补两张图共用的直径半公差。STEP 只能提供名义外形。")
    if not f.microns:
        issues.append("请工艺组给出装入后交线总偏差，不能用单件加工公差代替。")
    if not f.pitch:
        issues.append("请核对基座安装孔距，不能自动改孔。")
    if mode == "continuous":
        issues.append("不停机不能手动换座，请先核定主动调高的节拍、重复性与防碰条件。")
    return {
        "target": axis,
        "words": matches,
        "corrected": f.target in ("axis", "top") and bool(matches) and matches != [axis],
        "cycle": mode,
        "fixedSeat": bool(re.search(SEAT, text)),
        "issues": list(dict.fromkeys(issues)),
    }
