"""Generate the two registered local-origin controls without changing the historical STEP set."""

from server.engine import digest

from .make_shaft import PROFILES, ROOT, generate


def control(d):
    return generate(d, PROFILES["groove"], offset=(-71, 52, 113))


if __name__ == "__main__":
    for d in (20, 32):
        path = ROOT / f"shaft-{d}-translated.step"
        data = control(d)
        if path.exists():
            assert path.read_bytes() == data
        else:
            with path.open("xb") as stream:
                stream.write(data)
        print(path.name, digest(data))
