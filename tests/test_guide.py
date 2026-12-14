"""Product trials with synthetic pin inputs. Geometry always comes from the selected STEP."""

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from time import perf_counter
from zipfile import ZipFile

from test_passage import URL, ok, revised, start, survey

from server.engine import digest, encoded

ROOT = Path(__file__).resolve().parents[1] / "docs/evidence/data/v031"
PIN = (ROOT / "tab.step").read_bytes()
SHIFTED = (ROOT / "rotated.step").read_bytes()
SQUARE = (ROOT / "square.step").read_bytes()
SHORT = (ROOT / "short.step").read_bytes()
FAT = (ROOT / "oversize.step").read_bytes()
BASE = "/api/practice/guide"
PAIRS = {"pin": 7, "bore": 7, "side": 6, "clock": 5, "shoulder": 3, "seat": 6}


def args(source, raw=PIN, edition="T01"):
    return {
        "source": source,
        "sha256": digest(raw),
        "links": PAIRS,
        "edition": edition,
        "authority": "工装 T21",
        "phase": "temporary",
        "instruction": "沿原孔导向，能抽出，只许缩短手柄",
        "limits": {
            "drawing": "孔销 T1",
            "boreMin": 2.78,
            "boreMax": 2.82,
            "pinMin": 2.58,
            "pinMax": 2.62,
        },
        "beam": {"owner": "现场 R1", "lo": [39, -20, 14], "hi": [43, 20, 15]},
        "length": 7.5,
        "area": 24,
        "travel": 12,
        "clearance": 0.2,
        "radial": 0.05,
        "play": 0.25,
        "retain": 4,
    }


def read(web, q, raw=PIN, reference=None, path=BASE):
    return survey(
        web,
        {"sha256": q["sha256"], "source": q["source"], "reference": reference},
        raw,
        path + "/read",
    )


def solve(web, q, links, path=BASE):
    return web.post(
        path + "/solve", json={"source": q["source"], "sha256": q["sha256"], "links": links}
    )


def approve(preview):
    return {
        "preview": preview["review"]["preview"],
        "confirmed": True,
        "trial": True,
        "remove": True,
    }


def test_guide(web, tmp_path):
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    times = {}
    cases = {}

    def check(name, fn):
        t = perf_counter()
        body = ok(fn())
        times[name] = round(perf_counter() - t, 5)
        return body

    seed = start(revised())
    session = check("initial", lambda: web.post(URL + "/open", json=seed))
    q = args(session["source"])
    scan = check("read", lambda: read(web, q))
    assert scan["tool"]["diameter"] == 2.6 and scan["fixed"]["bores"][0]["diameter"] == 2.8
    for name, links, free in [
        ("loose", {}, 6),
        ("axis", {"pin": 7, "bore": 7}, 2),
        ("axial", dict(PAIRS, side=None), 1),
        ("clock", dict(PAIRS, seat=None), 1),
        ("full", PAIRS, 0),
    ]:
        row = check(name, lambda links=links: solve(web, q, links))
        assert row["free"] == free
        cases[name] = row
    assert cases["full"]["matrix"] == [1, 0, 0, 34, 0, 1, 0, -11, 0, 0, 1, 20]

    def preview(name, task, raw=PIN):
        data = check(name, lambda: survey(web, task, raw, BASE))
        cases[name] = data["review"]
        return data

    def formal(key, task, raw, prior):
        data = check(key, lambda: survey(web, dict(task, run=approve(prior)), raw, BASE))
        payload = base64.b64decode(data["archive"])
        assert digest(payload) == data["sha256"]
        with ZipFile(BytesIO(payload)) as archive:
            assert archive.read("reopen.json") == data["ticket"].encode()
            assert json.loads(archive.read("guide.json")) == data["report"]
            assert digest(archive.read("guide.step")) == data["report"]["proof"]["step"]
        (out / (key + ".zip")).write_bytes(payload)
        return data

    first = preview("trim", q)
    p = first["review"]
    assert p["state"] == "trim" and p["after"]["reach"] == 4.8 and p["after"]["pad"] == 27.7424784
    assert p["before"]["rail"]["intervals"] == [
        {"feature": "handle", "exit": [3, 6], "entry": [6, 9]}
    ]
    assert p["before"]["rail"]["start"]["safe"] and p["before"]["rail"]["end"]["safe"]
    assert p["after"]["rail"]["path"]["lower"] == 0.2
    report = formal("tab", q, PIN, first)
    opened = check(
        "resume",
        lambda: web.post(
            BASE + "/open",
            json={"ticket": report["ticket"], "parent": seed["parent"], "confirmed": True},
        ),
    )
    assert "report" not in opened
    next_q = args(session["source"], SHIFTED, "T02")
    current = check("shifted", lambda: read(web, next_q, SHIFTED, opened["reference"]))
    assert current["history"]["state"] == "matched"
    next_q["links"] = current["history"]["links"]
    second = preview("remap", next_q, SHIFTED)
    assert second["review"]["after"] == p["after"]
    formal("rotated", next_q, SHIFTED, second)
    square = dict(args(session["source"], SQUARE, "T03"), retain=2.5)
    other = check("squareRead", lambda: read(web, square, SQUARE, opened["reference"]))
    assert other["history"]["state"] == "changed"
    keep = preview("keep", square, SQUARE)
    assert keep["review"]["state"] == "keep"
    formal("square", square, SQUARE, keep)
    (out / "times.json").write_bytes(encoded(times))
    (out / "cases.json").write_bytes(encoded(cases))


def test_reorient_and_protect_drivers(web, tmp_path):
    """A new clocking can avoid cutting, yet the beam must still clear BOTH final driver paths."""
    out = Path(os.getenv("CAD_SCREENSHOTS", tmp_path))
    session = ok(web.post(URL + "/open", json=start(revised())))
    q = dict(args(session["source"]), links=dict(PAIRS, clock=3))
    preview = ok(survey(web, q, PIN, BASE))
    v = preview["review"]
    assert v["state"] == "keep" and v["before"] == v["after"]
    assert v["after"]["pad"] == 57.7424784 and v["after"]["rail"]["path"]["lower"] == 2
    response = ok(survey(web, dict(q, run=approve(preview)), PIN, BASE))
    raw = base64.b64decode(response["archive"])
    assert digest(raw) == response["sha256"]
    assert response["report"]["proof"]["omittedDuringSetup"] == ["shank0", "driver0"]
    (out / "reverse.zip").write_bytes(raw)
    failures = {}
    # Below the pin at full travel, then across the untouched neighboring fastener.
    for name, y, z in [("driver0", -11, -6), ("driver1", 11, 14)]:
        beam = {"lo": [33, y - 1, z], "hi": [35, y + 1, z + 1], "owner": "现场 R2"}
        item = dict(q, beam=beam)
        local = ok(survey(web, item, PIN, BASE))
        assert local["review"]["state"] == "keep"
        blocked = survey(web, dict(item, run=approve(local)), PIN, BASE)
        failures[name] = {
            "beam": beam,
            "preview": local["review"]["preview"],
            "status": blocked.status_code,
            "detail": blocked.json().get("detail"),
        }
    (out / "drivers.json").write_bytes(encoded(failures))
    for name, f in failures.items():
        assert f["status"] == 422 and name in str(f["detail"]), f
