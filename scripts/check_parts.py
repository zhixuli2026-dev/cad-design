"""Independently read the four synthetic M12 handovers. No server or native execution."""

import argparse
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from .check_changeover import DATA, sha, signed
from .check_duty_change import part
from .check_fence import near, volume
from .check_retainer import check_archive
from .check_shaft import bounds, read

ROOT = DATA / "v046"
CASES = {
    "service": ("E", "margin", 6.05),
    "cpu": ("E", "margin", 6.05),
    "gl": ("D", "keep", 7.3),
    "transfer": ("E", "nearest", 7.1),
}
KEYS = ("jaw", "screw", "fence")


def read_proof(proof):
    r = proof["report"]
    assert r["format"] == "cad-design/M12-parts-1" and r["unit"] == "mm"
    assert signed(r) == proof["fingerprint"]
    return r


def sheet(path, proof):
    r = read_proof(proof)
    with ZipFile(path) as z:
        names = ["change-list.txt", "parts.json", "sha256.txt"]
        assert z.namelist() == names
        values = {n: z.read(n) for n in names}
    assert values["sha256.txt"] == "".join(f"{sha(values[n])}  {n}\n" for n in names[:2]).encode()
    assert json.loads(values["parts.json"]) == proof and r["checked"]
    note = values["change-list.txt"]
    assert note.startswith(b"\xef\xbb\xbf")
    text = note.decode("utf-8-sig")
    assert proof["fingerprint"] in text and r["query"]["base"]["id"] in text and r["reason"] in text
    assert ("两侧交付已核对" if r["complete"] else "资料不全") in text
    assert "不批准加工或采购" in text
    for name in ("成品止挡 × 1", "螺钉 × 2", "加工阶段，不另计"):
        assert text.count(name) == len(r["stations"])
    badges = {"changed": "尺寸与实体改变", "same": "模型与位置相同", "unknown": "资料待补"}
    for code, msg in badges.items():
        assert text.count(msg) == sum(
            line["result"] == code for s in r["stations"] for line in s["lines"]
        )
    for s in r["stations"]:
        for x in (s["before"], s["after"]):
            assert x["ref"]["id"] in text and x["source"] in text
            if x["evidence"]:
                assert x["job"]["file"]["sha256"] in text
                assert all(m["step"] in text for m in x["evidence"]["parts"].values())
    return {n: sha(raw) for n, raw in values.items()}


def check_model(files, key, x):
    amount = x["setup"]["length"] if key == "screw" else x["reach"]
    arg = "stem" if key == "screw" else "reach"
    with ZipFile(BytesIO(files.read(key + ".sc"))) as native:
        assert native.namelist().count("document.json") == 1
        doc = native.read("document.json")
    v = json.loads(doc)
    assert v["units"] == "mm"
    (user,) = [p for p in v["params"] if p["model"] is False]
    assert user["name"] == arg and user["unit"] == "mm"
    assert user["expr"].endswith(" mm") and float(user["expr"][:-3]) == amount
    poses = [{"rotateZ": 180, "translate": [12, -15, 11]}]
    if key == "screw":
        poses = [{"rotateZ": 0, "translate": [a, -19.5, 20 - amount]} for a in (-6, 6)]
    raw = files.read(key + ".step")
    body = read(raw)
    m = x["evidence"]["parts"][key]
    assert m["step"] == sha(raw) and m["document"] == sha(doc)
    assert m["parameter"] == arg and m["value"] == amount and m["poses"] == poses
    near(m["volume"], volume(body))
    for a, b in zip(m["bounds"], bounds(body), strict=True):
        near(a, b)
    return m["step"]


def file_proof(path, x, raw):
    job = x["job"]
    assert x["state"] == "verified" and job["phase"] == "ready"
    assert job["file"] == {"size": path.stat().st_size, "sha256": sha(path.read_bytes())}
    p = x["evidence"]
    assert p["thread"] == "nominal-cylinders" and set(p["parts"]) == set(KEYS)
    with ZipFile(path) as z, ZipFile(BytesIO(z.read("original.zip"))) as blank:
        report = json.loads(z.read("study.json"))
        assert signed(report) == x["fingerprint"]
        assert report["request"]["setup"] == x["setup"]
        parent = report["request"]["parent"]["request"]
        assert parent["access"] == x["access"] == "both"
        assert parent["trial"]["target"] == x["location"]["targetKey"]
        assert parent["trial"]["datumKey"] == x["location"]["endKey"]
        for k in ("land", "datum", "axes", "sign", "issues", "reach"):
            assert report[k] == x[k]
        results = {k: check_model(blank if k == "fence" else z, k, x) for k in KEYS}
    obs = check_archive(path, local=(raw, x["land"], x["reach"]))
    assert obs["parent"] == p["parent"] and p["neighbor"] == [obs["neighborGap"]] * 2
    return {"sha256": obs["sha256"], **results}


def design(x, name, land, revision, reach, stem=11):
    assert x["revision"] == revision and x["source"] == sha(part(name))
    assert x["land"] == land and x["sign"] == -1 and x["datum"] == "F1" and x["diameter"] == 32
    assert x["axes"] == [[-6, -19.5], [6, -19.5]] and not x["issues"]
    assert x["reach"] == reach and x["setup"]["length"] == stem
    assert x["setup"]["diameter"] == 13 and x["setup"]["drive"] == "separate"
    c = x["control"]
    assert c["scope"] == "hard" and c["side"] == "left" and c["reach"] == reach
    assert c["datumY"] == x["datumY"] == round(-24 - reach, 6)
    near(x["location"]["midY"], 12 - reach)


def expected(s, changed, complete):
    for key, n, line in zip(KEYS, (1, 2, 0), s["lines"], strict=True):
        different = key in changed
        assert (line["part"], line["quantity"]) == (key, n)
        assert line["plan"] == ("adjust" if different else "keep")
        if not complete:
            assert line["result"] == "unknown" and line["same"] is None
            continue
        assert line["result"] == ("changed" if different else "same")
        a, b = [s[k]["evidence"]["parts"][key] for k in ("before", "after")]
        facts = {k: a[k] == b[k] for k in ("step", "document", "value", "poses")}
        assert facts == line["same"]
        assert all(facts[k] == (not different) for k in ("step", "document", "value"))
        assert facts["poses"] == (not different or key != "screw")


def compare(proof, case, complete):
    r = read_proof(proof)
    material, action, reach = CASES[case]
    assert r["complete"] is complete and r["checked"]
    assert r["query"]["kind"] == "duties" and r["previous"]["revision"] == 2 and r["revision"] == 3
    assert r["query"]["base"] | {"revision": 3} == r["latest"] and r["source"] == sha(
        part(material)
    )
    assert r["previous"]["id"] != r["latest"]["id"]
    ids = set()
    jobs = set()
    for i, s in enumerate(r["stations"]):
        k = ("L2", "L4")[i]
        assert s["owner"] == "AB"[i] and s["target"] == k
        assert s["decision"] == ("keep" if i else action)
        a, b = s["before"], s["after"]
        design(a, "C", k, 2, 17.425 if i else 7.3)
        design(b, material, k, 3, 17.425 if i else reach)
        assert a["series"] == b["series"] and a["ref"] == b["base"]
        assert a["latest"] == b["latest"] == b["ref"] | {"revision": 3}
        assert a["control"]["updated"] == a["ref"]["id"]
        changed = i == 0 and reach != 7.3
        if changed:
            edit = s["amendment"]
            assert edit["rule"] == a["ref"]["id"] and (edit["before"], edit["after"]) == (
                7.3,
                reach,
            )
            assert (
                b["control"]["updated"] == b["ref"]["id"]
                and edit["reason"] == b["control"]["reason"]
            )
        else:
            assert s["amendment"] is None and a["control"] == b["control"]
        for x in (a, b):
            ids.add(x["ref"]["id"])
            if complete or case == "transfer" and x is a:
                assert x["state"] == "verified" and x["evidence"]
                jobs.add(x["job"]["id"])
            else:
                assert x["state"] == "missing" and not x["job"] and x["evidence"] is None
        expected(s, {"jaw", "fence"} if changed else set(), complete)
    assert len(ids) == 4 and len(jobs) == (4 if complete else 2 if case == "transfer" else 0)
    return r


def service(root, journal, verified):
    assert journal["refused"] == {"stale": 409, "newer": 409}
    for phase in ("preview", "queued"):
        r = read_proof(journal[phase])
        assert r["query"] == verified["query"] and not r["complete"] and not r["checked"]
        for s in r["stations"]:
            expected(s, {"jaw", "fence"} if s["target"] == "L2" else set(), False)
            for x in (s["before"], s["after"]):
                assert not x["evidence"] and x["state"] != "verified"
    single = read_proof(journal["single"])
    assert single["complete"] and single["query"]["kind"] == "records" and single["revision"] == 4
    (s,) = single["stations"]
    a, b = s["before"], s["after"]
    assert a["ref"] == b["base"] and single["query"]["base"] == b["ref"]
    assert s["decision"] == "append" and s["owner"] is None and s["target"] == "L4"
    design(b, "E", "L4", 4, 17.425, 10.5)
    expected(s, {"screw"}, True)
    prior = verified["stations"][1]["after"]
    assert prior | {"latest": b["latest"]} == a
    old = read_proof(journal["history"])
    assert old["query"] == verified["query"] and old["stations"][0] == verified["stations"][0]
    assert (
        old["stations"][1]["after"] == a
        and old["stations"][1]["lines"] == verified["stations"][1]["lines"]
    )
    assert old["stations"][1]["before"]["latest"] == a["latest"] == b["ref"] | {"revision": 4}
    return {
        "screwOnly": sheet(root / "screw-only.zip", journal["single"]),
        "screw": file_proof(root / "screw.zip", b, part("E")),
    }


def inspect(root, case):
    j = json.loads((root / "journal.json").read_bytes())
    verified = compare(j["checked"], case, True)
    earlier = compare(j["missing"], case, False)
    assert earlier["query"] == verified["query"]
    result = {
        "partial": sheet(root / "missing.zip", j["missing"]),
        "handover": sheet(root / "handover.zip", j["checked"]),
    }
    for s, t in zip(verified["stations"], earlier["stations"], strict=True):
        for k in ("before", "after"):
            x = s[k]
            missing = t[k]
            assert all(
                x[field] == v
                for field, v in missing.items()
                if field not in ("state", "evidence", "job")
            )
            if missing["evidence"]:
                assert x == missing
            name = k + "-" + s["target"]
            result[name] = file_proof(
                root / (name + ".zip"), x, part("C" if k == "before" else CASES[case][0])
            )
    if case == "service":
        result.update(service(root, j, verified))
    elif case == "transfer":
        assert j["prior"] == "0.45.0" and j["produced"] == ["linux", "linux", "linux", "nt"]
        assert j["stale"] == 409 and j["identicalMembers"]
        assert result["handover"] == sheet(root / "windows.zip", j["checked"])
    else:
        assert j["cpu"] == (case == "cpu") and j["seconds"]["single"] > j["seconds"]["saved"]
    return result


def audit(root):
    reports = {name: inspect(root / name, name) for name in CASES}
    for key in ("jaw", "screw", "fence"):
        for side in ("before-L2", "before-L4", "after-L4"):
            assert len({r[side][key] for r in reports.values()}) == 1
        assert len({r["after-L2"][key] for r in reports.values()}) == (1 if key == "screw" else 3)
        assert reports["service"]["after-L2"][key] == reports["cpu"]["after-L2"][key]
    return reports


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?", default=ROOT)
    print(json.dumps(audit(p.parse_args().folder), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
