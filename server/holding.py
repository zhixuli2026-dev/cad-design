"""M12 workpiece hold, tool access and extraction from an immutable mounting edition."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import UUID
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from pydantic import Field, StrictBool, field_validator

from . import fence
from . import holding_checks as checks
from . import holding_shape as shape
from .chain_check import mesh
from .chain_plan import Input
from .changeover import browser_numbers
from .datum import Sha
from .engine import digest, encoded
from .mechanism_geometry import assembly, solid_info
from .projects import Conflict
from .reach_policy import Ref

FORMAT = "cad-design/M12-holding-1"
PENDING = [
    "forces",
    "tip-pressure",
    "free-spin",
    "thread",
    "preload",
    "handoff",
    "repeatability",
    "manual-access",
    "metrology",
    "production",
]


class Spec(Input):
    mount: Ref
    style: Literal["end", "top", "both"]
    bar: Literal["off", "loosen"]
    release20: float = Field(strict=True, ge=2, le=10)
    release32: float = Field(strict=True, ge=2, le=10)
    draw: int = Field(strict=True, ge=3, le=8)
    size: int = Field(strict=True)
    driver: int = Field(strict=True)
    step32: StrictBool = Field(default=False, exclude_if=lambda value: not value)

    @field_validator("size", "driver", "release20", "release32")
    @classmethod
    def values(cls, v, info):
        if (
            (info.field_name == "size" and v not in (6, 8))
            or (info.field_name == "driver" and v not in (10, 14))
            or v != round(v, 1)
        ):
            raise ValueError("端杆取 6 或 8，工具取 10 或 14，退距按 0.1 mm")
        return v


class Open(Input):
    mount: Ref
    identity: UUID | None


class Trial(Input):
    spec: Spec
    base: Ref | None


class Save(Trial):
    operation: UUID
    expected: Sha
    note: str = Field(min_length=1, max_length=160)

    @field_validator("note")
    @classmethod
    def printable(cls, v):
        if not v.isprintable():
            raise ValueError("请用单行文字说明保持与取件方案")
        return v


def initial(ref):
    return Spec(
        mount=ref, style="both", bar="off", release20=8, release32=8, draw=6, size=8, driver=10
    )


def item_key(q, d, source, mech):
    inputs = q.model_dump(mode="json")
    del inputs["release32" if d == 20 else "release20"]
    if d == 20:
        inputs.pop("step32", None)
    return digest(encoded([FORMAT, inputs, d, source["sha256"], mech["sha256"]]))


def output(d, old, added, tools, state, folder):
    held = old | added
    path = state["path"]
    spot = state["interface"]
    side = spot["side"]
    # The off-station bridge and its fasteners are not included in the clear pose.
    clear = old | checks.released(added, side, path["release"])
    clear["shaft"] = shape.move(old["shaft"], 0, side * path["draw"], path["out"])
    result = {}

    def emit(key, nodes, count):
        name = key + ".step"
        result[name] = assembly(folder / "part.step", nodes, count=count)

    emit(f"held-{d}", held, 24)
    emit(f"clear-{d}", clear, 20)
    for k, body in (added | tools).items():
        emit(f"d{d}/{k}", {k: body}, 1)
    return result


def solve(q, nodes, spot, display, export):
    spot = shape.select_pad(q, spot)
    added, tools = shape.hardware(q, spot)
    position = checks.work(nodes, added, tools, spot)
    if q.step32 and spot["diameter"] == 32:
        position["shoulderGap"] = shape.check_shoulder(spot, added["pad"])
    sweep = checks.sequence(q, nodes, added, spot)
    verdict = checks.verdict(q, spot, position, sweep)
    state = {
        "diameter": spot["diameter"],
        "interface": spot,
        "work": position,
        "path": sweep,
        "issues": verdict,
        "geometry": {k: solid_info(v) for k, v in (added | tools).items()},
    }
    view = {k: mesh(v) for k, v in (nodes | added | tools).items()} if display else {}
    files = {}
    if export:
        if verdict:
            raise Conflict("保持、测线、工具或取件仍有问题，不能交接")
        with TemporaryDirectory(prefix="cad-hold-out-") as tmp:
            files = output(spot["diameter"], nodes, added, tools, state, Path(tmp))
    return state, view, files


def geometry(q, raw, source, mech, *, display=False, export=False, memo=None):
    if (
        source["ref"] != q.mount.model_dump(mode="json")
        or digest(raw) != source["sha256"]
        or source["form"]["spec"]["mechanism"] != mech["ref"]
    ):
        raise Conflict("请核对原安装版引用")
    if export or not display:
        memo = None
    cells = {}
    reused = []
    files = {}
    keys = {d: item_key(q, d, source, mech) for d in (20, 32)}
    if memo:
        scope = str(q.mount.id)
        token = memo.begin(scope, False)
        for d, k in keys.items():
            hit = memo.get(scope, token, k)
            if hit is not None:
                cells[d] = hit
                reused.append(d)
    if len(cells) < 2:
        with fence.BUSY:
            r, world = shape.recover(raw, source, mech)
            for d, (nodes, spot) in world.items():
                if d in cells:
                    continue
                state, view, parts = solve(q, nodes, spot, display, export)
                cells[d] = {"state": state, "view": view, "meter": r["meter"], "order": list(world)}
                files.update(parts)
    if memo:
        memo.publish(
            scope,
            token,
            {keys[d]: (memo.clock(), cell) for d, cell in cells.items() if d not in reused},
        )
    shape.require(
        cells[20]["order"] == cells[32]["order"] and cells[20]["meter"] == cells[32]["meter"]
    )
    states = [cells[d]["state"] for d in cells[20]["order"]]
    report = browser_numbers(
        {
            "format": FORMAT,
            "spec": q.model_dump(mode="json"),
            "mounting": source["form"]["expected"],
            "sourceSha256": source["sha256"],
            "mechanism": mech["ref"],
            "review": mech["form"]["spec"]["review"],
            "meter": cells[20]["meter"],
            "states": states,
            "issues": list(dict.fromkeys(v for s in states for v in s["issues"])),
            "pending": PENDING,
            "provisional": True,
            "production": False,
        }
    )
    result = {"report": report, "fingerprint": digest(encoded(report))}
    if display:
        result["views"] = {str(d): v["view"] for d, v in cells.items()}
        result["reused"] = reused
    return result, files


def package(form, revision, raw, proof, parts):
    q = form.spec
    info = [
        f"M12 工件保持研究第 {revision} 版。总装 mm，禁止据此放行生产。",
        form.note,
        "原件和上游决定在 mounting.zip。held 是工作位，clear 是移去桥板、离挡后再升至 50 的取件终位。",
        "每套替换自由端两枚压架螺钉，用加长件连接端架和原下爪。d20 和 d32 目录中的单件均已按工作位放置。工具仅单独占位。",
        "端杆贴自由端。上方压头贴外圆。不能借摩擦代替端面约束。自转、压痕、边缘公差、载荷、螺纹、防松、重复性和真实工具待核。",
        f"名义端杆 Ø{q.size}，拆桥工具 Ø{q.driver}。设上压头退 1，移走桥板和两枚桥板螺钉。保持件装卸顺序和手部空间待核。",
        "连续复核范围从轴心已抬高 2、离挡 1 开始，沿自由方向离挡至目标值，再竖直提到相对工作位 50。初始脱座、撤桥和整机换型尚未证明。",
    ]
    for s in proof["report"]["states"]:
        spot = s["interface"]
        info.append(
            f"Ø{s['diameter']}，{spot['datum']} 靠挡，换下 {' / '.join(spot['removed'])}。沿 Y{'+' if spot['side'] > 0 else '-'} 退杆 {s['path']['release']}，目标离挡 {q.draw}。"
        )
        if q.step32 and s["diameter"] == 32:
            info.append(
                f"Ø32 另选 Ø30 台阶。Ø4 压头细端长 2，接触 Z {spot['step']['height']:.6f}，距大径段 {s['work']['shoulderGap']}。待确认允许受压面、倒角、台肩公差及压痕。"
            )
    files = {
        **parts,
        "mounting.zip": raw,
        "holding.json": encoded(
            {"save": form.model_dump(mode="json"), "revision": revision, "proof": proof}
        ),
        "readme.txt": ("\n".join(info) + "\n").encode(),
    }
    files["sha256.txt"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for k, v in sorted(files.items()):
            header = ZipInfo(k)
            header.create_system = 0
            z.writestr(header, v, compress_type=ZIP_DEFLATED)
    return buf.getvalue()
