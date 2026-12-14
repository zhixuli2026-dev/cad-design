"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest, invoke

from .check_local_shaft import ROOT, handover, load, stock
from .check_retainer import native

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "A": "e7419318f5675b393d5514c4fd52681ad10e65354d232eff9a654e49db022235",
    "B": "582b0af9e17e0a839bf1f1956931df5e84bd4a6993a35ad362e210c0f69afef8",
}


def files(archive):
    with ZipFile(BytesIO(archive)) as z, ZipFile(BytesIO(z.read("original.zip"))) as base:
        return {
            **{
                k: z.read(k)
                for k in (
                    "jaw.sc",
                    "screw.sc",
                    "jaw.step",
                    "screw.step",
                    "study.json",
                    "checks.json",
                )
            },
            **{k: base.read(k) for k in ("fence.sc", "fence.step")},
        }


def rebuild(source, expected, param, amount):
    with TemporaryDirectory(prefix="cad-host-restore-") as temp:
        folder = Path(temp)
        # The output basename is encoded in the STEP header and product entities.
        stem = "screw" if param == "stem" else "fence"
        name = stem + ".sc"
        step = stem + ".step"
        (folder / name).write_bytes(source)
        invoke(folder, "run", name, "--quiet", "--out", step)
        assert (folder / step).read_bytes() == expected
        hashes = []
        previous = folder / name
        for i, value in enumerate((amount - 0.5, amount)):
            folder = Path(temp) / str(i)
            folder.mkdir()
            (folder / name).write_bytes(previous.read_bytes())
            invoke(
                folder,
                "run",
                name,
                "--param",
                f"{param}={value:.6f} mm",
                "--quiet",
                "--save",
                "saved.sc",
            )
            previous = folder / "saved.sc"
            native(previous.read_bytes(), param, value)
            (folder / name).write_bytes(previous.read_bytes())
            invoke(folder, "run", name, "--quiet", "--out", step)
            hashes.append(digest((folder / step).read_bytes()))
        assert hashes[0] != hashes[1] == digest(expected)
        return {
            "parameter": param,
            "amount": [amount, amount - 0.5, amount],
            "step": [digest(expected), *hashes],
        }


def inspect():
    find_cli()
    evidence = ROOT / "transfer"
    report = load(evidence / "round-trip.json")
    parts = stock(ROOT)
    summary = {}
    for index, (key, sha) in enumerate(FIXTURES.items()):
        path = evidence / (key + ".zip")
        blob = path.read_bytes()
        assert digest(blob) == sha
        old, new = report["versions"][index : index + 2]
        label = "A-L4" if index == 0 else "B-L2"
        actual = handover(parts, old, new, new["change"], label, path)
        assert actual == report["artifacts"][key]
        reference = files((ROOT / path.name).read_bytes())
        incoming = files(blob)
        for item in ("jaw.step", "screw.step", "fence.step", "study.json", "checks.json"):
            assert incoming[item] == reference[item]
        results = {}
        for item in ("jaw", "screw", "fence"):
            data = incoming[item + ".sc"]
            with ZipFile(BytesIO(data)) as a, ZipFile(BytesIO(reference[item + ".sc"])) as b:
                assert set(a.namelist()) == set(b.namelist())
                differences = sorted(s for s in a.namelist() if a.read(s) != b.read(s))
                assert all(n.startswith("cache/") for n in differences)
                document = digest(a.read("document.json"))
            parameter, amount = (
                ("stem", 11) if item == "screw" else ("reach", new["report"]["reach"])
            )
            results[item] = {
                "document": document,
                "cacheDifferences": differences,
                **rebuild(data, incoming[item + ".step"], parameter, amount),
            }
        summary[key] = results
    return {"cli": VERSION, "results": summary}


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2, sort_keys=True))
