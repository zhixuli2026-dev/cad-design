"""Rebuild one M12 insert in the original assembly frame, mm and degrees."""

import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from OCP.gp import gp_Dir, gp_Lin, gp_Pnt
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector
from OCP.TopAbs import TopAbs_SOLID

from . import fence, holding, mounting, mounting_motion, mounting_shape, seat
from . import holding_checks as clearance
from . import holding_shape as host
from . import metrology as meter
from .assembly import relation
from .chain_check import mesh
from .changeover import browser_numbers
from .engine import digest, encoded
from .inspection import parts
from .mechanism_geometry import assembly, read, solid_info
from .metrology_source import unpack
from .projects import Conflict
from .seat_check import ORIGIN, measure_seat, translated


def check(ok):
    if not ok:
        raise Conflict("改型支承、工件或受保护的装配位置不符，请重开原工位。")


def clean(v):
    # Compare geometric invariants, never a timestamp in STEP or the tessellation order.
    if isinstance(v, dict):
        return {k: clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, float):
        return round(v, 7)
    return v


def dimensions(nodes):
    return {k: solid_info(v) for k, v in nodes.items()}


def placed(nodes, goal):
    """A fresh STEP read must recover all issued solids, regardless of their order."""
    candidates = [(solid_info(v), v) for v in parts(nodes, TopAbs_SOLID)]
    found = {}
    check(len(candidates) == len(goal))
    for key, target in goal.items():
        hits = [
            v
            for v in candidates
            if max(abs(x - y) for x, y in zip(v[0], target, strict=True)) < 1e-4
        ]
        check(len(hits) == 1)
        candidates.remove(hits[0])
        found[key] = hits[0][1]
    check(not candidates)
    return found


def rays(shaft, spot, chain):
    probe = IntCurvesFace_ShapeIntersector()
    probe.Load(shaft, 1e-7)
    for i, ray in enumerate(spot["rays"]):
        origin = ray["origin"]
        check(origin == [22, i * 2, 63] and ray["name"] == spot["land"])
        probe.Perform(gp_Lin(gp_Pnt(*origin), gp_Dir(-1, 0, 0)), 0, 45)
        check(probe.IsDone() and probe.NbPnt() >= 2)
        length = min(probe.WParameter(j) for j in range(1, probe.NbPnt() + 1))
        check(abs(length - chain["poses"]["nominal"]["physical"]) < 1e-6)
        ray.update(point=[22 - length, origin[1], 63], length=length)


def contacts(nodes, seat_part):
    pairs = {}
    for key, shape in nodes.items():
        if key == "seat":
            continue
        v = relation(seat_part, shape)
        check(v["status"] == ("contact" if key in {"shaft", "base", "yoke"} else "separate"))
        pairs[key] = [v["status"], v["gap"]]
    return pairs


def witness(shaft, spot, trail):
    # One removable obstacle in the exit corridor only. Its centre tracks the measured
    # land after axial withdrawal. The lower edge is above the largest working radius.
    slide = trail["draw"] * spot["side"]
    center = spot["z"]
    check(
        any(low <= -0.25 and high >= 0.25 and radius == 16 for low, high, radius in spot["rings"])
    )
    box = [-2, slide - 0.25, 86, 2, slide + 0.25, 88]
    block = host.brick(box[0], box[3], box[1], box[4], box[2], box[5])

    def at(z):
        return clearance.proof(host.move(shaft, 0, slide, z), block)

    entry = 86 - center - 16
    proof = {
        "box": box,
        "first": entry,
        "start": at(trail["raise"]),
        "entry": at(entry),
        "mid": at(entry + 1),
        "end": at(trail["out"]),
    }
    check(trail["raise"] < entry < entry + 1 < trail["out"])
    check(
        proof["start"]["gap"] >= 0.5
        and proof["end"]["gap"] >= 0.5
        and proof["entry"]["gap"] == 0
        and proof["entry"]["volume"] == 0
        and proof["mid"]["volume"] > 0
    )
    return proof, block


def rebuild(held, mount, mech, change, height, intruder, *, display=False, export=False):
    files = unpack(held, digest(held))
    old = json.loads(files["holding.json"])["proof"]["report"]
    q = holding.Spec.model_validate(old["spec"])
    fixture = mounting.Spec.model_validate(mount["form"]["spec"])
    check(q.style == "both" and q.bar == "off" and not old["issues"])
    state = next(s for s in old["states"] if s["diameter"] == 32)
    original = state["interface"]
    stock = seat.build_seat(32, 120, height)
    with fence.BUSY, TemporaryDirectory(prefix="cad-rebuild-") as tmp:
        path = Path(tmp)
        local = read(path, "insert.step", stock.step)
        inspected = measure_seat(local, 32, 120, height)
        check(inspected["ok"])
        mounted, world = host.recover(files["mounting.zip"], mount, mech)
        nodes, spot = world[32]
        port = next(s["interface"] for s in mounted["states"] if s["diameter"] == 32)
        check(original == host.select_pad(q, spot))
        before = dimensions(nodes)
        body = translated(local, ORIGIN)
        bores = mounting_shape.holes(body)
        check(bores == port["bores"] and solid_info(body)[:5] == before["seat"][:5])
        # Equation verified against both physical planes in the new STEP.
        entry = next(s for s in change["states"] if s["diameter"] == 32)
        chain = meter.chain(
            entry | {"angle": inspected["angle"], "height": inspected["height"]}, 32
        )
        check(chain["axisOk"])
        z = chain["poses"]["nominal"]["z"]
        delta = z - original["z"]
        shaft = host.move(nodes["shaft"], 0, 0, delta)
        nodes.update(seat=body, shaft=shaft)
        spot = deepcopy(spot)
        spot.update(z=z, top=z + 16, rings=host.turning(shaft, 32, z))
        check(spot["rings"] == original["rings"] and abs(delta) < 0.02)
        rays(shaft, spot, chain)
        check(relation(shaft, nodes["jaw"])["status"] == "contact")
        pairs = contacts(nodes, body)
        for key, part in nodes.items():
            if key not in ("shaft", "seat", "jaw"):
                check(relation(shaft, part)["status"] == "separate")
        pins = mounting_motion.locate(fixture, port | {"bores": bores})
        check(fixture.locators == "relieved" and pins["alternatives"]["relieved"]["reserve"] >= 0)
        approach = mounting_motion.passage(fixture, spot["side"], nodes["yoke"], nodes)
        check(not approach["first"])
        spot = host.select_pad(q, spot)
        added, tools = host.hardware(q, spot)
        work = clearance.work(nodes, added, tools, spot)
        if q.step32:
            work["shoulderGap"] = host.check_shoulder(spot, added["pad"])
        trail = clearance.sequence(q, nodes, added, spot)
        issues = clearance.verdict(q, spot, work, trail)
        check(
            not issues
            and spot["pad"]
            and ["pad", "shaft"] in work["contacts"]
            and ["end", "shaft"] in work["contacts"]
        )
        current = nodes | added
        stats = dimensions(current)
        before.update({k: state["geometry"][k] for k in added})
        changed = sorted(k for k in stats if before[k] != stats[k])
        check(changed == ["pad", "seat", "shaft"] and len(stats) == 24)
        placed(read(path, "original.step", files["held-32.step"]), before)
        check(abs((stats["pad"][2] - before["pad"][2]) - delta) < 2e-5)
        neighbor = None
        scene = current.copy()
        if intruder:
            neighbor, scene["obstacle"] = witness(shaft, spot, trail)
            issues.append("exit")
        view = {k: mesh(v) for k, v in scene.items()} if display else {}
        outputs = {}
        if export:
            check(not issues)
            opened = nodes | clearance.released(added, spot["side"], trail["release"])
            opened["shaft"] = host.move(shaft, 0, spot["side"] * trail["draw"], trail["out"])
            outputs = {
                "seat-32.step": stock.step,
                "seat-32.sc": stock.native,
                "profile.json": encoded(seat.seat_script(120, height)),
                "held-32.step": assembly(path / "held.step", current, count=24),
                "clear-32.step": assembly(path / "out.step", opened, count=20),
                "held-20.step": files["held-20.step"],
                "clear-20.step": files["clear-20.step"],
            }
            placed(read(path, "reread.step", outputs["held-32.step"]), stats)
        lines = []
        for row, beam in zip(entry["lines"], work["beams"], strict=True):
            lines.append(
                {
                    "code": row["code"],
                    "point": beam["point"],
                    "clearance": beam["gap"],
                    "original": meter.evaluate(chain, row["window"], 0)["full"]["margin"],
                    "trial": meter.evaluate(chain, row["test"], change["spec"]["reserve"])["net"][
                        "margin"
                    ],
                }
            )
        report = {
            "angle": inspected["angle"],
            "height": height,
            "origin": ORIGIN,
            "mountArea": inspected["mountArea"],
            "bores": bores,
            "chain": chain,
            "lines": lines,
            "oldZ": original["z"],
            "shiftZ": delta,
            "reach": spot["reach"],
            "datum": spot["datum"],
            "land": spot["land"],
            "pad": spot["pad"],
            "side": spot["side"],
            "mount": approach,
            "locators": pins,
            "contacts": pairs,
            "work": work,
            "trail": trail,
            "small": digest(files["held-20.step"]),
            "station": digest(files["held-32.step"]),
            "prior": before,
            "bodies": stats,
            "changed": changed,
            "obstacle": neighbor,
            "issues": issues,
        }
        return browser_numbers(clean(report)), view, outputs
