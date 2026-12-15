"""Trace one accepted positioning decision along this duty's own immutable ancestry."""

from uuid import UUID

from . import duty_records as boards
from .projects import Conflict
from .storage import ObjectUnavailable


def extract(value, ref):
    """Expose only the engineering facts needed for a fresh decision."""
    archive = value["change"]
    r = archive["review"]["report"]
    obj = r["objective"]
    index = obj["index"]
    slot = r["slots"][index]
    check = slot["byGoal"]["report"]
    proposed = check["proposal"]
    return {
        "source": ref,
        "series": value["series"],
        "revision": value["revision"],
        "workpiece": r["query"]["sha256"],
        "evidence": "accepted-design",
        "index": index,
        "owner": obj["owner"],
        "protected": obj["protected"],
        "land": obj["land"],
        "target": obj["target"],
        "end": obj["end"],
        "side": obj["side"],
        "axis": r["axis"],
        "minimum": obj["minimum"],
        "window": check["limits"]["window"],
        "lower": obj["lower"],
        "upper": obj["upper"],
        "before": check["reach"],
        "after": proposed["reach"],
        "achieved": proposed["slack"],
        "amended": archive["command"]["actions"][index]["amendment"] is not None,
        "links": value["links"],
    }


def owners(value):
    return [d["owner"] for d in value["form"]["duties"]]


def discover(db, base, ref, *, lock=False):
    """Search backward by the stored parent, never by a user-supplied source id."""
    value = base
    source = ref.model_dump(mode="json")
    reassigned = False
    edited = False
    while True:
        reassigned |= owners(value) != owners(base) or value["form"]["decision"] != "split"
        edited |= value["links"] != base["links"]
        if value.get("change", {}).get("review", {}).get("report", {}).get("objective"):
            return {
                "status": "reassigned" if reassigned else "edited" if edited else "available",
                "basis": extract(value, source),
            }
        source = value["form"]["base"]
        if not source:
            return None
        row = db.execute(
            "SELECT * FROM cad_duty_plans WHERE id=%s AND series=%s AND revision=%s"
            + (" FOR SHARE" if lock else ""),
            (UUID(source["id"]), UUID(base["series"]), value["revision"] - 1),
        ).fetchone()
        if not row or boards.reference(row) != source:
            return {"status": "unavailable"}
        try:
            value = boards.unpack(row)
        except (Conflict, ObjectUnavailable):
            return {"status": "unavailable"}


def screen(note, slots):
    if not note or note["status"] != "available":
        return note
    for i, s in enumerate(slots):
        options = [v["land"]["key"] for v in s["choices"] if v["overlap"] > 0]
        if len(options) != 1 or (s["target"] and s["target"]["key"] != options[0]):
            return {**note, "status": "ambiguous", "clarify": i}
    return note


def require(note, source):
    if (
        not note
        or note["status"] != "available"
        or note["basis"]["source"] != source.model_dump(mode="json")
    ):
        raise Conflict("上次依据不适用于当前分工或选段。请核对工位、原版与外圆后独立复核")
    return note["basis"]


def compare(basis, goal, slots):
    if not goal:
        raise Conflict("需明确本次定位要求才能参考原决定")
    i = goal["index"]
    s = slots[i]
    old = s["check"]["report"]
    if (
        basis["index"] != i
        or basis["owner"] != goal["owner"]
        or basis["protected"] != goal["protected"]
        or basis["target"] != s["old"]["key"]
        or basis["end"] != old["original"]["end"]["key"]
        or basis["side"] != goal["side"]
        or basis["after"] != old["reach"]
        or basis["links"] != [slot["prior"] for slot in slots]
        or basis["evidence"] != "accepted-design"
        or basis["achieved"] < basis["minimum"]
    ):
        raise Conflict("上次的测量职责、止挡或定位依据已经变化")
    status = goal["status"]
    return {
        "basis": basis,
        "atCurrent": old["limits"]["slack"],
        "changedGoal": basis["minimum"] != goal["minimum"],
        "currentWindow": old["limits"]["window"],
        "result": ("keep" if goal["reach"] == old["reach"] else "adjust")
        if status == "ready"
        else status,
    }


def validate(q, r):
    entry = r.get("comparison")
    if q.precedent is None:
        if "comparison" in r:
            raise Conflict("未选择引用先例")
        return
    if not entry or not q.goal or not r.get("objective"):
        raise Conflict("先例缺少本次定位复算")
    basis = entry["basis"]
    if (
        basis["source"] != q.precedent.model_dump(mode="json")
        or basis["workpiece"] != r["source"]
        or basis["axis"] != r["oldAxis"]
        or screen({"status": "available"}, r["slots"])["status"] != "available"
        or compare(basis, r["objective"], r["slots"]) != entry
    ):
        raise Conflict("先例和本次复算不一致")
