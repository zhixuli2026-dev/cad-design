"""Reconstruct the read-only workcell from public synthetic evidence. Run with -m."""

import json
from pathlib import Path
from zipfile import ZipFile

from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

from server import joint_model, joint_plan
from server.chain_check import mesh
from server.engine import digest, encoded
from server.incoming import Placement, inspect_part
from server.incoming_check import hardware, read_part, rigid

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs/evidence/data"


def main():
    root = ROOT / "server/lessons"
    root.mkdir(exist_ok=True)
    old = json.loads((DATA / "v022/joint-cases.json").read_bytes())["blocked"]
    chain = old["source"]
    source = chain["source"]
    prior = source["prior"]
    with ZipFile(DATA / "v02/support-v02.zip") as z:
        seat = z.read("baseline/32/design.step")
    head, neighbor = [(DATA / path).read_bytes() for path in ("v011/bridge.step", "v015/tab.step")]
    assets = {"seat": seat, "head": head, "neighbor": neighbor}
    poses = {"head": source["pose"], "neighbor": prior["neighbors"][0]["pose"]}
    assert digest(seat) == source["seat"]
    for name, raw in assets.items():
        if name != "seat":
            assert digest(raw) == poses[name]["sha256"]
        (root / (name + ".step")).write_bytes(raw)
    state = {
        "shaftZ": 60.002393420183296,
        "points": [[0, 0], [0, 64]],
        "stop": None,
        "target": prior["target"],
        "adopted": True,
    }
    inspection = prior["request"]["inspection"]
    rays = []
    for task, hit in zip(inspection["tasks"], chain["proof"]["cases"][0]["rays"], strict=True):
        assert task["code"] == hit["code"] and hit["status"] == "pass"
        rays.append(
            {
                "origin": hit["origin"],
                "direction": [-1, 0, 0],
                "code": hit["code"],
                "distance": hit["distance"],
                "source": task["sight"],
            }
        )
    basis = old["request"]["basis"]
    scene = {
        "basis": basis,
        "pose": poses["head"],
        "neighbors": prior["neighbors"],
        "station": state,
        "rays": rays,
        "original": {
            "chain": chain["receipt"],
            "joint": old["receipt"],
            "layout": old["layout"],
            "positions": old["proof"]["positions"],
            "volume": old["proof"]["plateVolume"],
        },
    }
    (root / "task.json").write_bytes(encoded(scene))
    spec = {
        "values": chain["plan"]["proposal"],
        "inputs": chain["plan"]["inputs"],
        "neighbors": prior["neighbors"],
        "target": prior["target"],
        "rays": rays,
        "joint": {
            **old["layout"],
            "depth": float(basis["depth"]),
            "radial": float(basis["radial"]),
        },
    }
    with ZipFile(DATA / "v022/joint-v022.zip") as z:
        parts = (spec, z.read("carrier.step"), z.read("base.step"))
    result = inspect_part(
        Placement.model_validate(poses["head"]), head, seat, state, chain=parts, fixed=[neighbor]
    )
    assert result["proof"] == old["proof"]
    shapes = hardware(root / "seat.step", state)
    layers = result["meshes"]
    for name in ["shaft", "seat"]:
        layers[name] = mesh(shapes[name])
    for name, pose in poses.items():
        shape, _ = read_part(root / (name + ".step"), assets[name])
        layers[name] = mesh(BRepBuilderAPI_Transform(shape, rigid(pose), False).Shape())
    (root / "workcell.json").write_bytes(encoded(layers))
    # Instant visual comparisons only. The formal check ignores these meshes.
    preview = {}
    for pitch in (19, 20, 21):
        b = joint_plan.Basis.model_validate({**basis, "pitch": str(pitch)})
        layout = joint_plan.solve(b, poses["head"]["x"], driver=13)
        members = joint_model.build(spec["values"], chain["plan"]["face"], layout)
        plan = {**spec, "joint": {**spec["joint"], **layout}}
        candidate = inspect_part(
            Placement.model_validate(poses["head"]),
            head,
            seat,
            state,
            chain=(plan, members["carrier.step"], members["base.step"]),
            fixed=[neighbor],
        )
        meshes = candidate["meshes"]
        preview[pitch] = {key: meshes[key] for key in ("carrier", "base")}
    (root / "previews.json").write_bytes(encoded({"shapes": preview, "short": meshes["driver"]}))
    hashes = {p.name: digest(p.read_bytes()) for p in root.glob("*") if p.is_file()}
    print(hashes)
    print("Source", digest(encoded(hashes)))


if __name__ == "__main__":
    main()
