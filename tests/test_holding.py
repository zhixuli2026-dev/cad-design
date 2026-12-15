"""Nominal constraints, two path segments, interface provenance and lost updates."""

import json
from io import BytesIO
from math import pi
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from dev import find_cli
from scripts import holding_cases as h
from scripts.check_mounting import ROOT
from server import holding as model
from server import holding_checks as checks
from server import holding_records as records
from server import holding_shape as shapes
from server import mounting
from server import mounting_records as mounts
from server.api import create_app
from server.engine import digest
from server.mechanism_memo import Memo
from server.projects import Conflict
from server.storage import ObjectUnavailable


def pinned(name="service", edition="first"):
    folder = ROOT / name
    j = json.loads((folder / "journal.json").read_bytes())
    return (folder / (edition + ".zip")).read_bytes(), j[edition], j["parent"]


RAW, SOURCE, MECH = pinned()
Q = model.initial(model.Ref.model_validate(SOURCE["ref"]))


@pytest.fixture(scope="module")
def web(isolated_settings):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=h.HEADERS) as client:
        yield client


@pytest.mark.parametrize(
    "change",
    [
        {"draw": True},
        {"draw": 6.5},
        {"draw": 2},
        {"draw": 9},
        {"draw": "6"},
        {"release20": 1.9},
        {"release32": 10.1},
        {"release20": "3"},
        {"release20": 2.51},
        {"release32": float("nan")},
        {"driver": 12},
        {"driver": "10"},
        {"size": 7},
        {"bar": "on"},
        {"style": "unsafe"},
        {"production": True},
        {"force": 60},
        {"size": False},
    ],
)
def test_strict_drives(change):
    with pytest.raises(ValidationError):
        model.Spec.model_validate(Q.model_dump() | change)


@pytest.mark.parametrize("note", ["", "  ", "两\n行", "轴" * 161])
def test_note_is_one_line(note):
    with pytest.raises(ValidationError):
        model.Save.model_validate(
            {"spec": Q, "base": None, "operation": uuid4(), "expected": "b" * 64, "note": note}
        )


@pytest.fixture(scope="module")
def paired():
    _, world = shapes.recover(RAW, SOURCE, MECH)
    return {d: (nodes, s, *shapes.hardware(Q, s)) for d, (nodes, s) in world.items()}


@pytest.mark.parametrize("d", [20, 32])
def test_existing_steel_and_measuring_segments(paired, d):
    nodes, s, added, tools = paired[d]
    assert len(nodes) == 16 and len(added) == 8
    assert s["removed"] == ["bolt0", "bolt1"] and s["free"] == 41.325
    assert abs(s["z"] - 60) > 0.002 and s["pad"][0] < 10 and s["pad"][1] > 14
    p = checks.work(nodes, added, tools, s)
    assert p["tool"] == {"volume": 0, "gap": 1}
    assert not p["issues"] and len(p["contacts"]) == 14
    assert [b["gap"] for b in p["beams"]] == [6.75, 4.75]
    assert p["frameGap"] == 18 - d / 2 and p["topGap"] == pytest.approx(78 - s["top"], abs=1e-6)
    e = checks.sequence(Q, nodes, added, s)
    assert e["sweep"] == [{"part": "jaw", "gap": 1}, {"part": "seat", "gap": 1.638304}]
    assert e["gap"] == 2 and e["freeEnds"] and e["first"] is None


@pytest.mark.parametrize(
    ("slip", "onset", "volume", "issue"),
    [
        (2, 2, 16 * pi, "end"),
        (3, 3, 16 * pi, "end"),
        (5.9, 5.9, 1.6 * pi, "end"),
        (6, 6, 0, "margin"),
        (6.4, None, 0, "margin"),
        (6.5, None, 0, None),
        (10, None, 0, None),
    ],
)
def test_clear_endpoints_do_not_imply_clear_motion(paired, slip, onset, volume, issue):
    n, s, a, _ = paired[20]
    q = Q.model_copy(update={"release20": slip})
    r = checks.sequence(q, n, a, s)
    assert r["first"] == onset and r["freeEnds"]
    assert r["witness"]["volume"] == pytest.approx(volume, abs=1e-6)
    if onset is not None:
        assert r["entry"] == {"gap": 0, "volume": 0}
    assert r["start"]["gap"] == pytest.approx(slip - 1)
    assert r["gap"] == pytest.approx(slip - q.draw)
    mock = {"tool": None, "issues": [], "beams": [], "frameGap": 1}
    assert checks.verdict(q, s, mock, r) == ([issue] if issue else [])


@pytest.mark.parametrize("d", [20, 32])
def test_first_lift_hits_retained_pad(paired, d):
    n, s, a, _ = paired[d]
    q = Q.model_copy(update={"bar": "loosen"})
    t = checks.sequence(q, n, a, s)
    assert t["part"] == "pad" and t["first"] == 1 and t["entry"]["volume"] == 0
    assert t["witness"]["volume"] > 11 and not t["freeEnds"]
    _, tools = shapes.hardware(Q.model_copy(update={"driver": 14}), s)
    p = checks.work(n, a, tools, s)
    assert p["tool"]["volume"] == pytest.approx(8.541004)


@pytest.mark.parametrize(
    ("name", "ends"), [("gl", {20: -31.075, 32: 41.325}), ("transfer", {20: 31.075, 32: 41.325})]
)
def test_reverse_order_and_handed_clamps(name, ends):
    data = pinned(name, "second")
    q = model.initial(model.Ref.model_validate(data[1]["ref"]))
    p, _ = model.geometry(q.model_copy(update={"release20": 3}), *data)
    for s in p["report"]["states"]:
        d = s["diameter"]
        v = s["interface"]
        assert v["free"] == ends[d]
        assert v["removed"] == (["bolt2", "bolt3"] if ends[d] < 0 else ["bolt0", "bolt1"])
        assert v["seatTop"] == 42
        assert s["issues"] == (["end"] if d == 20 else [])
        assert s["path"]["first"] == (3 if d == 20 else None)


@pytest.mark.parametrize(
    "change",
    [
        "ref",
        "mechanical",
        "truncated",
        "bad-manifest",
        "moved",
        "swapped",
        "wrong-hand",
        "fingerprint",
        "operation",
    ],
)
def test_no_replacement_by_filename(change):
    raw = RAW
    source = SOURCE.copy()
    mech = MECH.copy()
    if change == "ref":
        source["ref"] = source["ref"] | {"id": str(uuid4())}
    elif change == "mechanical":
        mech["ref"] = mech["ref"] | {"seal": "1" * 64}
    elif change == "truncated":
        raw = raw[:122]
    else:
        with ZipFile(BytesIO(raw)) as z:
            f = {k: z.read(k) for k in z.namelist() if k != "sha256.txt"}
        meta = json.loads(f["mounting.json"])
        r = meta["proof"]["report"]
        if change == "swapped":
            f["installed-20.step"] = f["installed-32.step"]
        if change == "moved":
            r["poses"]["bolt0"][0] += 1
        if change == "wrong-hand":
            r["states"][0]["path"]["sign"] *= -1
        if change == "fingerprint":
            meta["proof"]["fingerprint"] = "0" * 64
        if change == "operation":
            meta["save"]["operation"] = str(uuid4())
        if change in {"moved", "wrong-hand"}:
            revised = digest(model.encoded(r))
            meta["proof"]["fingerprint"] = meta["save"]["expected"] = revised
            source["form"] = meta["save"]
        f["mounting.json"] = json.dumps(meta).encode()
        f["sha256.txt"] = "".join(f"{digest(f[k])}  {k}\n" for k in sorted(f)).encode()
        if change == "bad-manifest":
            f["readme.txt"] += b"more"
        out = BytesIO()
        with ZipFile(out, "w") as z:
            for k, v in f.items():
                z.writestr(k, v)
        raw = out.getvalue()
    source["sha256"] = digest(raw)
    with pytest.raises(Conflict):
        model.geometry(Q, raw, source, mech)


def test_pressure_land_never_authorizes_reduced_contact_implicitly(paired):
    _, spot, _, _ = paired[32]
    assert shapes.select_pad(Q, spot) is spot
    assert "step32" not in Q.model_dump()
    q = Q.model_copy(update={"step32": True})
    with pytest.raises(Conflict):
        shapes.select_pad(q, spot)
    with pytest.raises(ValidationError):
        model.Spec.model_validate(Q.model_dump() | {"step32": 1})


@pytest.mark.parametrize(("edge", "allowed"), [(0.499, False), (0.5, True), (0.675, True)])
def test_reduced_land_must_cover_the_tip_and_edge_clearance(paired, edge, allowed):
    _, spot, _, _ = paired[32]
    end = -10 + edge
    local = spot | {"side": -1, "pad": None, "rings": [[-30.325, end, 15], [end, 41.675, 16]]}
    q = Q.model_copy(update={"step32": True})
    if not allowed:
        with pytest.raises(Conflict):
            shapes.select_pad(q, local)
        assert "step" not in shapes.select_pad(Q, local)
        return
    picked = shapes.select_pad(q, local)
    assert picked["step"]["edge"] == edge
    pad = shapes.hardware(q, picked)[0]["pad"]
    assert shapes.check_shoulder(picked, pad) == pytest.approx(edge)
    assert shapes.select_pad(Q, local)["pad"] is None


def test_preview_can_only_reuse_unmodified_batch(monkeypatch):
    memo = Memo("test")

    def preview(q):
        return model.geometry(q, RAW, SOURCE, MECH, display=True, memo=memo)[0]

    first = preview(Q)
    assert first["reused"] == []
    assert preview(Q)["reused"] == [20, 32]
    changed = preview(Q.model_copy(update={"release20": 3}))
    assert changed["reused"] == [32] and changed["report"]["issues"] == ["end"]
    assert changed["report"]["states"][1] == first["report"]["states"][1]
    assert preview(Q.model_copy(update={"draw": 7}))["reused"] == []

    def fail(*args, **kwargs):
        raise Conflict("模拟重算失败")

    with monkeypatch.context() as ctx:
        ctx.setattr(shapes, "recover", fail)
        assert preview(Q)["fingerprint"] == first["fingerprint"]
        with pytest.raises(Conflict):
            model.geometry(Q, RAW, SOURCE, MECH, export=True, memo=memo)
        with pytest.raises(Conflict):
            model.geometry(Q, RAW + b".", SOURCE, MECH, display=True, memo=memo)


def test_service_history_and_unavailable_objects(web, monkeypatch):
    parent, _, _ = h.upstream(web, "right")
    original, none = h.opening(web, parent)
    assert none is None
    small, large = original["report"]["states"]
    assert not small["issues"] and large["issues"] == ["land", "fit"]
    assert large["interface"]["pad"] is None
    option = large["interface"]["step"]
    assert option["ring"] == [-30.325, -9.325, 15]
    assert option["height"] == pytest.approx(large["interface"]["top"] - 1)
    assert h.post(web, "save", h.command(original)).status_code == 409
    p, keep = h.trial(web, original, step32=True)
    assert keep == [20] and p["report"]["states"][0] == small
    current = p["report"]["states"][1]
    assert current["work"]["shoulderGap"] == 0.675 and current["interface"]["pad"] == option["ring"]
    assert ["pad", "shaft"] in current["work"]["contacts"]
    assert not p["report"]["issues"]
    assert (
        h.post(
            web, "preview", {"base": None, "spec": p["report"]["spec"] | {"style": "end"}}
        ).status_code
        == 409
    )
    cmd = h.command(p)
    assert h.post(web, "save", cmd | {"note": " "}).status_code == 422
    assert h.post(web, "save", cmd | {"expected": "f" * 64}).status_code == 409

    def fail(*args):
        raise ObjectUnavailable("试验中断")

    projects = web.app.state.projects
    with monkeypatch.context() as ctx:
        ctx.setattr(projects.store, "save_export", fail)
        assert h.post(web, "save", cmd).status_code == 503
    with projects.connect() as db:
        assert records.last(db, parent["ref"]["id"]) is None
    item = h.save(web, cmd)
    assert h.post(web, "save", cmd).json() == {"record": item, "replayed": True}
    assert h.post(web, "save", cmd | {"note": "不同意见"}).status_code == 409
    assert h.post(web, "save", h.command(p)).status_code == 409
    assert h.post(web, "handover", item["ref"] | {"seal": "1" * 64}).status_code == 409
    with projects.connect() as db:
        row = records.find(db, item["ref"]["id"])
        for edit in [{"revision": 9}, {"seal": "f" * 64}, {"mount": uuid4()}, {"parent": uuid4()}]:
            with pytest.raises(ObjectUnavailable):
                records.unpack(row | edit)
        assert records.unpack(row)[1]["version"] not in ("", "null", None)
    for method in ["read_review", "read_export"]:
        with monkeypatch.context() as ctx:
            ctx.setattr(projects.store, method, fail)
            assert (
                h.post(web, "open", {"mount": parent["ref"], "identity": None}).status_code == 503
            )
            assert h.post(web, "handover", item["ref"]).status_code == 503
    assert h.opening(web, parent) == (p, item)
    with ZipFile(BytesIO(h.download(web, item))) as z:
        assert "Ø30 台阶" in z.read("readme.txt").decode()
        assert json.loads(z.read("holding.json"))["proof"] == p


@pytest.mark.parametrize("parent_wins", [False, True])
def test_concurrent_commit_leaves_original_readable(web, monkeypatch, parent_wins):
    source, _, _ = h.upstream(web)
    p, _ = h.opening(web, source)
    first = h.save(web, h.command(p))
    early = h.command(p, first)
    rival = h.command(p, first, note="另一保持方案")
    later = source["form"] | {
        "operation": str(uuid4()),
        "base": source["ref"],
        "note": "另一安装版",
    }
    project = web.app.state.projects
    write = project.store.save_export

    def race(scope, op, raw):
        entry = write(scope, op, raw)
        if str(op) == early["operation"]:
            if parent_wins:
                mounts.save(project, mounting.Save.model_validate(later))
            else:
                records.save(project, model.Save.model_validate(rival))
        return entry

    with monkeypatch.context() as ctx:
        ctx.setattr(project.store, "save_export", race)
        assert h.post(web, "save", early).status_code == 409
    with project.connect() as db, pytest.raises(Conflict):
        records.find(db, early["operation"])
    same, last = h.opening(web, source)
    assert same == p and last["form"] == (first["form"] if parent_wins else rival)
    assert h.post(web, "preview", {"base": first["ref"], "spec": early["spec"]}).status_code == 409
    assert h.download(web, first)
