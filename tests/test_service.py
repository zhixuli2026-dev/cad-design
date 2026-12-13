import time
from concurrent.futures import ThreadPoolExecutor
from threading import Thread
from uuid import uuid4

import httpx
import pytest
import uvicorn

from dev import isolated, unused_port
from server.api import create_app
from server.projects import Projects, dimensions
from server.storage import ObjectStore

PATH = "/api/projects/"
HEADERS = {"X-Cad-Intent": "local-workbench"}


@pytest.fixture(scope="module")
def isolated_settings(tmp_path_factory):
    with isolated(tmp_path_factory.mktemp("database"), temporary=True) as settings:
        yield settings


@pytest.fixture(scope="module")
def web(isolated_settings):
    app = create_app(isolated_settings)
    port = unused_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started or not thread.is_alive():
                break
            time.sleep(0.25)
        assert server.started
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", headers=HEADERS, timeout=90, trust_env=False
        ) as client:
            yield client
    finally:
        server.should_exit = True
        thread.join(timeout=20)


def context(state, instance, epoch=1):
    return {
        "base": state["revision"],
        "instance": instance,
        "face": "mount",
        "definition": state["instances"][instance]["id"],
        "epoch": epoch,
        "client": str(uuid4()),
    }


def change(client, project, state, instance, *, epoch=1, **kwargs):
    req = {**context(state, instance, epoch), **kwargs}
    res = client.post(PATH + project + "/preview", json=req)
    assert res.status_code == 200, res.text[:300]
    preview = res.json()
    return preview, {
        "client": req["client"],
        "epoch": req["epoch"],
        "base": req["base"],
        "candidate": preview["candidate"],
        "operation": str(uuid4()),
    }


def test_command_accept_replay_and_restore(web, isolated_settings):
    path = PATH + "bracket"
    original = web.get(path).json()
    assert original["revision"] == 1
    origin = web.get(path + "/files/1/single/design.sc").content
    payload = context(original, "single")
    assert (
        web.post(path + "/preview", json={**payload, "instruction": "检查板厚"}).json()["action"]
        == "inspect"
    )
    assert (
        web.post(path + "/preview", json={**payload, "face": "hole", "thickness": 8}).status_code
        == 422
    )
    assert (
        web.post(
            path + "/preview", json={**payload, "definition": "1" * 32, "thickness": 8}
        ).status_code
        == 409
    )
    preview, req = change(
        web, "bracket", original, "single", instruction="加厚到 8 mm，安装面和两通孔不动"
    )
    assert dimensions(preview["instances"]) == {"single": 8}
    assert web.get(path).json()["revision"] == 1
    assert web.post(path + "/commit", json=req).json() == {"revision": 2, "replayed": False}
    assert web.post(path + "/commit", json=req).json() == {"revision": 2, "replayed": True}
    assert web.post(path + "/commit", json={**req, "epoch": 2}).status_code == 409
    reopened = Projects(isolated_settings)
    reopened.initialize()
    second = reopened.state("bracket")
    assert second["revision"] == 2 and dimensions(second["instances"]) == {"single": 8}
    for n in [7, 9]:
        proposal, info = change(web, "bracket", second, "single", thickness=n)
        assert dimensions(proposal["instances"]) == {"single": n}
        assert (
            web.post(path + "/interrupt", json={"client": info["client"], "epoch": 2}).status_code
            == 204
        )
        assert web.post(path + "/commit", json=info).status_code == 409
    reset = {
        "client": req["client"],
        "epoch": 2,
        "base": 2,
        "restore": 1,
        "operation": str(uuid4()),
    }
    assert web.post(path + "/commit", json=reset).json()["revision"] == 3
    assert web.get(path + "/files/3/single/design.sc").content == origin


def test_selected_face_matches_revision_and_scope(web):
    assert web.get("/api/health").json() == {"service": "cad-design", "version": "0.10.0"}
    path = PATH + "bracket"
    state = web.get(path).json()
    model = state["instances"]["single"]
    hole = next(f for f in model["mesh"]["faces"] if f["role"] == "hole1")
    payload = {**context(state, "single"), "face_index": hole["id"], "instruction": "加厚到 8 mm"}
    assert web.post(path + "/preview", json=payload).status_code == 409
    payload["face"] = "hole1"
    assert web.post(path + "/preview", json=payload).status_code == 422
    payload["instruction"] = "查看孔径"
    result = web.post(path + "/preview", json=payload).json()
    assert result["action"] == "inspect" and result["report"]["holes"][0]["diameter"] == 8
    assert web.get(path).json() == state


def test_one_instance_and_racing_apply(web):
    path = PATH + "pair"
    state = web.get(path).json()
    left, right = [state["instances"][s] for s in ("left", "right")]
    assert left["id"] == right["id"]
    assert left["translation"] == [0, 37, 0] and right["translation"] == [0, -37, 0]
    trials = [change(web, "pair", state, "right", thickness=n) for n in (7, 8)]
    for preview, _ in trials:
        assert preview["instances"]["left"] == left
        assert preview["instances"]["right"]["id"] != left["id"]
    with ThreadPoolExecutor(2) as pool:
        statuses = list(
            pool.map(lambda r: web.post(path + "/commit", json=r[1]).status_code, trials)
        )
    assert sorted(statuses) == [200, 409]
    result = web.get(path).json()
    assert result["revision"] == 2
    assert result["instances"] == trials[statuses.index(200)][0]["instances"]


def test_middle_collision_when_both_ends_clear(web):
    path = PATH + "pair"
    state = web.get(path).json()
    assert web.get(path + "/withdrawal/" + str(state["revision"] + 1)).status_code == 409
    data = web.get(path + "/withdrawal/" + str(state["revision"])).json()
    assert data["revision"] == state["revision"]
    assert data["definitions"] == {slot: part["id"] for slot, part in state["instances"].items()}
    samples = data["samples"]
    assert [p["travel"] for p in samples] == [0, 12, 30, 48, 64]
    assert all(p["left"]["status"] == "separate" for p in samples)
    assert [p["obstacle"]["status"] for p in samples] == [
        "separate",
        "contact",
        "interference",
        "contact",
        "separate",
    ]
    assert [p["obstacle"]["gap"] for p in samples] == [12, 0, 0, 0, 16]
    # The block cuts a 15 mm wide band of the 6 mm upright for 6 mm in Z.
    assert samples[2]["obstacle"]["volume"] == 6 * 15 * 6
    assert [p["pin"]["boxOverlap"] for p in samples] == [True, True, False, False, False]
    assert all(p["pin"]["status"] == "separate" and p["pin"]["volume"] == 0 for p in samples)
    assert samples[0]["pin"]["gap"] == samples[1]["pin"]["gap"] == 1
    assert web.get(path).json() == state


def test_offline_handoff_and_inconsistent_bytes(web):
    from io import BytesIO
    from zipfile import ZipFile

    from scripts.verify_handoff import verify

    state = web.get(PATH + "pair").json()
    expected = dimensions(state["instances"])
    data = web.get(PATH + "pair/handoff/" + str(state["revision"]))
    assert data.status_code == 200
    payload = BytesIO(data.content)
    checked = verify(payload, [expected["left"], expected["right"]])
    assert checked["thickness_mm"]["baseline"] == [6, 6]
    with pytest.raises(ValueError, match="目标不符"):
        verify(payload, [8, 8])
    damaged = BytesIO()
    with ZipFile(payload) as source, ZipFile(damaged, "w") as output:
        assert b'"bucket"' not in source.read("manifest.json")
        for name in source.namelist():
            content = source.read(name)
            output.writestr(
                name, content + b"bad" if name == "current/right/design.step" else content
            )
    with pytest.raises(ValueError, match="摘要"):
        verify(damaged)


def test_interrupt_while_building(web, isolated_settings, monkeypatch):
    import server.projects as service

    original = service.rebuild
    path = PATH + "pair"
    state = web.get(path).json()
    proposal = {**context(state, "right"), "thickness": 9}

    def interrupt(*args, **kwargs):
        Projects(isolated_settings).interrupt("pair", proposal["client"], 2)
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "rebuild", interrupt)
    assert web.post(path + "/preview", json=proposal).status_code == 409
    assert web.get(path).json() == state


def test_pinned_objects_and_missing_versions(isolated_settings):
    # Only the temporary fixture bucket is touched. No user bucket is ever used.
    from server.engine import rebuild
    from server.storage import ObjectUnavailable

    store = ObjectStore(isolated_settings)
    part = rebuild()
    m = store.save("case", part)
    name = "design.sc"
    key = f"cad-v01/case/{m['id']}/{name}"
    store.client.put_object(Bucket=store.bucket, Key=key, Body=b"different")
    assert store.get("case", m, name) == part.native
    store.client.delete_object(Bucket=store.bucket, Key=key, VersionId=m["files"][name]["version"])
    with pytest.raises(ObjectUnavailable):
        store.load("case", m)


def test_support_readonly_lock_takeover_restore(web, isolated_settings, tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    from scripts.verify_support import verify
    from server.support import Supports

    path = PATH + "support"
    current = web.get(path).json()
    assert current["revision"] == 1
    client = str(uuid4())
    base = {"base": 1, "client": client, "dev": 0.03, "locked": False}

    def study(epoch, **kw):
        return web.post(path + "/study", json={**base, "epoch": epoch, **kw})

    checked = study(1, instruction="偏差改为 ±0.032 mm，先查影响").json()
    assert checked["analysis"]["affected"] == ["32"] and "candidate" not in checked
    project = Supports(isolated_settings)
    with project.connect() as db:
        for table in ("cad_previews", "cad_editors", "cad_operations"):
            assert not db.execute(f"SELECT 1 FROM {table} WHERE project='support'").fetchall()
    assert study(2, action="preview", dev=0.032, locked=True).status_code == 422
    assert (
        study(
            3,
            action="manual",
            dev=0.032,
            locked=True,
            manual={"diameter": 32, "angle": 120, "height": 41.52},
        ).status_code
        == 422
    )
    assert (
        study(
            4, action="manual", dev=0.032, manual={"diameter": 32, "angle": 120, "height": 41.54}
        ).status_code
        == 422
    )
    a = study(5, instruction="只改大件到120°", dev=0.032).json()
    assert a["changed"] == ["32"]
    assert a["instances"]["20"]["id"] == current["instances"]["20"]["id"]
    assert a["instances"]["32"]["id"] != current["instances"]["32"]["id"]
    assert web.get(path).json() == current

    def commit(epoch, **kw):
        return web.post(
            path + "/commit",
            json={"client": client, "base": 1, "operation": str(uuid4()), "epoch": epoch, **kw},
        )

    assert web.post(path + "/interrupt", json={"client": client, "epoch": 6}).status_code == 204
    assert commit(5, candidate=a["candidate"]).status_code == 409
    b = study(
        7, action="manual", manual={"diameter": 32, "angle": 120, "height": 41.53}, dev=0.032
    ).json()
    op = str(uuid4())
    assert commit(7, operation=op, candidate=b["candidate"]).json()["revision"] == 2
    assert commit(7, operation=op, candidate=b["candidate"]).json()["replayed"]
    assert study(8, action="check").status_code == 409
    accepted = web.get(path).json()
    assert accepted["instances"]["32"]["report"]["angle"] == 120
    data = web.get(path + "/handoff/2").content
    assert len(verify(BytesIO(data), rebuild=True)) == 4
    missing = tmp_path / "missing.zip"
    with ZipFile(BytesIO(data)) as source, ZipFile(missing, "w") as dest:
        for name in source.namelist():
            if name != "current/20/report.json":
                dest.writestr(name, source.read(name))
    with pytest.raises(ValueError):
        verify(missing)
    assert commit(9, base=2, restore=1).json()["revision"] == 3
    assert web.get(path).json()["instances"] == current["instances"]
