"""Install the pinned CLI in a private directory. Never modifies system PATH."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import shutil
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from zipfile import ZipFile

ASSETS = {
    "windows-x64": ("zip", "c4447929eb7e680148969f44b36f92b8e975d8e7f6a31ca500cfa592ea7ccb37"),
    "linux-x86_64": ("tar.gz", "95b8edbcf85d2e3674d302a0110df48987f32159c89395dffd6dd4b6f1bdb464"),
}
RELEASE = "https://github.com/tangency-labs/solidcraft/releases/download/v0.62.0/"


def fetch(file: Path, name: str):
    url = RELEASE + name
    try:
        response = urllib.request.urlopen(url, timeout=60)
    except urllib.error.HTTPError:
        api = "https://api.github.com/repos/tangency-labs/solidcraft/releases/tags/v0.62.0"
        with urllib.request.urlopen(api, timeout=30) as data:
            address = next(
                asset["url"] for asset in json.load(data)["assets"] if asset["name"] == name
            )
        response = urllib.request.urlopen(
            urllib.request.Request(address, headers={"Accept": "application/octet-stream"}),
            timeout=60,
        )
    with response, file.open("wb") as dest:
        shutil.copyfileobj(response, dest)
    print(f"Received {file.stat().st_size} bytes")


def install(target, dest: Path, downloaded: Path | None = None):
    extension, expected = ASSETS[target]
    name = f"solidcraft-cli-0.62.0-{target}.{extension}"
    binary = "solidcraft-cli.exe" if target == "windows-x64" else "solidcraft-cli"
    dest.mkdir(parents=True, exist_ok=True)
    output = dest / binary
    if output.exists():
        raise FileExistsError(f"{output} already exists. Choose an empty destination.")
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        package = downloaded or Path(tmp) / name
        if not downloaded:
            fetch(package, name)
        with package.open("rb") as fp:
            if hashlib.file_digest(fp, "sha256").hexdigest() != expected:
                raise ValueError("Package SHA-256 mismatch")
        staging = Path(tmp) / binary
        with staging.open("xb") as fp:
            if extension == "zip":
                with ZipFile(package) as archive:
                    (member,) = [m for m in archive.infolist() if Path(m.filename).name == binary]
                    with archive.open(member) as src:
                        shutil.copyfileobj(src, fp)
            else:
                with tarfile.open(package, mode="r:gz") as archive:
                    (member,) = [m for m in archive if m.isfile() and Path(m.name).name == binary]
                    with archive.extractfile(member) as src:
                        shutil.copyfileobj(src, fp)
        staging.chmod(0o755)
        staging.rename(output)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--platform", choices=list(ASSETS))
    parser.add_argument("--dest", type=Path, default=Path(".runtime/bin"))
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    host = {"Windows": "windows-x64", "Linux": "linux-x86_64"}.get(platform.system())
    if not args.platform and (not host or platform.machine().lower() not in {"amd64", "x86_64"}):
        parser.error("Use a supported 64-bit environment.")
    install(args.platform or host, args.dest, args.archive)
