"""Verify the issued workpiece, decision and assembly chain without consulting the sender."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from . import concept, concept_intent, fence, metrology, metrology_source, rebuild
from . import rebuild_shape as geometry
from . import takeover_impact as impact
from . import takeover_records as notes
from .engine import digest, encoded
from .mechanism_geometry import read
from .projects import Conflict
from .receive_pack import BAD, document, inspect, require


def check_commission(doc, review, parts):
    original = doc["commission"]
    project = doc["project"]
    form = concept_intent.Save.model_validate(original["form"])
    record = original["record"]
    request = record["request"]
    intent = concept.interpret(form.request)
    study = concept.compare(form.request.facts, intent, [20, 32])
    require(
        form.model_dump(mode="json") == original["form"]
        and form.expected == digest(encoded(record))
        and original["form"]["request"] == request
        and form.title == project["title"] == review["form"]["title"]
        and form.choice == "exchange"
        and record["ready"] is True
        and record["issues"] == []
        and record["format"] == concept.FORMAT
        and intent == record["intent"]
        and intent["target"] == "axis"
        and record["functions"] == concept.DUTY
        and record["study"] == concept.browser_numbers(study)
        and study["recommendation"] == "exchange"
        and project["locked"] is False
        and project["series"] == str(form.operation) == original["review"]["id"] == review["series"]
        and original["review"] == review["review"]
        and record["review"] == review["form"]["expected"] == review["proof"]["fingerprint"]
        and form.confirm == review["proof"]["confirm"]
        and request["parts"] == review["form"]["query"]["parts"]
        and project["briefs"] == [p["brief"] for p in request["parts"]],
        "委托、保护条件或已选换座方案与评审不符。",
    )
    evidence = {p["diameter"]: p["sha256"] for p in record["inputs"]}
    require(
        len(evidence) == len(record["inputs"]) == 2
        and {e["sha256"]: e["size"] for e in request["parts"]}
        == {digest(parts[f"shaft-{d}.step"]): len(parts[f"shaft-{d}.step"]) for d in (20, 32)}
        and all(evidence[d] == digest(parts[f"shaft-{d}.step"]) for d in (20, 32)),
        "原轴件与委托列出的两份输入不一致。",
    )


def upstream(doc, impact_doc, meter, holding, mount, mech, review, packs):
    # The references in the receiving package are provenance only, never local storage keys.
    _, i, m, h, a, _ = packs
    chain = doc["project"]["history"]
    require(
        [v["name"] for v in chain] == ["review", "mechanism", "mount", "hold", "meter"],
        "缺少装配版本链。",
    )
    refs = []
    for row, material, packet in zip(
        chain[1:],
        (mech, mount, holding, meter),
        (a["mechanism.zip"], h["mounting.zip"], m["holding.zip"], i["source.zip"]),
        strict=True,
    ):
        ticket = material["save"]
        require(
            row["revision"] == material["revision"]
            and row["ref"]["id"] == ticket["operation"]
            and row["expected"] == ticket["expected"]
            and row["note"] == ticket["note"],
            "上游采用记录与装配包不符。",
        )
        refs.append(
            {
                "form": ticket,
                "revision": row["revision"],
                "ref": row["ref"],
                "sha256": digest(packet),
            }
        )
    require(
        all(v["latest"] == v["ref"] | {"revision": v["revision"]} for v in chain)
        and chain[0]["ref"] == review["review"]
        and chain[0]["expected"] == review["form"]["expected"]
        and chain[0]["revision"] == review["revision"] == 1,
        "上游版本已失效。请交付当时采用的完整项目。",
    )
    mech_ref, mount_ref, hold_ref, range_ref = refs
    require(
        impact_doc["record"] == {k: range_ref[k] for k in ("ref", "revision", "sha256")},
        "通知引用了另一份量程版。",
    )
    source = metrology_source.extract(
        m["holding.zip"], hold_ref, mount_ref, mech_ref, review | {"ref": review["review"]}
    )
    saved = metrology.Save.model_validate(meter["save"])
    basis = metrology.compute(saved.spec, source)
    require(
        saved.model_dump(mode="json") == meter["save"]
        and basis == meter["proof"]
        and basis["fingerprint"] == saved.expected,
        "测线、尺寸链或量程依据已变。",
    )
    notice = impact.Save.model_validate(impact_doc["form"])
    result = notes.analysis_for(notice, basis, source)["analysis"]
    require(
        notice.model_dump(mode="json") == impact_doc["form"]
        and result == impact_doc["analysis"]
        and notice.query.meter.model_dump(mode="json") == range_ref["ref"],
        "工艺通知与原评审不符。",
    )
    return source, saved, basis, notice, result["report"], (mount_ref, mech_ref)


def decode(raw, expected):
    packs = inspect(raw, expected)
    f, i, m, h, a, b = packs
    doc = document(f["rebuild.json"])
    review = document(b["review.json"])
    check_commission(doc, review, b)
    source, saved, basis, notice, proposal, assembly = upstream(
        doc,
        document(i["impact.json"]),
        document(m["metrology.json"]),
        document(h["holding.json"]),
        document(a["mounting.json"]),
        document(b["assembly.json"]),
        review,
        packs,
    )
    form = rebuild.Save.model_validate(doc["save"])
    trial = form.trial
    revision = doc["revision"]
    require(
        type(revision) is int
        and 0 < revision < 2**31 - 1
        and (trial.base is None) == (revision == 1)
        and (not trial.base or trial.base.id != form.operation)
        and form.model_dump(mode="json") == doc["save"]
        and form.confirm
        and not trial.obstacle
        and notice.operation == trial.notice.id,
        "改型版缺少有效授权、父版或确认。",
    )
    policy = rebuild.design_policy(
        notice, trial.notice, proposal, source, saved, basis, doc["commission"]
    )
    src = {
        "held": m["holding.zip"],
        "assembly": assembly,
        "source": source,
        "change": proposal["after"]["report"],
        "legacy": next(s for s in basis["report"]["states"] if s["diameter"] == 32)["chain"],
        "commission": doc["commission"],
        "project": doc["project"],
        "impact": f["impact.zip"],
        "policy": policy,
    }
    rebuild.allowed(src, trial)
    proof = doc["proof"]
    r = proof["report"]
    g = r["geometry"]
    require(
        digest(encoded(r)) == form.expected == proof["fingerprint"]
        and r["trial"] == doc["save"]["trial"]
        and r["format"] == rebuild.FORMAT
        and r["production"] is False
        and r["quantityApproved"] is False
        and r["policy"] == policy
        and not policy["approvedForProduction"]
        and policy["fixedMargin"] < 0
        and r["series"] == doc["project"]["series"]
        and r["source"] == digest(src["impact"])
        and g["height"] == trial.height
        and g["angle"] == 120
        and not g["issues"]
        and g["chain"]["axisOk"]
        and h["held-20.step"] == f["held-20.step"]
        and h["clear-20.step"] == f["clear-20.step"]
        and g["small"] == digest(h["held-20.step"])
        and g["station"] == digest(h["held-32.step"])
        and document(f["profile.json"]) == geometry.seat.seat_script(120, trial.height),
        "采用条件、原件、工艺通知或量程限制不一致。",
    )
    return src, doc, form, f


def original_view(files, doc, *, display):
    g = doc["proof"]["report"]["geometry"]
    with fence.BUSY, TemporaryDirectory(prefix="cad-receipt-") as tmp:
        folder = Path(tmp)
        part = read(folder, "part.step", files["seat-32.step"])
        geometry.check(geometry.measure_seat(part, 32, 120, g["height"])["ok"])
        nodes = geometry.placed(read(folder, "in.step", files["held-32.step"]), g["bodies"])
        geometry.placed(geometry.translated(part, g["origin"]), {"seat": g["bodies"]["seat"]})
        goal = {
            k: v[:] for k, v in g["bodies"].items() if k not in ("bridge", "cap0", "cap1", "pad")
        }
        path = g["trail"]
        for k, y, z in [("shaft", path["draw"], path["out"]), ("end", path["release"], 0)]:
            for off in (0, 3):
                goal[k][off + 1] += y * g["side"]
                goal[k][off + 2] += z
        geometry.placed(read(folder, "out.step", files["clear-32.step"]), goal)
        return {k: geometry.mesh(body) for k, body in nodes.items()} if display else {}


def native(raw):
    with ZipFile(BytesIO(raw)) as z:
        return document(z.read("document.json"))


def read_package(raw, expected, *, full=False, display=False):
    try:
        src, doc, form, files = decode(raw, expected)
        if full:
            # Generate solely from verified drivers and packaged hardware. Never run imported commands.
            fresh, _, out = rebuild.compute(src, form.trial, export=True)
            require(
                encoded(fresh) == encoded(doc["proof"]), "按交接条件重算的装配或性能不同，未接收。"
            )
            require(
                native(files["seat-32.sc"]) == native(out["seat-32.sc"]),
                "支承源文件与采用高度不符。",
            )
        view = original_view(files, doc, display=display)
        return src, doc, form, view
    except Conflict:
        raise
    except BAD as exc:
        raise Conflict("工程包无法核实。请检查委托、改型记录和每层配套原件。") from exc


def summary(doc, sha, src):
    r = doc["proof"]["report"]
    c = doc["commission"]["record"]
    g = r["geometry"]
    return {
        "title": doc["project"]["title"],
        "series": r["series"],
        "sha256": sha,
        "operation": doc["save"]["operation"],
        "notice": r["trial"]["notice"],
        "meter": r["policy"]["reference"],
        "previousMargin": src["legacy"]["axisMargin"],
        "previousUm": src["legacy"]["rootUm"],
        "currentUm": g["chain"]["rootUm"],
        "revision": doc["revision"],
        "note": doc["save"]["note"],
        "height": g["height"],
        "bores": g["bores"],
        "originalAngle": next(v for v in src["source"]["states"] if v["diameter"] == 20)["angle"],
        "angle": g["angle"],
        "fixedMargin": r["policy"]["fixedMargin"],
        "axisMargin": g["chain"]["axisMargin"],
        "heights": g["chain"]["heights"],
        "target": c["request"]["facts"],
        "brief": c["request"]["brief"],
        "selection": next(x for x in c["study"]["plans"] if x["id"] == "exchange"),
        "duties": c["functions"],
        "parts": doc["project"]["briefs"],
        "instruction": r["policy"]["text"],
        "oldMargin": r["policy"]["original"]["axisMargin"],
        "needsReview": ["量测能力", "受力和刚度", "装配重复性", "完整拆装和联锁"],
        "production": False,
    }
