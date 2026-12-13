"""Generate two thin outside lugs and a byte-only re-export for the change study."""

import argparse
from hashlib import sha256
from pathlib import Path

from .make_incoming import bridge, write_samples


def build(folder):
    write_samples(folder, [("outer", bridge(outer=True)), ("lower", bridge(outer=True, level=16))])
    raw = (folder / "outer.step").read_bytes()
    restamped = raw.replace(b"2026-12-13T00:00:00", b"2026-12-14T00:00:00", 1)
    if raw == restamped:
        raise ValueError("Missing sample timestamp")
    with (folder / "restamped.step").open("xb") as out:
        out.write(restamped)
    print("restamped.step", sha256(restamped).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    build(parser.parse_args().destination)
