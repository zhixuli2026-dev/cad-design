"""Rebuild the trusted service example from one nested mechanical edition and saved inputs."""

import json
from zipfile import ZipFile

from server import mounting as model

from .check_mounting import ROOT, identify, read, sha, signed, solids, stamp, unpack


def shapes(raw):
    values = [stamp(b) for b in solids(read(raw))]
    return signed(sorted([[round(n, 4) for n in dims] for dims in values]))


def rebuild(root=ROOT):
    folder = root / "service"
    j = json.loads((folder / "journal.json").read_bytes())
    parent = j["parent"]
    assert sha((folder / "first.zip").read_bytes()) == j["first"]["sha256"]
    with ZipFile(folder / "first.zip") as archive:
        seed = archive.read("mechanism.zip")
    assert sha(seed) == parent["sha256"]
    results = []
    for name in ("first", "second", "third"):
        record = j[name]
        data = unpack((folder / (name + ".zip")).read_bytes(), record["sha256"])
        assert data["mechanism.zip"] == seed
        cmd = model.Save.model_validate(record["form"])
        proof, output = model.geometry(cmd.spec, seed, parent, export=True)
        assert proof["fingerprint"] == cmd.expected
        assert json.loads(data["mounting.json"])["proof"] == proof
        assert set(output) == {k for k in data if k.endswith(".step")}
        signatures = {}
        for k, v in output.items():
            expected = {i: b for i, b in enumerate(solids(read(data[k])))}
            assert len(expected) == (18 if k.startswith("installed-") else 1)
            _, check = identify(v, expected)
            assert check == shapes(data[k])
            signatures[k] = check
        results.append(
            {
                "revision": record["revision"],
                "thickness": cmd.spec.thickness,
                "fingerprint": cmd.expected,
                "bodies": signatures,
            }
        )
    a, b, c = results
    assert a["fingerprint"] == c["fingerprint"] != b["fingerprint"] and a["bodies"] == c["bodies"]
    assert [k for k in a["bodies"] if a["bodies"][k] == b["bodies"][k]] == ["shoe.step"]
    return {"parent": parent["sha256"], "editions": results}


if __name__ == "__main__":
    print(json.dumps(rebuild(), indent=2, sort_keys=True))
