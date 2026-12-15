"""Measure one local engineer's sequential requests and where the server spends the time."""

import argparse
from contextlib import ExitStack
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from dev import find_cli, isolated
from server import (
    batch_plan,
    batch_records,
    mechanism,
    mechanism_geometry,
    mechanism_records,
    retainer_model,
)
from server.api import create_app
from server.engine import VERSION

from . import mechanism_cases as c


def sample(web, review, split):
    ticks = []
    rows = {}

    def measure(fn, label):
        @wraps(fn)
        def watch(*args, **kwargs):
            t = perf_counter()
            x = fn(*args, **kwargs)
            ticks.append((label, perf_counter() - t))
            return x

        return watch

    def call(name, fn, *args):
        ticks.clear()
        t = perf_counter()
        result = fn(*args)
        elapsed = perf_counter() - t
        rows[name] = {
            "seconds": round(elapsed, 5),
            "inside": {
                k: {
                    "calls": sum(1 for key, _ in ticks if key == k),
                    "seconds": round(sum(dt for key, dt in ticks if key == k), 5),
                }
                for k in sorted({key for key, _ in ticks})
            },
        }
        return result

    with ExitStack() as ctx:
        for mod, key, label in (
            (batch_records, "source", "readSource"),
            (batch_plan, "plan", "upstreamPlan"),
            (mechanism, "install", "position"),
            (mechanism_geometry, "build", "geometry"),
            (mechanism_geometry, "assembly", "withinGeometryAssemble"),
            (retainer_model, "jaw", "withinGeometryJaw"),
            (mechanism_records, "material", "readArchive"),
        ):
            ctx.enter_context(patch.object(mod, key, measure(getattr(mod, key), label)))
        initial = call("open", c.opening, web, review)
        assert initial["record"] is None
        p = c.compact(initial["preview"])
        spec = c.spec(review, {"20": 16.75, "32": 6.675} if split else {"common": 7})
        changed = call("change", c.preview, web, spec)
        assert changed["fingerprint"] != p["fingerprint"]
        assert call("repeat", c.preview, web, spec) == changed
        assert call("restore", c.preview, web, c.spec(review)) == p
        saved = call("save", c.save, web, c.command(changed))
        assert c.compact(call("reopen", c.opening, web, review)["preview"]) == changed
        buf = call("download", c.get, web, saved)
        assert c.pair.digest(buf) == saved["sha256"]
        if split:
            assert p["report"]["states"][0] == changed["report"]["states"][0]
    return rows


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("out", type=Path)
    path = arg.parse_args().out
    path.mkdir(parents=True, exist_ok=False)
    find_cli()
    with (
        TemporaryDirectory(prefix="cad-measure-") as tmp,
        isolated(Path(tmp), temporary=True) as settings,
        TestClient(create_app(settings), headers=c.pair.HEADERS) as web,
    ):
        first = c.parent(web, declined=True)
        data = {"kernel": VERSION, "common": sample(web, first, False)}
        second = c.parent(web, first["ref"], split=True, reverse=True, extension=5.645)
        data["split"] = sample(web, second, True)
        c.emit(path, "latency.json", data)


if __name__ == "__main__":
    main()
