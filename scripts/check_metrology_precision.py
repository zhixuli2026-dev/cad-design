"""Compare 57 full M12 reports against a local, offline Linux service image."""

import argparse
import json
import subprocess

from server import metrology as m
from server import metrology_plan as plan
from server import metrology_source as source

from .check_metrology import ROOT


def fixture(folder):
    path = ROOT.parent / "v054" / folder
    j = json.loads((path / "journal.json").read_bytes())
    s = source.extract(
        (path / "first.zip").read_bytes(), j["first"], j["parent"], j["mechanical"], j["review"]
    )
    return m.initial(m.Ref.model_validate(s["hold"]), s), s


def inputs():
    examples = [fixture(name) for name in ("service", "gl", "transfer")]
    q, s = examples[-1]
    for n in range(10, 61):
        yield plan.patch(q, root20=n, root32=70 - n), s
    yield from examples
    for q, s in examples:
        yield plan.propose(plan.patch(q, reserve=0.2), s), s


def samples(image=None):
    entries = list(inputs())
    if image is not None:
        code = """
import sys,json
from server import metrology as m
print(json.dumps([m.compute(m.Spec.model_validate(q),s) for q,s in json.load(sys.stdin)]))
"""
        command = [
            "docker",
            "run",
            "--pull",
            "never",
            "--rm",
            "--read-only",
            "--network",
            "none",
            "-i",
            "--entrypoint",
            "python",
            image,
            "-c",
            code,
        ]
        payload = json.dumps([(q.model_dump(mode="json"), s) for q, s in entries]).encode()
        results = json.loads(subprocess.check_output(command, input=payload, timeout=120))
        assert len(results) == len(entries)
    rows = []
    for i, (q, s) in enumerate(entries):
        p = m.compute(q, s)
        if image is not None:
            assert results[i] == p, ("different full result", i, q.root20, q.root32)
        rows.append(
            {
                "source": s["sha256"],
                "root20": q.root20,
                "root32": q.root32,
                "reserve": q.reserve,
                "common": p["fingerprint"],
            }
        )
    return rows


def recorded():
    return json.loads((ROOT / "precision.json").read_bytes())["repeated"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="cad-design-workbench:v055")
    args = parser.parse_args()
    data = samples(args.image)
    assert len(data) == 57 and data == recorded()
    print("57 reports agree with the offline service and the stored fingerprints")
