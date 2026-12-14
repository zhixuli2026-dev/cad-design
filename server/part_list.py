"""Read-only, edition-bound M12 change lists. Identity comes from saved links only."""

from typing import Literal
from uuid import UUID

from . import duty_records as boards
from . import part_files, shaft
from . import retainer_exports as exports
from . import retainer_records as records
from .chain_plan import Input
from .datum import Sha
from .engine import EngineError, digest, encoded
from .projects import Conflict
from .reach_policy import Ref
from .storage import ObjectUnavailable

FORMAT = "cad-design/M12-parts-1"
PARTS = ("jaw", "screw", "fence")


class Query(Input):
    kind: Literal["duties", "records"]
    base: Ref


class Download(Query):
    expected: Sha


def match(condition):
    if not condition:
        raise Conflict("清单与分工或工位版本不符，请重新核对")


def station(db, link, task=None):
    if not link:
        return None
    row = records.fetch(db, UUID(link["id"]))
    v = records.unpack(row)
    match(link == boards.reference(row))
    if task:
        boards.verify_link(row, v, link, task)
    item = records.describe(row, v, detail=True)
    report = v["report"]
    loc = v["location"]
    q = report["request"]
    tip = boards.current(db, row)
    job = exports.latest(db, row["id"])
    exports.bound(row, v, job)
    try:
        public = exports.public(job)
        state = (
            "missing"
            if not public
            else "pending"
            if public["phase"] == "ready"
            else public["phase"]
        )
    except ObjectUnavailable:
        public = None
        state = "receipt"
    if report["issues"]:
        state = "blocked"
    return {
        **{
            k: item[k]
            for k in (
                "ref",
                "series",
                "revision",
                "title",
                "reason",
                "base",
                "fingerprint",
                "land",
                "datum",
                "diameter",
                "issues",
            )
        },
        "latest": boards.reference(tip) | {"revision": tip["revision"]},
        "source": v["object"]["sha256"],
        "control": item.get("control"),
        "location": loc,
        "sign": report["sign"],
        "reach": report["reach"],
        "datumY": round(loc["midY"] + 36 * report["sign"], 6),
        "axes": report["axes"],
        "setup": q["setup"],
        "access": q["parent"]["request"]["access"],
        "job": public,
        "state": state,
        "evidence": None,
    }


def board(db, ref):
    row = boards.fetch(db, UUID(ref["id"]))
    b = boards.unpack(row)
    match(boards.reference(row) == ref)
    return b


def duties(db, ref):
    b = board(db, ref)
    if "change" not in b:
        raise Conflict("这版没有换件依据。可从具体工位核对本版与来源版。")
    base = b["form"]["base"]
    prior = board(db, base)
    change = b["change"]
    review = change["review"]["report"]
    tip = boards.head(db, UUID(b["series"]))
    match(
        prior["series"] == b["series"]
        and prior["revision"] + 1 == b["revision"]
        and prior["form"]["query"]["sha256"] == review["source"]
    )
    entries = []
    for i, action in enumerate(change["command"]["actions"]):
        slot = review["slots"][i]
        match(
            prior["links"][i] == slot["prior"] == action["prior"]
            and prior["form"]["duties"][i]["owner"] == slot["owner"]
        )
        before = station(db, slot["prior"], prior["proof"]["report"]["tasks"][i])
        task = b["proof"]["report"]["tasks"][i]
        after = station(db, b["links"][i], task)
        decision = action["decision"]
        match((after is None) == (decision == "defer"))
        if before:
            match(slot["check"]["report"]["source"] == before["fingerprint"])
        if after:
            match(before and after["reach"] == action["reach"])
            if decision == "new":
                match(not after["base"] and after["series"] != before["series"])
            else:
                match(
                    after["base"] == slot["prior"]
                    and after["series"] == before["series"]
                    and after["revision"] == before["revision"] + 1
                )
        entries.append(
            {
                "owner": slot["owner"],
                "target": task["report"]["target"]["name"],
                "decision": decision,
                "amendment": action["amendment"],
                "before": before,
                "after": after,
            }
        )
    return {
        "title": b["form"]["title"],
        "series": b["series"],
        "revision": b["revision"],
        "latest": boards.reference(tip) | {"revision": tip["revision"]},
        "previous": base | {"revision": prior["revision"]},
        "source": b["form"]["query"]["sha256"],
        "reason": b["form"]["reason"],
        "stations": entries,
    }


def single(db, ref):
    item = station(db, ref)
    before = station(db, item["base"])
    mode = "initial"
    if before:
        if before["series"] == item["series"]:
            match(before["revision"] + 1 == item["revision"])
            mode = "append"
        else:
            mode = "fork"
    return {
        **{k: item[k] for k in ("title", "series", "revision", "latest", "source", "reason")},
        "previous": (before["ref"] | {"revision": before["revision"]}) if before else None,
        "stations": [
            {
                "owner": None,
                "target": item["land"],
                "decision": mode,
                "amendment": None,
                "before": before,
                "after": item,
            }
        ],
    }


def snapshot(projects, query):
    q = query.model_dump(mode="json")
    with projects.connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        view = (duties if query.kind == "duties" else single)(db, q["base"])
    return {"format": FORMAT, "unit": "mm", "query": q, **view}


def inspect(projects, item):
    if item["state"] != "pending":
        return
    try:
        row, value, req, _ = records.verify(projects, Ref.model_validate(item["ref"]), fresh=True)
    except (ObjectUnavailable, Conflict, EngineError, ValueError):
        item["state"] = "source"
        return
    job = item["job"]
    with projects.connect() as db:
        actual = exports.latest(db, row["id"])
        exports.bound(row, value, actual)
        match(exports.public(actual) == job)
        entry = exports.artifact(actual)
    try:
        data = projects.store.read_export(row["id"], actual["id"], entry, exports.LIMIT)
    except ObjectUnavailable:
        item["state"] = "unavailable"
        return
    try:
        part_files.require(len(data) == entry["size"] and digest(data) == entry["sha256"])
        evidence = part_files.verify(data, value, req)
    except (ObjectUnavailable, ValueError):
        item["state"] = "invalid"
        return
    item.update(state="verified", evidence=evidence)


def amount(item, key):
    return item["setup"]["length"] if key == "screw" else item["reach"]


def line(s, key):
    a, b = s["before"], s["after"]
    if b is None:
        plan = "defer"
    elif b["issues"] or a and a["issues"]:
        plan = "blocked"
    elif not a:
        plan = "initial"
    elif s["decision"] in ("new", "fork"):
        plan = "independent"
    elif amount(a, key) != amount(b, key):
        plan = "adjust"
    elif a["sign"] != b["sign"]:
        plan = "move"
    else:
        plan = "keep"
    same = None
    result = "defer" if not b else "blocked" if plan == "blocked" else "unknown"
    if a and b and a["evidence"] and b["evidence"]:
        x = a["evidence"]["parts"][key]
        y = b["evidence"]["parts"][key]
        same = {k: x[k] == y[k] for k in ("step", "document", "value", "poses")}
        if plan == "independent":
            result = "independent"
        elif not same["value"]:
            result = "changed"
        elif not same["step"] or not same["document"]:
            result = "review"
        else:
            result = "same" if same["poses"] else "moved"
    elif b and b["evidence"] and not a:
        result = "initial"
    return {
        "part": key,
        "quantity": {"fence": 0, "jaw": 1, "screw": 2}[key],
        "plan": plan,
        "result": result,
        "same": same,
    }


@shaft.record_session()
def build(projects, query, *, check):
    view = snapshot(projects, query)
    original = digest(encoded(view))
    if check:
        for s in view["stations"]:
            for item in (s["before"], s["after"]):
                if item:
                    inspect(projects, item)
        # No row lock while reading objects or validating solids. A change of task,
        # edition or current tip invalidates the whole observation.
        if original != digest(encoded(snapshot(projects, query))):
            raise Conflict("出件状态或后续版本有变化，请刷新清单重新核对")
    for s in view["stations"]:
        s["lines"] = [line(s, k) for k in PARTS]
    complete = all(
        s["before"] and s["after"] and s["before"]["state"] == s["after"]["state"] == "verified"
        for s in view["stations"]
    )
    report = {**view, "checked": check, "complete": complete}
    return {"report": report, "fingerprint": digest(encoded(report))}
