"""Verify every proposed mounting position in a bounded, read-only native process."""

from pathlib import Path

from .engine import digest, encoded
from .incoming_check import measure, require


def evaluate_offsets(job):
    plan = job["adjustment"]
    rows = []
    require(2 <= len(plan["moves"]) <= 8, "候选数量超出本轮试算范围")
    for move in plan["moves"]:
        source = {"pose": move["pose"], "station": job["station"], "seat": job["seat"]}
        _, report = measure(source, Path("part.step"), exact=True)
        # The comparison already has the new part mesh. Each proposal is a pure
        # assembly translation. Keep the original per-placement proof reproducible.
        report.pop("mesh")
        issues = []
        gaps = {}
        for name, check in report["installed"].items():
            if check["status"] != "separate":
                issues.append("site-" + name)
        for group, prefix in (("segments", "leg-"), ("samples", "sample-")):
            for index, check in enumerate(report[group]):
                key = prefix + str(index)
                gap = check.pop("exactGap")
                gaps[key] = gap
                if check["status"] != "separate" or gap < plan["target"]:
                    issues.append(key)
        # The limiting path segment controls the continuous minimum. The static
        # samples are additional vetoes, never substitutes for this measurement.
        leg = min(range(len(report["segments"])), key=lambda i: gaps["leg-" + str(i)])
        limit = "leg-" + str(leg)
        rows.append(
            {
                **move,
                "report": report,
                "proof": digest(encoded(report)),
                "minimum": gaps[limit],
                "gaps": gaps,
                "limit": limit,
                "issues": issues,
                "eligible": not issues,
            }
        )
    return {"basis": digest(encoded(job)), "options": rows}
