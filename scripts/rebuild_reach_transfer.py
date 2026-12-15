"""Re-edit only the two sealed, synthetic cross-platform test archives with the Windows CLI."""

import json
from io import BytesIO
from zipfile import ZipFile

from dev import find_cli
from server.engine import VERSION, digest

from .check_reach import PARTS, ROOT
from .check_retainer import check_archive
from .check_workpiece import load
from .rebuild_local_transfer import files, rebuild

# Pins for trusted output archives only, never an allow-list for incoming user parts.
FIXTURES = {
    "shifted": "fd7c39a9b248ba0935fc26298192e21cd02b48cf0791ffa6beb942415766a877",
    "D": "c4330f07c3683703a615d197f4c50ebdaeea3fe15c580ca844d2979143a953dd",
}


def inspect():
    find_cli()
    evidence = ROOT / "transfer"
    report = load(evidence / "handover.json")
    summary = {}
    for index, (key, sha) in enumerate(FIXTURES.items(), 3):
        path = evidence / (key + ".zip")
        blob = path.read_bytes()
        assert digest(blob) == sha
        new = report["versions"][index]
        raw = (PARTS / (key + ".step")).read_bytes()
        label, reach = ("L4", 17.2) if key == "shifted" else ("L2", 6.3)
        actual = check_archive(path, local=(raw, label, reach))
        assert actual == load(ROOT / "independent.json")["archives"]["transfer/" + key]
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
                ("stem", 10.5) if item == "screw" else ("reach", new["report"]["reach"])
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
