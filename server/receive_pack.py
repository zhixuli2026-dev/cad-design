"""Bounded, in-memory reader for the versioned M12 engineering package."""

import json
import math
import stat
import struct
import zlib
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from .engine import digest
from .projects import Conflict

MIB = 1024**2
LIMIT = 8 * MIB
ROOT = [
    "rebuild.json",
    "seat-32.sc",
    "profile.json",
    "seat-32.step",
    "held-20.step",
    "held-32.step",
    "clear-20.step",
    "clear-32.step",
    "impact.zip",
]
HARDWARE = [
    "bridge",
    "cap0",
    "cap1",
    "end",
    "pad",
    "frame",
    "endTool",
    "capTool0",
    "capTool1",
    "padTool",
    "anchor0",
    "anchor1",
    "footTool0",
    "footTool1",
]
LAYERS = (
    ("改型", ROOT),
    ("工艺通知", ["impact.json", "source.zip"]),
    ("量程", ["holding.zip", "limits.csv", "metrology.json"]),
    (
        "保持",
        [
            "holding.json",
            "mounting.zip",
            "held-20.step",
            "held-32.step",
            "clear-20.step",
            "clear-32.step",
            *[f"d{d}/{k}.step" for d in (20, 32) for k in HARDWARE],
        ],
    ),
    (
        "安装",
        [
            "bolt.step",
            "driver.step",
            "installed-20.step",
            "installed-32.step",
            "mechanism.zip",
            "mounting.json",
            "shoe.step",
            "yoke.step",
        ],
    ),
    (
        "机构",
        [
            "assembly-20.step",
            "assembly-32.step",
            "assembly.json",
            "blank-seed.json",
            "frame/base.step",
            "frame/carrier.step",
            "frame/head.step",
            "frame/neighbor.step",
            "frame/seat-20.step",
            "frame/seat-32.step",
            "jaw-seed.json",
            "review.json",
            "screw-seed.json",
            "screw.sc",
            "screw.step",
            "shaft-20.step",
            "shaft-32.step",
            "stop-common/blank.sc",
            "stop-common/blank.step",
            "stop-common/jaw.sc",
            "stop-common/jaw.step",
        ],
    ),
)
NATIVE = {
    "container.json",
    "document.json",
    "cache/bodies.bin",
    "cache/model.json",
    "cache/thumbnail.json",
    "cache/thumbnail.png",
}
BAD = (
    BadZipFile,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    OverflowError,
    RecursionError,
    UnicodeError,
    zlib.error,
    EOFError,
    RuntimeError,
    struct.error,
    StopIteration,
    ArithmeticError,
    OSError,
)


def require(ok, reason):
    if not ok:
        raise Conflict(reason)


def pairs(items):
    obj = dict(items)
    require(len(obj) == len(items), "工程记录包含重名字段，无法判断采用值。")
    return obj


def number(v):
    n = float(v)
    require(math.isfinite(n), "数值必须有限。")
    return n


def document(raw):
    require(0 < len(raw) <= MIB, "工程记录为空或超出大小限制。")
    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=number, parse_float=number
    )
    require(isinstance(data, dict), "缺少工程对象。")
    return data


class Budget:
    def __init__(self):
        self.left = 32 * MIB

    def files(self, raw, names, label):
        # These writers produce single-disk ZIPs, without comment, prefix, encryption or ZIP64.
        require(
            22 < len(raw) <= LIMIT and raw[:4] == b"PK\x03\x04" and raw[-22:-18] == b"PK\x05\x06",
            f"{label}归档格式错误。",
        )
        disk, first, count, total, length, start, comment = struct.unpack("<HHHHIIH", raw[-18:])
        require(
            disk == first == comment == 0
            and count == total <= 64
            and start + length + 22 == len(raw)
            and length <= 32768,
            f"{label}目录无效或过大。",
        )
        with ZipFile(BytesIO(raw)) as z:
            items = z.infolist()
            actual = [i.orig_filename for i in items]
            require(len(actual) == len(set(actual)) == total, f"{label}有重名文件。")
            require(set(actual) <= names, f"{label}含未约定名称或路径。")
            missing = sorted(names - set(actual))
            if missing:
                raise Conflict(f"{label}缺件 {missing[0]}，请重新交付完整版本。")
            data = {}
            for info in items:
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(
                    kind in (0, stat.S_IFREG)
                    and not info.external_attr & 0x10
                    and info.compress_type in (ZIP_DEFLATED, ZIP_STORED)
                    and not info.flag_bits & 1
                    and info.filename == info.orig_filename,
                    f"{label}不接受链接、目录或加密内容。",
                )
                require(
                    0 < info.file_size <= min(4 * MIB, self.left)
                    and info.file_size <= max(4096, info.compress_size * 180),
                    f"{label}文件展开量超限。",
                )
                with z.open(info) as stream:
                    b = stream.read(info.file_size + 1)
                require(len(b) == info.file_size, f"{label}文件大小不符。")
                data[info.filename] = b
                self.left -= len(b)
        return data


def inspect(raw, expected):
    require(0 < len(raw) <= LIMIT and digest(raw) == expected, "包摘要与交接单不符，可能拿错版本。")
    budget = Budget()
    out = []
    for label, keys in LAYERS:
        files = budget.files(raw, set(keys) | {"readme.txt", "sha256.txt"}, label)
        lines = files.pop("sha256.txt").decode("utf-8")
        require(
            lines == "".join(f"{digest(files[name])}  {name}\n" for name in sorted(files)),
            f"{label}内的文件与清单不符。",
        )
        for name, content in files.items():
            if name.endswith(".sc"):
                native = budget.files(content, NATIVE, name)
                document(native["document.json"])
            elif name.endswith(".json"):
                document(content)
            elif name.endswith(".step"):
                require(
                    content.startswith(b"ISO-10303-21;")
                    and content.rstrip().endswith(b"END-ISO-10303-21;"),
                    f"{name} 不是完整的 STEP。",
                )
            elif name.endswith(".zip"):
                raw = content
        out.append(files)
    return out
