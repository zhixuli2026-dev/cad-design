"""Check a single issued handover against adverse inputs and interrupted local adoption."""

from io import BytesIO
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from fastapi.testclient import TestClient

from dev import find_cli
from scripts import receive_cases as c
from server import receive, receive_pack, receive_source
from server.api import create_app
from server.batch_records import archive
from server.engine import digest, encoded
from server.projects import Conflict
from server.storage import ObjectUnavailable

RAW = c.INPUT.read_bytes()


def files(buf=RAW):
    with ZipFile(BytesIO(buf)) as z:
        return {k: z.read(k) for k in z.namelist() if k != "sha256.txt"}


def state():
    return receive_pack.document(files()["rebuild.json"])


def repack(doc):
    return archive(files() | {"rebuild.json": encoded(doc)})


def test_expected_reference_and_empty_approval():
    assert digest(RAW) == c.PIN
    with pytest.raises(Conflict, match="交接单"):
        receive_source.decode(RAW, "a" * 64)
    src, doc, form, _ = receive_source.decode(RAW, c.PIN)
    issued = receive_source.summary(doc, c.PIN, src)
    assert issued["height"] == form.trial.height == 41.53
    assert issued["previousUm"] == 30 and issued["currentUm"] == 32
    assert issued["oldMargin"] < 0 < issued["previousMargin"]
    assert issued["previousMargin"] - issued["oldMargin"] == pytest.approx(0.002)
    assert issued["fixedMargin"] < 0 and not issued["production"]
    assert issued["selection"]["id"] == "exchange" and issued["originalAngle"] == 110
    assert issued["duties"] and "小轴" in issued["note"]


@pytest.mark.parametrize(
    "path",
    ["seat-32.step", "clear-32.step", "held-20.step", "profile.json", "seat-32.sc", "impact.zip"],
)
def test_missing_evidence_even_with_new_hash(path):
    parts = files()
    parts.pop(path)
    packet = archive(parts)
    with pytest.raises(Conflict, match="缺件"):
        receive_source.read_package(packet, digest(packet))


def test_nested_missing_referenced_workpiece():
    names = ["impact.zip", "source.zip", "holding.zip", "mounting.zip", "mechanism.zip"]
    levels = [files()]
    for key in names:
        levels.append(files(levels[-1][key]))
    del levels[-1]["shaft-20.step"]
    for i in reversed(range(len(names))):
        levels[i][names[i]] = archive(levels[i + 1])
    packet = archive(levels[0])
    with pytest.raises(Conflict, match="shaft-20.step"):
        receive_source.read_package(packet, digest(packet))


def test_directory_and_decoding_guards():
    bad = archive(files() | {"other/info.txt": b"not a package member"})
    with pytest.raises(Conflict, match="未约定"):
        receive_pack.inspect(bad, digest(bad))
    buf = BytesIO()
    with ZipFile(buf, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("impact.zip", b"a")
        with pytest.warns(UserWarning):
            z.writestr("impact.zip", b"b")
    with pytest.raises(Conflict, match="重名"):
        receive_pack.inspect(buf.getvalue(), digest(buf.getvalue()))
    for raw in (b'{"x":3,"x":5}', b'{"x":1e9999}', b'{"x":NaN}'):
        with pytest.raises(Conflict):
            receive_pack.document(raw)
    too_big = archive(files() | {"readme.txt": b"x" * 500000})
    with pytest.raises(Conflict, match="展开量"):
        receive_pack.inspect(too_big, digest(too_big))
    for packet in [b"", RAW[:-28], RAW + b"suffix", b"x" * (receive_pack.LIMIT + 1)]:
        with pytest.raises(Conflict):
            receive_source.read_package(packet, digest(packet))


@pytest.mark.parametrize(
    "item",
    [
        "authority",
        "common",
        "production",
        "axis",
        "confirmation",
        "notice",
        "title",
        "history",
        "source",
        "version",
        "grid",
    ],
)
def test_untrusted_rewritten_project(item):
    doc = state()
    report = doc["proof"]["report"]
    if item == "authority":
        report["trial"]["authorization"] = "inspect"
        doc["save"]["trial"] = report["trial"]
    elif item == "common":
        report["policy"]["common"] = True
    elif item == "production":
        report["production"] = True
    elif item == "axis":
        report["geometry"]["chain"]["axisOk"] = False
    elif item == "confirmation":
        doc["save"]["confirm"] = False
    elif item == "notice":
        report["trial"]["notice"]["id"] = str(uuid4())
        doc["save"]["trial"] = report["trial"]
    elif item == "title":
        doc["project"]["title"] = "其他工位"
    elif item == "history":
        doc["project"]["history"][1]["latest"]["revision"] += 1
    elif item == "source":
        doc["commission"] = None
    elif item == "version":
        doc["revision"] = 1
    else:
        report["trial"]["height"] = 41.526
        doc["save"]["trial"] = report["trial"]
    doc["save"]["expected"] = doc["proof"]["fingerprint"] = digest(encoded(report))
    packet = repack(doc)
    with pytest.raises(Conflict):
        receive_source.read_package(packet, digest(packet))


@pytest.mark.parametrize(
    "replace,other",
    [
        ("held-20.step", "held-32.step"),
        ("held-32.step", "clear-32.step"),
        ("clear-32.step", "held-32.step"),
    ],
)
def test_changed_shape(replace, other):
    parts = files()
    packet = archive(parts | {replace: parts[other]})
    with pytest.raises(Conflict):
        receive_source.read_package(packet, digest(packet))


def test_fabricated_performance():
    doc = state()
    report = doc["proof"]["report"]
    report["geometry"]["chain"]["axisMargin"] += 0.05
    doc["save"]["expected"] = doc["proof"]["fingerprint"] = digest(encoded(report))
    packet = repack(doc)
    find_cli()
    with pytest.raises(Conflict, match="性能"):
        receive_source.read_package(packet, digest(packet), full=True)


def test_receipt_write_failure_and_concurrent_adoption(isolated_settings, monkeypatch):
    find_cli()
    with TestClient(create_app(isolated_settings), headers=c.HEADERS) as web:
        store = web.app.state.projects.store
        op = state()["save"]["operation"]
        assert web.post(c.ROOT + "/check", params={"sha256": c.PIN}, content=RAW).status_code == 415
        assert c.upload(web, b"x" * (receive.LIMIT + 1), c.PIN).status_code == 413
        assert c.upload(web, RAW, c.PIN, str(uuid4())).status_code == 409

        def broken(*_args, **_kwargs):
            raise ObjectUnavailable("测试存储中断")

        with monkeypatch.context() as patch:
            patch.setattr(store, "save_export", broken)
            assert c.upload(web, RAW, c.PIN, op).status_code == 503
        c.fresh(web)
        ctx = c.checked(c.upload(web, RAW, c.PIN, op))
        first = ctx["source"]
        assert c.post(web, ctx, "handover", first["ref"] | {"seal": "0" * 64}).status_code == 409
        req = c.trial(ctx, first, 41.52)
        with monkeypatch.context() as patch:
            patch.setattr(store, "read_export", broken)
            assert c.post(web, ctx, "preview", req).status_code == 503
            assert c.post(web, ctx, "handover", first["ref"]).status_code == 503
        draft = c.preview(web, ctx, req)
        cmd = c.change(draft, "人工先确认")
        save = store.save_export
        adopted = []

        def interleave(scope, key, raw):
            entry = save(scope, key, raw)
            if str(key) != cmd["operation"]:
                adopted.append(c.checked(c.post(web, ctx, "save", cmd))["record"])
            return entry

        with monkeypatch.context() as patch:
            patch.setattr(store, "save_export", interleave)
            assert c.post(web, ctx, "save", c.change(draft, "晚到候选")).status_code == 409
        data = c.opening(web, ctx)
        assert data["history"] == [adopted[0], first]
        assert c.download(web, ctx, first) == RAW
        assert c.post(web, ctx, "preview", req).status_code == 409
