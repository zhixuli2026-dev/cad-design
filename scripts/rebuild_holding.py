"""Rebuild the trusted service example from one nested installation and saved inputs."""

import json
from zipfile import ZipFile

from server import holding as model

from .check_holding import ROOT
from .check_mounting import identify, read, sha, signed, solids, stamp, unpack


def shapes(raw):
    values = [stamp(b) for b in solids(read(raw))]
    return signed(sorted([[round(n, 4) for n in dims] for dims in values]))


def rebuild(root=ROOT):
    folder = root / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    parent = j["parent"]
    assert sha((folder / "first.zip").read_bytes()) == j["first"]["sha256"]
    with ZipFile(folder / "first.zip") as archive:
        seed = archive.read("mounting.zip")
    assert sha(seed) == parent["sha256"]
    results = []
    for name in ("first", "second", "third"):
        record = j[name]
        data = unpack((folder / (name + ".zip")).read_bytes(), record["sha256"])
        assert data["mounting.zip"] == seed
        cmd = model.Save.model_validate(record["form"])
        proof, output = model.geometry(cmd.spec, seed, parent, j["mechanical"], export=True)
        assert proof["fingerprint"] == cmd.expected
        assert json.loads(data["holding.json"])["proof"] == proof
        assert set(output) == {k for k in data if k.endswith(".step")}
        signatures = {}
        for k, v in output.items():
            expected = {i: b for i, b in enumerate(solids(read(data[k])))}
            assert len(expected) == (
                24 if k.startswith("held-") else 20 if k.startswith("clear-") else 1
            )
            _, check = identify(v, expected)
            assert check == shapes(data[k])
            signatures[k] = check
        results.append(
            {
                "revision": record["revision"],
                "size": cmd.spec.size,
                "fingerprint": cmd.expected,
                "bodies": signatures,
            }
        )
    a, b, c = results
    assert a["fingerprint"] == c["fingerprint"] != b["fingerprint"] and a["bodies"] == c["bodies"]
    for d in (20, 32):
        different = {f"d{d}/frame.step", f"d{d}/end.step", f"clear-{d}.step", f"held-{d}.step"}
        assert all(a["bodies"][k] != b["bodies"][k] for k in different)
        assert a["bodies"][f"d{d}/bridge.step"] == b["bodies"][f"d{d}/bridge.step"]
    return {"parent": parent["sha256"], "editions": results}


if __name__ == "__main__":
    print(json.dumps(rebuild(), indent=2, sort_keys=True))
