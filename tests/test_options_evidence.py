"""Resealed contradictions in the fixed V0.32 direction study."""

import json

import pytest

from scripts import check_options as check
from scripts.check_practice import signed


def test_options_evidence():
    check.main()


@pytest.mark.parametrize(
    "case,reason",
    [
        ("order", "ranking"),
        ("bias", "scope"),
        ("axis", "input transform"),
        ("hand", "choice"),
        ("limit", "axial bounds"),
        ("clock", "only clock changed"),
        ("favorable", "limiting witness"),
        ("distance", "tool access"),
        ("window", "window sources"),
        ("wrongEnd", "end cut"),
        ("move", "tool path"),
        ("lostDriver", "tool protection"),
        ("channel", "tool channel margin"),
        ("under", "tool spacing"),
        ("granted", "permission"),
        ("ticket", "handoff"),
        ("datum", "choice witness"),
        ("excess", "material and reserve"),
    ],
)
def test_option_tamper(case, reason):
    files = check.previous.read("kept", root=check.ROOT)
    r = json.loads(files["guide.json"])
    ticket = json.loads(files["reopen.json"])
    c = r["comparison"]
    row = c["rows"][1]
    review = row["review"]
    approval = r["confirmation"]
    p = r["proof"]
    if case == "order":
        c["order"].reverse()
    if case == "bias":
        c["rules"]["policy"] = "fixed"
    if case == "axis":
        review["plan"]["placement"]["matrix"][3] += 0.1
    if case == "hand":
        approval["veto"] = ["-X"]
    if case == "limit":
        row["axial"]["release"] = 4
    if case == "clock":
        review["request"]["links"]["clock"] = 5
    if case == "favorable":
        row["adjacent"] = {"reach": 8.1}
    if case == "distance":
        row["grip"]["window"] = 2.8
    if case == "window":
        c["request"]["grip"]["window"][0] = 1
    if case == "wrongEnd":
        review["after"]["bounds"][0] -= 1
    if case == "move":
        row["grip"]["sweep"][2] += 0.5
    if case == "lostDriver":
        p["checks"]["grip"].pop("driver1")
    if case == "channel":
        p["channels"]["P01"]["grip"]["movement"] = 0
    if case == "under":
        p["checks"]["grip"]["driver1"]["lower"] = 0.1
    if case == "granted":
        c["request"]["instruction"] = "沿用原孔，优先不改料，方向固定，仅保留原件"
    if case == "ticket":
        ticket["last"] = "+X"
    if case == "excess":
        row["removed"] = 10

    def stamp(d, k):
        d.pop(k)
        d[k] = signed(d)
        return d[k]

    r["review"] = review
    p["preview"] = stamp(review, "preview")
    p["choice"] = approval["witness"] = stamp(row, "witness")
    if case == "datum":
        p["choice"] = c["rows"][0]["witness"]
    approval["preview"] = stamp(c, "preview")
    ticket["request"] = c["request"]
    ticket["previous"] = stamp(r, "receipt")
    stamp(ticket, "checksum")
    files["guide.json"] = json.dumps(r).encode()
    files["reopen.json"] = json.dumps(ticket).encode()
    with pytest.raises(ValueError, match=reason):
        check.audit("kept", files)
