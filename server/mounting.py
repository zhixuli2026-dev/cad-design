"""Two original installed seats and one reversible fastening proposal."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pydantic import Field, field_validator

from . import fence
from . import mounting_motion as motion
from . import mounting_shape as geo
from .chain_check import mesh
from .chain_plan import Input
from .changeover import browser_numbers
from .datum import Sha
from .engine import digest, encoded
from .mechanism_geometry import assembly, solid_info
from .projects import Conflict
from .reach_policy import Ref

FORMAT = "cad-design/M12-mounting-1"


class Spec(Input):
    mechanism: Ref
    locators: Literal["single", "rounds", "relieved"]
    thickness: int = Field(strict=True, ge=4, le=10)
    error: float = Field(strict=True, ge=0, le=0.3)
    lift: float = Field(strict=True, ge=10, le=22)
    drive: Literal["sequential", "paired"]
    handle: int = Field(strict=True)

    @field_validator("handle")
    @classmethod
    def driver(cls, v):
        if v not in (44, 48):
            raise ValueError("本次演练只比较 Ø44 和 Ø48 手柄")
        return v

    @field_validator("error", "lift")
    @classmethod
    def precision(cls, v, info):
        if v != round(v, 3 if info.field_name == "error" else 1):
            raise ValueError("孔距偏差按 0.001 mm，抬高按 0.1 mm")
        return v


class Open(Input):
    mechanism: Ref
    identity: UUID | None


class Trial(Input):
    base: Ref | None
    spec: Spec


class Save(Trial):
    operation: UUID
    expected: Sha
    note: str = Field(min_length=1, max_length=160)

    @field_validator("note")
    @classmethod
    def handoff(cls, text):
        if not text.isprintable():
            raise ValueError("请用单行文字说明安装依据")
        return text


def initial(ref):
    return Spec(
        mechanism=ref,
        locators="relieved",
        thickness=5,
        error=0.06,
        lift=16,
        drive="sequential",
        handle=48,
    )


def geometry(spec, raw, record, *, display=False, export=False):
    if record["ref"] != spec.mechanism.model_dump(mode="json"):
        raise Conflict("请核对所选机械版")
    with fence.BUSY:
        original, world = geo.recover(raw, record)
        sign = -original["states"][0]["joint"]["sign"]
        geo.require(sign in (-1, 1))
        definitions, hardware, poses, tools = geo.hardware(spec, sign)
        pins = motion.locate(spec, world[20][1])
        tool = motion.drives(spec, tools)
        blockers = []
        if spec.locators == "single":
            blockers.append("yaw")
        elif spec.locators == "rounds":
            blockers.append("redundant")
        if spec.locators != "single" and pins["alternatives"][spec.locators]["reserve"] < 0:
            blockers.append("pitch")
        if tool["blocked"]:
            blockers.append("drivers")
        states = []
        views = {}
        fixtures = {}
        for row in original["states"]:
            d = row["diameter"]
            nodes, interface = world[d]
            direction = -row["joint"]["sign"]
            key = "yoke"
            if direction != sign:
                key = "reverse"
                definitions[key] = geo.yoke(spec, direction)
                poses[key] = [0, 0, 0, 0]
            fixtures[d] = {**hardware, "yoke": definitions[key]}
            step = motion.passage(spec, direction, definitions[key], nodes)
            work = motion.check_work(nodes, fixtures[d], tools)
            if step["first"]:
                blockers.append(step["first"])
            if work["issues"]:
                blockers.append("work")
            states.append(
                {
                    "diameter": d,
                    "yoke": key,
                    "land": row["joint"]["land"],
                    "datum": row["joint"]["datum"],
                    "reach": row["axial"]["reach"],
                    "slack": row["axial"]["slack"],
                    "interface": interface,
                    "path": step,
                    "work": work,
                }
            )
            if display:
                views[str(d)] = {k: mesh(v) for k, v in nodes.items()}
        report = browser_numbers(
            {
                "format": FORMAT,
                "spec": spec.model_dump(mode="json"),
                "mechanical": record["form"]["expected"],
                "sourceSha256": record["sha256"],
                "review": record["form"]["spec"]["review"],
                "meter": original["head"]["range"],
                "states": states,
                "location": pins,
                "drivers": tool,
                "definitions": {k: solid_info(v) for k, v in definitions.items()},
                "poses": poses,
                "axes": [list(v) for v in geo.AXES],
                "provisional": True,
                "production": False,
                "pending": [
                    "edge-accuracy",
                    "repeatability",
                    "preload",
                    "friction",
                    "thread-and-tool",
                    "material",
                    "shaft-restraint",
                    "changeover",
                    "metrology",
                    "release",
                ],
                "issues": list(dict.fromkeys(blockers)),
            }
        )
        preview = {"report": report, "fingerprint": digest(encoded(report))}
        if display:
            preview["views"] = views
            preview["items"] = {k: mesh(v) for k, v in {**hardware, **tools}.items()}
            if "reverse" in definitions:
                preview["items"]["reverse"] = mesh(definitions["reverse"])
        files = {}
        if export:
            if blockers:
                raise Conflict("装配仍有定位、运动或工具问题，不能交接")
            with TemporaryDirectory(prefix="cad-mount-step-") as tmp:
                root = Path(tmp)
                for d, (nodes, _) in world.items():
                    name = f"installed-{d}.step"
                    installed = {k: v for k, v in nodes.items() if k not in ("table", "floor")}
                    files[name] = assembly(root / name, {**installed, **fixtures[d]}, count=18)
                for key, body in definitions.items():
                    name = key + ".step"
                    files[name] = assembly(root / name, {key: body}, count=1)
        return preview, files


def package(form, no, raw, proof, files):
    files = {
        **files,
        "mechanism.zip": raw,
        "mounting.json": encoded(
            {"revision": no, "save": form.model_dump(mode="json"), "proof": proof}
        ),
    }
    report = proof["report"]
    q = form.spec
    tracks = [
        f"Ø{s['diameter']} 使用 {s['yoke']}.step，从 Y{'+' if s['path']['sign'] > 0 else '-'} 侧送入。"
        for s in report["states"]
    ]
    desc = [
        f"M12 支承固定研究 第 {no} 版。单位 mm、度。禁止据此放行生产。",
        f"机械引用 {q.mechanism.id}。{form.note}",
        "两套工作位置分别启用。外部机械版原件、原始两套装配与原说明在 mechanism.zip。",
        "基座顶面承托支承，横梁压支承两翼。左侧靠 X−，另两点贴自由侧 Y 边。先确认边缘精度，装配时需外力保持贴合。",
        *tracks,
        f"先卸工件。支承就位后送压架，抬高 {q.lift:g}，水平 74 后垂直降下。左圆销入孔，右销沿 X 削边。不得靠拧紧硬拉入孔。",
        f"四只下爪从两侧送入，检查爪跟贴合。由上方穿入四枚名义螺钉，手柄 Ø{q.handle}，"
        + ("逐枚操作。" if q.drive == "sequential" else "同侧两枚同时操作。"),
        "压架原点沿用总装，shoe、bolt、driver 原点在各螺钉轴投影，按 poses 中 [X,Y,Z,绕Z角度] 先旋转再平移。工具按 axes 平移，工作体不含工具和台面。",
        "压架、下爪和螺钉为提案。螺纹为名义包络。未核实制造、接触应力、预紧、防松、重复装夹、工件防离挡和量测资格。未证明完整换型轨迹。",
        f"原量程决定 {report['meter']['status']}，量测组待确认。关键输入和运动判据见 mounting.json。",
    ]
    files["readme.txt"] = ("\n".join(desc) + "\n").encode()
    files["sha256.txt"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    result = BytesIO()
    with ZipFile(result, "w") as z:
        for key, data in sorted(files.items()):
            info = ZipInfo(key)
            info.create_system = 0
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    return result.getvalue()
