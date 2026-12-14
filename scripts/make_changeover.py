"""Reproduce the two installed inserts and first-hit witnesses from public STEP files.

Run as a standalone process. The online solver has no STEP reader or kernel process.
"""

import json
from math import isclose, radians, sin
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.gp import gp_Ax2, gp_Dir, gp_Lin, gp_Pnt, gp_Trsf
from OCP.IntCurvesFace import IntCurvesFace_ShapeIntersector

from server import assessment, practice, section
from server.assembly import relation
from server.chain_check import mesh
from server.engine import digest, encoded
from server.incoming_check import rigid
from server.inspection import read_shape
from server.seat import seat_script
from server.seat_check import ORIGIN, measure_seat, translated
from server.sight_check import channel, launch

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data"
SCREEN = [[18, 1.5, 62], [19, 2.5, 64]]


def witness(beam, shaft, objects, screen):
    start = beam["origin"]
    axis = beam["direction"]
    line = gp_Lin(gp_Pnt(*start), gp_Dir(*axis))
    cuts = IntCurvesFace_ShapeIntersector()
    cuts.Load(shaft, 1e-7)
    cuts.Perform(line, 0, 50)
    assert cuts.IsDone() and cuts.NbPnt() == 2
    i = min((1, 2), key=cuts.WParameter)
    distance = cuts.WParameter(i)
    end = list(cuts.Pnt(i).Coord())
    paths = [channel(k, body, start, axis, end, distance) for k, body in objects.items()]
    assert all(check["status"] == "clear" for check in paths)
    test = channel("screen", screen, start, axis, end, distance)
    assert test["status"] == ("blocked" if beam["code"] == "P02" else "clear")
    return {"distance": distance, "end": end, "channels": paths, "screen": test}


def make(root):
    task, files = practice.load(practice.SOURCE)
    screen = BRepPrimAPI_MakeBox(*(gp_Pnt(*v) for v in SCREEN)).Shape()
    result = {
        "source": practice.SOURCE,
        "axisY": [-36, 36],
        "screen": SCREEN,
        "meshes": {"screen": mesh(screen)},
        "parts": {},
    }
    bodies = {}
    for key, pose in (("head", task["pose"]), ("neighbor", task["neighbors"][0]["pose"])):
        raw = files[key + ".step"]
        assert digest(raw) == pose["sha256"]
        path = root / (key + ".step")
        path.write_bytes(raw)
        body = read_shape(path)
        bodies[key] = BRepBuilderAPI_Transform(body, rigid(pose), False).Shape()
    for ray in task["rays"]:
        s = ray["source"]
        pos, unit, orthogonal = launch(
            {"local": [float(s[k]) for k in "xyz"], "axis": s["axis"]},
            task["pose"],
            bodies["head"],
        )
        assert orthogonal and unit == ray["direction"] and pos == ray["origin"]
    mounts = {}
    for p, sha in assessment.REFERENCES.items():
        with ZipFile(DATA / f"v033/M12-{p}.zip") as z:
            assert digest(z.read("review.json")) == sha
            report = json.loads(z.read("review.json"))
            xf = gp_Trsf()
            face = task["pose"]["x"] + 6 + report["values"]["wall"]
            xf.SetValues(-1, 0, 0, face, 0, -1, 0, -report["layout"]["span"] / 2, 0, 0, 1, 30)
            mounts[str(p)] = {}
            for k in ("carrier", "base"):
                path = root / (k + ".step")
                path.write_bytes(z.read(path.name))
                local = read_shape(path)
                mounts[str(p)][k] = (
                    translated(local, [-36, -24, 20])
                    if k == "base"
                    else BRepBuilderAPI_Transform(local, xf, False).Shape()
                )
    for d, spec in section.BASE.items():
        diameter = int(d)
        angle, height = spec["angle"], spec["height"]
        with ZipFile(DATA / "v02/support-v02.zip") as z:
            raw = z.read(f"baseline/{d}/design.step")
            assert json.loads(z.read(f"baseline/{d}/profile.json")) == seat_script(angle, height)
        if d == "32":
            assert files["seat.step"] == raw
        path = root / "insert.step"
        path.write_bytes(raw)
        original = read_shape(path)
        audit = measure_seat(original, diameter, angle, height)
        assert audit["ok"]
        seat = translated(original, ORIGIN)
        z0 = height + diameter / (2 * sin(radians(angle / 2)))
        axis = gp_Ax2(gp_Pnt(0, -36, z0), gp_Dir(0, 1, 0))
        shaft = BRepPrimAPI_MakeCylinder(axis, diameter / 2, 72).Shape()
        assert BRepCheck_Analyzer(shaft).IsValid()
        assert relation(seat, shaft)["status"] == "contact"
        if d == "20":
            result["meshes"].update(shaft=mesh(shaft), seat=mesh(seat))
        else:
            assert isclose(task["station"]["shaftZ"], z0, abs_tol=1e-9)
        record = {
            **spec,
            "z": z0,
            "translation": ORIGIN,
            "step": digest(raw),
            "top": audit["bounds"][-1] + ORIGIN[2],
            "pitches": {},
        }
        for pitch, mount in mounts.items():
            objects = {**bodies, **mount, "seat": seat}
            for name, body in (bodies | mount).items():
                assert relation(seat, body)["status"] == (
                    "contact" if name == "base" else "separate"
                )
                assert relation(shaft, body)["status"] == "separate"
            rays = {r["code"]: witness(r, shaft, objects, screen) for r in task["rays"]}
            record["pitches"][pitch] = rays
        result["parts"][d] = record
    return result


def generate():
    with TemporaryDirectory(prefix="cad-changeover-") as tmp:
        return encoded(make(Path(tmp)))


if __name__ == "__main__":
    raw = generate()
    print(digest(raw), len(raw))
    (assessment.ROOT / "changeover.json").write_bytes(raw)
