"""Revisions to signed end-datum tolerances. All comparisons use the same station frame."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import axial
from .route import plan


class SignedTerm(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    key: Literal["edge", "travel", "locate"]
    gain: float


class Replacement(SignedTerm):
    low: float
    high: float
    owner: str = Field(min_length=1, max_length=24)
    reference: str = Field(min_length=1, max_length=56)

    @field_validator("owner", "reference")
    @classmethod
    def label(cls, value):
        return axial.identifier(value)


class Withdrawal(SignedTerm):
    withdraw: Literal[True]

    @field_validator("withdraw", mode="before")
    @classmethod
    def explicit(cls, value):
        if value is not True:
            raise ValueError("撤回操作须明确")
        return value


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    datum: Literal["end"]
    direction: Literal["+Y"]
    links: list[Replacement | Withdrawal] = Field(min_length=1, max_length=3)


def apply(initial, raw):
    """Keep untouched terms including their sources. A withdrawal restores unknown status."""
    patch = Changes.model_validate(raw).model_dump()
    seed = axial.inputs(initial)
    if seed["datum"] != "end":
        raise ValueError("中心定位不能作为端面偏差改版的依据")
    by_key = {row["key"]: row for row in seed["links"]}
    touched = set()
    for row in patch["links"]:
        key = row["key"]
        if key in touched or row["gain"] != axial.GAINS[key]:
            raise ValueError("端面环重复或方向错误，请按总装 +Y 核对")
        touched.add(key)
        prior = by_key.get(key)
        if row.get("withdraw"):
            if not prior:
                raise ValueError("尚未给出该项条件，无需撤回")
            del by_key[key]
        else:
            if prior and all(row[k] == prior.get(k) for k in ("owner", "reference")):
                raise ValueError("已有同一责任方和依据。请用新的版本或会议编号记录修订")
            by_key[key] = {**row, "source": "project"}
    updated = axial.inputs({**seed, "links": list(by_key.values())})
    return updated, patch


def amend(ctx, raw, target):
    updated, changes = apply(ctx["inputs"], raw)
    return {
        **ctx,
        "source": "revised",
        "inputs": updated,
        "amendment": {
            "from": ctx["source"],
            "initial": ctx["inputs"],
            "oldTarget": target,
            "changes": changes,
        },
    }


def contacts(ctx):
    owners = dict(axial.OWNERS)
    for row in ctx.get("amendment", {}).get("initial", {}).get("links", []):
        if "owner" in row:
            owners[row["key"]] = row["owner"]
    return owners


def impact(scope, ctx):
    """Compare the exact adopted movement even when the requested new locks differ."""
    change = ctx["amendment"]
    source = change["from"]
    old = ctx["previous"]
    seed = axial.inputs(change["initial"])
    adopted = ctx["previousDatum"] == "end"
    expected = "adopted" if adopted else "sample" if ctx["requirements"]["sample"] else "unknown"
    values, patch = apply(seed, change["changes"])
    if (
        values != ctx["inputs"]
        or patch != change["changes"]
        or source != expected
        or (source == "sample" and seed != axial.example("end"))
        or (source == "adopted" and (not old or ctx["requirements"]["sample"]))
        or (source == "unknown" and seed["links"])
    ):
        raise ValueError("端面修订与原始条件不一致")
    owners = contacts(ctx)
    missing = [
        {"key": k, "owner": owners[k]}
        for k in axial.terms("end")
        if not any(row["key"] == k for row in values["links"])
    ]
    review = {"missing": missing, "original": None}
    if not adopted:
        return review
    original = plan(*scope, change["oldTarget"], old["lift"], old["offset"])
    before = axial.evaluate(original, seed)
    if not before["ok"]:
        raise ValueError("原端面依据与已采用动作不符")
    after = axial.evaluate(original, values)
    remaining = round(
        after["remaining"] + original["clearance"] - ctx["requirements"]["clearance"], 6
    )
    review["original"] = {
        "offset": old["offset"],
        "travel": original["detour"]["length"],
        "target": before["target"],
        "before": before["worst"],
        "after": after.get("worst"),
        "difference": None if missing else round(after["minimum"] - before["minimum"], 6),
        "remaining": remaining,
        "status": "unknown"
        if missing
        else "short"
        if remaining < 0
        else "limit"
        if remaining == 0
        else "pass",
    }
    return review
