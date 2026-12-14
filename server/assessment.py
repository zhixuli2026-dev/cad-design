"""Read-only M12 review. Re-evaluate the two sections and pin prior OCCT results to one basis."""

import json
from pathlib import Path

from pydantic import Field

from . import chain_plan, practice, reviews, section
from .engine import VERSION, digest, encoded
from .projects import Conflict

ROOT = Path(__file__).with_name("studies")
FORMAT = "cad-design/station-review-1"
# Fixed application fixtures, never supplied by the browser. These are integrity
# pins, not signatures or evidence of acceptance by an engineer.
REFERENCES = {
    22: "f90f04163325e4307527c2c622e2efa65bc495ea484b1689373ad97866a8cd90",
    21: "e38211f74f13865a25ad6d57e9be8e2c1cf890e5f4cb455b1c43fc18cb804522",
}
BASIS = "blueprint24/M12-1"


class Read(chain_plan.Input):
    source: str = Field(pattern=reviews.HEX)
    ticket: str | None = Field(default=None, min_length=1, max_length=8192)


def history(task, row, values):
    pitch = int(row["pitch"])
    try:
        data = (ROOT / f"M12-{pitch}.json").read_bytes()
    except OSError:
        return {"state": "missing"}
    if digest(data) != REFERENCES[pitch]:
        return {"state": "changed"}
    report = json.loads(data)
    receipt = report.pop("receipt")
    proof = report["proof"]
    chain = report["chain"]
    origins = [p["origin"] for p in proof["positions"]]
    if not (
        digest(encoded(report)) == receipt
        and report["format"] == practice.FORMAT
        and report["version"] == VERSION
        and report["source"] == practice.SOURCE
        and report["mode"] == "light"
        and report["instruction"] == practice.INTENTS["light"]
        and report["choice"] == row
        and report["layout"] == practice.option(task, pitch, 13)
        and report["values"] == values
        and report["state"] == "pass"
        and not report["failed"]
        and not report["unproven"]
        and report["saved"] == row["saved"]
        and origins == [[row["axis"], y, 20] for y in (-pitch / 2, pitch / 2)]
        and practice.complete(chain, parent=True)
        and practice.complete(proof, parent=False)
        and all(v["safe"] for p in (chain, proof) for v in p["certificates"].values())
        and all(r["status"] == "pass" for c in chain["cases"] for r in c["rays"])
        and all(r["status"] == "clear" for r in proof["rays"])
        and all(
            p["floor"]["status"] == "separate" and p["floor"]["exactGap"] >= 0.5
            for p in proof["positions"]
        )
    ):
        return {"state": "stale"}
    rays = {}
    for i, ray in enumerate(task["rays"]):
        source = ray["source"]
        worst = min(chain["cases"], key=lambda c: c["rays"][i]["margin"])
        hit = worst["rays"][i]
        rays[ray["code"]] = {
            "condition": worst["name"],
            "distance": hit["distance"],
            "margin": hit["margin"],
            "source": source["source"],
        }
    return {
        "state": "reference",
        "receipt": receipt,
        "sha256": REFERENCES[pitch],
        "contact": proof["contact"],
        "protected": proof["protected"],
        "volume": proof["plateVolume"],
        "room": min(p["floor"]["exactGap"] for p in proof["positions"]),
        "origins": origins,
        "rays": rays,
        "pending": report["pending"],
    }


def sections(microns):
    # These are separate studies. The process change does not regenerate the M12 seat.
    review = section.analyze(section.BASE, microns / 1000, False)
    return {k: review[k] for k in ("current", "affected", "common", "proposal")}


def record(board, pitch, microns):
    chosen = board["variants"][pitch]
    current = board["sections"][microns]["current"]
    # No meshes, execution fields or permissions. Recompute every field on restore.
    data = {
        "format": FORMAT,
        "basis": BASIS,
        "source": board["source"],
        "station": "A",
        "pitch": pitch,
        "driver": 13,
        "microns": microns,
        "geometryDiameter": 32,
        "sectionOnly": [20, 32],
        "marginsMicrons": {d: round(s["margin"] * 1000, 6) for d, s in current.items()},
        "preview": board["preview"],
        "layout": chosen["choice"]["digest"],
        "history": chosen["history"]["receipt"],
        "compared": {str(p): v["history"]["sha256"] for p, v in board["variants"].items()},
    }
    return encoded({**data, "checksum": digest(encoded(data))}).decode()


def read(req):
    task, _ = practice.load(req.source)
    values = practice.stack(task)["proposal"]
    plan = practice.propose(
        practice.Ask(source=req.source, instruction=practice.INTENTS["light"]), task
    )
    variants = {}
    for pitch in REFERENCES:
        row = next(r for r in plan["rows"] if r["pitch"] == pitch and r["driver"] == 13)
        variants[pitch] = {"choice": row, "history": history(task, row, values)}
    board = {
        "basis": BASIS,
        "source": req.source,
        "preview": plan["preview"],
        "variants": variants,
        "sections": {m: sections(m) for m in (30, 32)},
        "initial": None,
        "tickets": {},
    }
    if all(v["history"]["state"] == "reference" for v in variants.values()):
        for pitch in variants:
            for microns in board["sections"]:
                ticket = record(board, pitch, microns)
                board["tickets"][f"{pitch}-{microns}"] = ticket
                if req.ticket == ticket:
                    board["initial"] = {"pitch": pitch, "microns": microns}
    if req.ticket is not None and board["initial"] is None:
        raise Conflict("交接条件、原始记录或版本不一致。请重新选择未改动的工位评审记录。")
    return board
