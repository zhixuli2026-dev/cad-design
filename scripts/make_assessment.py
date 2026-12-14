"""Rebuild both fixed M12 reference cases into a new directory, preserving the published evidence."""

import argparse
import base64
import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from dev import find_cli
from server import practice
from server.engine import encoded

from .check_assessment import DATA, archive
from .check_practice import require


def model(package):
    data = json.loads(package.read("cache/model.json"))
    for feature in data["model"]["features"]:
        feature.pop("ms", None)
    return data


def compare(folder, pitch):
    name = f"M12-{pitch}.zip"
    with ZipFile(DATA / name) as prior, ZipFile(folder / name) as current:
        for key in ("base.sc", "carrier.sc"):
            with (
                ZipFile(BytesIO(prior.read(key))) as old,
                ZipFile(BytesIO(current.read(key))) as new,
            ):
                require(set(old.namelist()) == set(new.namelist()), "native members")
                diff = [f for f in old.namelist() if old.read(f) != new.read(f)]
                require(
                    set(diff) <= {"cache/model.json"} and model(old) == model(new), "native model"
                )
                yield {
                    "pitch": pitch,
                    "native": key,
                    "changed": diff,
                    "document": sha256(old.read("document.json")).hexdigest(),
                    "features": len(model(old)["model"]["features"]),
                }
        for key in ("F2.step", "base.step", "carrier.step"):
            marker = b"\nDATA;"
            left, right = prior.read(key), current.read(key)
            require(left.count(marker) == right.count(marker) == 1, "STEP section")
            data = left.split(marker, 1)[1]
            require(data == right.split(marker, 1)[1], "STEP geometry")
            yield {"pitch": pitch, "step": key, "dataSection": sha256(data).hexdigest()}


def rebuild(folder: Path):
    find_cli()
    ask = practice.Ask(source=practice.SOURCE, instruction=practice.INTENTS["light"])
    preview = practice.plan(ask)["preview"]
    folder.mkdir(parents=True, exist_ok=False)
    for pitch in (22, 21):
        req = practice.Check(
            **ask.model_dump(), preview=preview, pitch=pitch, driver=13, confirmed=True
        )
        result = practice.check(req)
        require(result["state"] == "pass", "current layout cannot be rebuilt")
        with (folder / f"M12-{pitch}.zip").open("xb") as dst:
            dst.write(base64.b64decode(result["archive"], validate=True))
        report, sha = archive(folder, pitch)
        require(report["receipt"] == result["receipt"], "runtime receipt differs from archive")
        with (folder / f"M12-{pitch}.json").open("xb") as dst:
            dst.write(encoded(report))
        print(pitch, report["receipt"], sha)
    rows = [row for pitch in (21, 22) for row in compare(folder, pitch)]
    with (folder / "rebuilt.json").open("xb") as dst:
        dst.write((json.dumps(rows, indent=2) + "\n").encode())


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", required=True, type=Path, help="New comparison directory")
    rebuild(cli.parse_args().output)


if __name__ == "__main__":
    main()
