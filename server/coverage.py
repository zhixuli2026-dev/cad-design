"""Assign a small, explicit set of checks to identical, independent fixtures."""

from decimal import Decimal
from itertools import product


def allocate(tasks, mode, rows):
    """An index selects one entire mechanical state, shared by every check at a station."""
    required = [task.code for task in tasks]
    seats = []
    for k, task in enumerate(tasks):
        passed, review = [], []
        for i, row in enumerate(rows):
            s = row["readings"][k]["status"]
            if row["mechanical"]:
                if s == "pass":
                    passed.append(i)
                elif s == "review":
                    review.append(i)
            elif not row["issues"] and s != "fail":
                gates = [row[key]["status"] for key in ("travel", "deviation") if key in row]
                if "review" in gates and set(gates) <= {"pass", "review"}:
                    review.append(i)
        seats.append({"code": task.code, "passed": passed, "review": review})
    common = [i for i in range(len(rows)) if all(i in s["passed"] for s in seats)]
    locked = {t.owner for t in tasks if t.owner in ("A", "B")}
    pending = [t.code for t in tasks if t.owner == "pending"]
    uncovered = [s["code"] for s in seats if not s["passed"]]
    conflict = mode == "same" and len(locked) > 1

    def options(allow_review):
        # Enumerate responsibilities first. For fixed responsibilities the earliest
        # compatible position per group minimizes the total travel independently.
        roles = [(t.owner,) if t.owner in ("A", "B") else ("A", "B") for t in tasks]
        for owners in product(*roles):
            if mode == "same" and len(set(owners)) != 1:
                continue
            layouts = []
            for station in sorted(set(owners)):
                group = [j for j, x in enumerate(owners) if x == station]
                index = next(
                    (
                        i
                        for i in range(len(rows))
                        if all(
                            i in seats[j]["passed"] or (allow_review and i in seats[j]["review"])
                            for j in group
                        )
                    ),
                    None,
                )
                if index is None:
                    break
                layouts.append(
                    {"station": station, "index": index, "codes": [required[j] for j in group]}
                )
            else:
                total = sum(Decimal(str(rows[x["index"]]["offset"])) for x in layouts)
                yield (len(layouts), total, owners), layouts

    best = min(options(False), key=lambda x: x[0], default=None)
    layouts = best[1] if best else []
    if conflict:
        state = "conflict"
    elif layouts:
        state = "pending" if pending else "ready"
    elif next(options(True), None):
        state = "review"
    elif uncovered:
        state = "uncovered"
    elif mode == "same":
        state = "disjoint"
    else:
        state = "capacity"
    return {
        "state": state,
        "tasks": seats,
        "common": common,
        "uncovered": uncovered,
        "pending": pending,
        "layouts": layouts,
    }


def snapshot(result):
    """One saved STEP pose is the anchor. Record all station poses, never merge them."""
    return {
        "coverage": result["coverage"],
        "positions": [
            {
                key: row[key]
                for key in (
                    "pose",
                    "offset",
                    "proof",
                    "readings",
                    "minimum",
                    "deviation",
                    "travel",
                    "neighbors",
                )
                if key in row
            }
            for row in result["options"]
            if row["eligible"]
        ],
    }
