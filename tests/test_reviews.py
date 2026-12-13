"""Archived incoming parts use the pinned source and the matching historical support."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from server.engine import digest
from server.storage import ObjectStore
from server.support import Supports

DATA = Path(__file__).resolve().parents[1] / "docs/evidence/data/v011"
ROOT = "/api/projects/support"
TRIAL = ROOT + "/incoming"
ARCHIVE = TRIAL + "/reviews"
BRIDGE = (DATA / "bridge.step").read_bytes()
SLEEVE = (DATA / "sleeve.step").read_bytes()


def pose(raw=BRIDGE, **changes):
    return {
        "base": 1,
        "sha256": digest(raw),
        "x": 25,
        "y": 0,
        "z": 60,
        "rx": 0,
        "ry": 0,
        "rz": 90,
        **changes,
    }


def post(web, placement, raw=BRIDGE, meta=None):
    headers = {"Content-Type": "application/octet-stream", "X-Cad-Placement": json.dumps(placement)}
    if meta is not None:
        headers["X-Cad-Review"] = json.dumps(meta)
    return web.post(ARCHIVE if meta is not None else TRIAL, headers=headers, content=raw)


def prepare(web, p, raw=BRIDGE, **changes):
    reply = post(web, p, raw).raise_for_status()
    return {
        "operation": str(uuid4()),
        "source": "量测组",
        "issue": "H01-A",
        "title": "检测头试放",
        "proof": reply.headers["X-Cad-Report"],
        **changes,
    }


def advance(web):
    args = {"base": 1, "epoch": 1, "client": str(uuid4())}
    trial = (
        web.post(
            ROOT + "/study",
            json={
                **args,
                "dev": 0.032,
                "locked": False,
                "action": "manual",
                "manual": {"diameter": 32, "angle": 120, "height": 41.53},
            },
        )
        .raise_for_status()
        .json()
    )
    saved = (
        web.post(
            ROOT + "/commit",
            json={**args, "operation": str(uuid4()), "candidate": trial["candidate"]},
        )
        .raise_for_status()
        .json()
    )
    assert saved["revision"] == 2


def test_saved_incoming(web, isolated_settings, monkeypatch):
    initial = web.get(ROOT).raise_for_status().json()
    tasks = web.get(ROOT + "/tasks").json()
    store = ObjectStore(isolated_settings)

    def versions():
        result = store.client.list_object_versions(
            Bucket=store.bucket, Prefix="cad-incoming/v1/support/"
        )
        return result.get("Versions", [])

    def index():
        return web.get(ARCHIVE).raise_for_status().json()["items"]

    assert initial["revision"] == 1 and not versions() and not index()
    p = pose()
    first = prepare(web, p)
    assert not versions() and not index()
    for wrong in (
        {"source": ""},
        {"issue": "  "},
        {"source": "D:/drawing"},
        {"project": "pair"},
        {"bucket": "other"},
    ):
        assert post(web, p, meta={**first, **wrong}).status_code == 422
    assert post(web, pose(x=27), meta=first).status_code == 409
    assert post(web, p, SLEEVE, first).status_code == 422
    assert not versions() and not index()
    with ThreadPoolExecutor(2) as pool:
        both = list(
            pool.map(lambda _: post(web, p, meta=first).raise_for_status().json(), range(2))
        )
    assert (
        sorted(x["replayed"] for x in both) == [False, True] and both[0]["item"] == both[1]["item"]
    )
    item = both[0]["item"]
    assert index() == [item] and len(versions()) == 1
    link = item["ref"]
    url = ARCHIVE + "/" + link["id"]
    assert post(web, p, meta={**first, "issue": "H01-B"}).status_code == 409
    assert web.get(url.replace("/support/", "/pair/")).status_code in (404, 422)
    assert web.get(ARCHIVE + "/" + str(uuid4())).status_code == 409
    assert web.get(url + "/part.step").content == BRIDGE
    # In this disposable MinIO only, replace the latest object. Reopening must pin the first.
    old = versions()[0]
    store.client.put_object(Bucket=store.bucket, Key=old["Key"], Body=SLEEVE)
    assert len(versions()) == 2 and web.get(url + "/part.step").content == BRIDGE
    moved = prepare(web, pose(x=27), parent=link)
    assert (
        post(web, pose(x=27), meta={**moved, "parent": {**link, "seal": "0" * 64}}).status_code
        == 409
    )
    second = post(web, pose(x=27), meta=moved).raise_for_status().json()["item"]
    alt = pose(SLEEVE, x=27)
    replacement = prepare(web, alt, SLEEVE, issue="H01-B", parent=second["ref"])
    third = post(web, alt, SLEEVE, replacement).raise_for_status().json()["item"]
    assert (
        third["title"] == second["title"]
        and third["placement"]["sha256"] != second["placement"]["sha256"]
    )
    assert index() == [third, second, item]
    assert web.get(ROOT).json() == initial and web.get(ROOT + "/tasks").json() == tasks
    advance(web)
    now = web.get(ROOT).json()
    assert post(web, p, meta={**first, "operation": str(uuid4())}).status_code == 409
    assert post(web, p, meta=first).json()["replayed"]
    refreshed = pose(base=2)
    related = prepare(web, refreshed, parent=link)
    fourth = post(web, refreshed, meta=related).raise_for_status().json()["item"]
    trace = []
    for saved in (item, second, third, fourth):
        reopened = web.get(ARCHIVE + "/" + saved["ref"]["id"]).raise_for_status().json()
        report = reopened["report"]
        assert reopened["head"] == 2 and reopened["item"] == saved and report.pop("mesh")["faces"]
        version = saved["placement"]["base"]
        assert report["base"] == reopened["state"]["revision"] == version
        assert (
            reopened["state"]["instances"]["32"]
            == (initial if version == 1 else now)["instances"]["32"]
        )
        if saved["parent"]:
            original = next(row for row in trace if row["item"]["ref"] == saved["parent"])
            assert reopened["comparison"] == original
        else:
            assert reopened["comparison"] is None and report["segments"][0]["volume"] == 8
        trace.append({"item": saved, "report": report})
    assert web.get(ROOT).json() == now and len(index()) == 4
    assert len(versions()) == 5
    if dest := os.getenv("CAD_SCREENSHOTS"):
        path = Path(dest) / "review-history.json"
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(
            json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
    # Inject wrong pinned metadata at the service boundary against real MinIO.
    original_read = ObjectStore.read_review
    for wrong in ({"version": str(uuid4())}, {"sha256": "f" * 64}, {"bucket": "not-this-bucket"}):
        with monkeypatch.context() as patch:

            def corrupt(self, project, identity, entry, limit, invalid=wrong):
                return original_read(self, project, identity, {**entry, **invalid}, limit)

            patch.setattr(ObjectStore, "read_review", corrupt)
            assert (
                web.get(url).status_code == 503 and web.get(url + "/part.step").status_code == 503
            )
    assert web.get(url + "/part.step").content == BRIDGE
    with Supports(isolated_settings).connect() as db:
        db.execute(
            "UPDATE cad_incoming_reviews SET seal=%s WHERE project='support' AND id=%s",
            ("f" * 64, link["id"]),
        )
    assert web.get(url).status_code == 503 and index()[-1]["broken"]
    assert web.get(ROOT).json() == now
