"""Read only issued local handovers. The caller never supplies ZIP bytes or an object key."""

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from .engine import digest, encoded
from .metrology import CODES, require
from .projects import Conflict


def unpack(raw, expected):
    require(digest(raw) == expected)
    with ZipFile(BytesIO(raw)) as z:
        info = z.infolist()
        require(len(info) <= 160 and sum(v.file_size for v in info) < 96 * 1024**2)
        files = {item.filename: z.read(item) for item in info}
        require(len(files) == len(info))
    manifest = files.pop("sha256.txt").decode()
    require(manifest == "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)))
    return files


def report(raw, stamp):
    doc = json.loads(raw)
    require(doc["save"] == stamp["form"] and doc["revision"] == stamp["revision"])
    require(doc["save"]["operation"] == stamp["ref"]["id"])
    proof = doc["proof"]
    r = proof["report"]
    require(digest(encoded(r)) == proof["fingerprint"] == stamp["form"]["expected"])
    require(r["production"] is False and r["spec"] == stamp["form"]["spec"])
    return r


def site(row, hold, mech, step):
    spot = hold["interface"]
    d = row["diameter"]
    cut = row["cut"]
    require(d == hold["diameter"] == spot["diameter"] == mech["diameter"] == cut["d"])
    require(spot["side"] == -mech["joint"]["sign"] and spot["pad"] and not hold["issues"])
    require(row["land"]["name"] == spot["land"] == mech["joint"]["land"])
    require(row["end"]["name"] == spot["datum"] == mech["joint"]["datum"])
    require(cut["angle"] == 110 and cut["ok"] and cut["height"] == (47.79 if d == 20 else 40.47))
    require(row["mount"] == 0.1)
    pose = mech["axial"]["poses"][0]
    require(
        not pose["loading"]
        and pose["support"]["state"] == "seated"
        and abs(pose["z"] - spot["z"]) < 1e-7
    )
    require(
        ["pad", "shaft"] in hold["work"]["contacts"]
        and ["end", "shaft"] in hold["work"]["contacts"]
    )
    lines = []
    for i, (b, ray, local, geo) in enumerate(
        zip(row["beams"], spot["rays"], hold["work"]["beams"], pose["rays"], strict=True)
    ):
        code = CODES[i]
        require(
            all(x["code"] == code and x["origin"] == [22, i * 2, 63] for x in (b, ray, local, geo))
        )
        require(b["window"] == ray["window"] == geo["window"] == ([3, 7] if i == 0 else [6, 10]))
        require(
            b["trial"] == ray["trial"] == geo["trial"] and b["name"] == ray["name"] == spot["land"]
        )
        require(b["hit"] == ray["hit"] == geo["hit"] == "target" and local["gap"] >= 0.5)
        require(b["edgeMargin"] > 0 and abs(b["length"] - ray["length"]) < 1e-6)
        require(
            all(
                max(abs(x - y) for x, y in zip(a["point"], ray["point"], strict=True)) < 1e-6
                for a in (local, b, geo)
            )
        )
        require(
            abs(ray["point"][0] + ray["length"] - 22) < 1e-6 and ray["point"][1:] == [2 * i, 63]
        )
        lines.append(
            {
                k: b[k]
                for k in (
                    "code",
                    "point",
                    "origin",
                    "window",
                    "trial",
                    "distance",
                    "length",
                    "edgeMargin",
                )
            }
            | {"gap": local["gap"], "nearest": local["nearest"], "band": ray["band"]}
        )
    require(len(lines) == 2)
    return {
        "diameter": d,
        "mount": row["mount"],
        "height": cut["height"],
        "angle": cut["angle"],
        "cut": cut,
        "land": spot["land"],
        "datum": spot["datum"],
        "side": spot["side"],
        "pad": spot["pad"],
        "heldSha256": digest(step),
        "beams": lines,
        "z": spot["z"],
    }


def extract(raw, parent, mount, mech, review):
    try:
        files = unpack(raw, parent["sha256"])
        h = report(files["holding.json"], parent)
        require(
            h["format"] == "cad-design/M12-holding-1"
            and not h["issues"]
            and h["spec"]["mount"] == mount["ref"]
        )
        require(h["sourceSha256"] == mount["sha256"] and h["mounting"] == mount["form"]["expected"])
        mf = unpack(files["mounting.zip"], mount["sha256"])
        a = report(mf["mounting.json"], mount)
        require(
            a["spec"]["mechanism"] == h["mechanism"] == mech["ref"]
            and a["sourceSha256"] == mech["sha256"]
        )
        af = unpack(mf["mechanism.zip"], mech["sha256"])
        body = report(af["assembly.json"], mech)
        v = json.loads(af["review.json"])
        require(v["review"] == h["review"] == body["spec"]["review"] == review["ref"])
        require(all(v[k] == review[k] for k in ("series", "revision", "form", "proof")))
        base = v["proof"]["report"]
        require(digest(encoded(base)) == v["proof"]["fingerprint"] == v["form"]["expected"])
        require(base["decision"]["range"] == h["meter"] == a["meter"] == body["head"]["range"])
        query = base["query"]
        require(
            query == v["form"]["query"] and query["microns"] in (30, 32) and not query["screen"]
        )
        states = []
        for row, held, mechanical in zip(base["states"], h["states"], body["states"], strict=True):
            states.append(site(row, held, mechanical, files[f"held-{row['diameter']}.step"]))
        require(sorted(s["diameter"] for s in states) == [20, 32])
        require(
            all(
                b["trial"][0] == b["window"][0]
                and abs(b["trial"][1] - b["window"][1] - query["extension"]) < 1e-6
                for s in states
                for b in s["beams"]
            )
        )
        return {
            "hold": parent["ref"],
            "revision": parent["revision"],
            "sha256": parent["sha256"],
            "mount": mount["ref"],
            "mechanism": mech["ref"],
            "review": v["review"],
            "root": query["microns"],
            "pitch": query["pitch"],
            "meter": h["meter"],
            "states": states,
        }
    except (
        IndexError,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
        RuntimeError,
        OSError,
        BadZipFile,
    ) as exc:
        raise Conflict("保持版与原评审、量程或交接文件不一致") from exc


def package(form, revision, raw, proof):
    r = proof["report"]
    status = "距离和轴心要求在本次假设下满足" if r["distanceOnly"] else "仍有轴心、量程或预留问题"
    notes = [
        f"M12 量程需求第 {revision} 版 · 仅供协调 · 量测组未签认 · 禁止据此放行生产",
        form.note,
        status + "。检测头和基座未移动。原始记录见 holding.zip。",
        f"沿原测线负 X，交线总偏差单位 μm，其他长度 mm。原评审 {r['source']['meter']['status']}，本次预留 {form.spec.reserve}。",
        "核对实际被测量、量测方法、校准、测头能力、重复性、测量不确定度、判废规则和工件受压变形。",
        "每次只装一批。nominal 为工作位，near 和 far 为独立极限组合，不是同时存在的装配姿态。",
    ]
    rows = [
        "diameter,ray,pose,diameter_mm,half_angle_deg,root_mm,centre_z,hit_x,ray_y,head_allowance,reading,near,far,reserve,net_margin"
    ]
    for state in r["states"]:
        d = state["diameter"]
        notes.append(
            f"Ø{d} · {state['land']} · {state['datum']} 靠挡。交线总偏差 ±{state['chain']['rootUm']} μm。"
        )
        for line in state["lines"]:
            a, b = line["test"]
            notes.append(
                f"{line['code']} 提议 [{a}, {b}]，扣预留余量 {line['candidate']['net']['margin']:.9f}。"
            )
            for label in ("nominal", "near", "far"):
                x = state["chain"]["poses"][label]
                margin = min(x["reading"] - a, b - x["reading"]) - form.spec.reserve
                rows.append(
                    ",".join(
                        map(
                            str,
                            [
                                d,
                                line["code"],
                                label,
                                x["d"],
                                x["beta"],
                                x["root"],
                                x["z"],
                                x["hitX"],
                                line["origin"][1],
                                x["offset"],
                                x["reading"],
                                a,
                                b,
                                form.spec.reserve,
                                margin,
                            ],
                        )
                    )
                )
    files = {
        "holding.zip": raw,
        "metrology.json": encoded(
            {"revision": revision, "save": form.model_dump(mode="json"), "proof": proof}
        ),
        "limits.csv": ("\n".join(rows) + "\n").encode(),
        "readme.txt": ("\n".join(notes) + "\n").encode(),
    }
    files["sha256.txt"] = "".join(f"{digest(files[k])}  {k}\n" for k in sorted(files)).encode()
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        for key, data in sorted(files.items()):
            info = ZipInfo(key)
            info.create_system = 0
            z.writestr(info, data, compress_type=ZIP_DEFLATED)
    return buf.getvalue()
