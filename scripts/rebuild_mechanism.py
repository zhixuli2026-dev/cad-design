"""Edit exported study parts directly, without a CAD Design service, database or source script."""

import json
import subprocess
from io import BytesIO
from math import pi
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from .check_mechanism import ROOT, almost, driver, fence, native, one, sha, stamp

# Input .sc files are executable design documents. Only use the two published synthetic packets.
PAIRS = [
    (
        "service",
        "stop-common",
        6.675,
        7,
        "977ec77c85b42b5e2d76271cf93179b7a5cd547e0a7c6f419c26a33f5bb95da2",
        "b84ff6378be53821271e857ccb7f0ed4ca8d537b9ef83b8ba01917fb3e51cf89",
    ),
    (
        "gl",
        "stop-20",
        16.925,
        16.75,
        "905f4bc1fc26f2f5f03abc61f0df97ae38a3c9f17c67a03b30a798d0e1694c7f",
        "061d5d5a6a4b42f20e6d8cf577907b8c14fd96610b0c00cbe16d8c148c7fc67a",
    ),
]


def pinned(label, name, digest):
    buf = (ROOT / label / f"{name}.zip").read_bytes()
    if sha(buf) != digest:
        raise ValueError("Only the published examples may be used here")
    with ZipFile(BytesIO(buf)) as z:
        return {k: z.read(k) for k in z.namelist() if k.endswith((".sc", ".step"))}


def edit(cli, doc, param, value):
    with TemporaryDirectory(prefix="cad-v051-offline-") as tmp:
        dest = Path(tmp)
        (dest / "previous.sc").write_bytes(doc)
        # Solidcraft stores the target stem in document.name. Reuse it to test the entire document.
        name = "screw.sc" if param == "stem" else "fence.sc"
        for args in [
            ["previous.sc", "--param", f"{param}={value:.6f} mm", "--save", name],
            [name, "--out", "new.step"],
        ]:
            subprocess.run(
                [cli, "run", *args, "--quiet"], cwd=tmp, timeout=60, check=True, capture_output=True
            )
        saved = (dest / name).read_bytes()
        native(saved, param, value)
        return saved, (dest / "new.step").read_bytes()


def compare(step, reference):
    actual = one(step)
    target = one(reference)
    for a, b in zip(stamp(actual), stamp(target), strict=True):
        almost(a, b)
    mass = fence.volume(actual)
    diff = mass + fence.volume(target) - 2 * fence.overlap(actual, target)
    almost(diff, 0)
    return {"volume": round(mass, 6), "symmetricDifference": round(abs(diff), 8)}


def verify(cli):
    version = subprocess.check_output([cli, "--version"], timeout=10, text=True).strip()
    if version != "solidcraft-cli 0.62.0":
        raise ValueError(version)
    results = {}
    for label, group, first, second, src, dst in PAIRS:
        old = pinned(label, "first", src)
        new = pinned(label, "second", dst)
        for part, radius in [("blank", 2.1), ("jaw", 2.5)]:
            key = f"{group}/{part}"
            doc = old[key + ".sc"]
            runs = []
            for reach, ref in [(second, new), (first, old)]:
                doc, step = edit(cli, doc, "reach", reach)
                driver(step, reach, radius)
                same = compare(step, ref[key + ".step"])
                assert native(doc, "reach", reach) == native(ref[key + ".sc"], "reach", reach)
                runs.append({"reach": reach, **same})
            results[key] = runs
        if label == "service":
            doc = old["screw.sc"]
            changed, step = edit(cli, doc, "stem", 12)
            v = fence.volume(one(step))
            almost(v - fence.volume(one(old["screw.step"])), pi * 2.5**2)
            restored, back = edit(cli, changed, "stem", 11)
            assert native(restored, "stem", 11) == native(doc, "stem", 11)
            results["screw"] = [
                {"stem": 12, "volume": round(v, 6)},
                {"stem": 11, **compare(back, old["screw.step"])},
            ]
    return {"kernel": version, "parts": results}


if __name__ == "__main__":
    import os

    print(json.dumps(verify(Path(os.environ["CAD_SOLIDCRAFT_CLI"]).resolve(strict=True)), indent=2))
