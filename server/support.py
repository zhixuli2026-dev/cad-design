"""One assembly datum and two exclusive configurations in the same accepted revision."""

from __future__ import annotations

import re
from threading import Lock

from psycopg.types.json import Jsonb

from . import axial, brief, dialogue, incoming, stop, tasks
from .boundary import HASHES, LEGACY, assess, difference, evidence, read_release, release
from .engine import digest, encoded
from .projects import Conflict, Projects
from .route import adopted, plan, recipe
from .seat import build_seat
from .seat_check import ORIGIN
from .section import BASE, analyze, drivers, limits

PROJECT = "support"
initializing = Lock()


def interpret(instruction, dev, locked):
    """A constrained local language. No geometry or model output enters these commands."""
    text = re.sub(r"[，。？！、,!?\s]", "", instruction).lower()
    match = re.fullmatch(
        r"(?:工艺部门把)?(?:装入后的)?(?:工艺|交线|装入)?偏差(?:改为|改到|为|到)?±?(0\.\d{1,3})(?:mm|毫米)?(?:先|只)?(?:查|检查|看|分析)(?:哪里受影响|影响范围|影响|一下)(?:别改模型|不要改模型|不改模型)?",
        text,
    )
    if match:
        return "check", float(match[1]), locked
    if text in {
        "只查影响",
        "先查影响",
        "检查影响",
        "查一下影响",
        "查看影响范围",
        "先查哪里受影响别改模型",
    }:
        return "check", dev, locked
    if text in {"锁定共角先查影响", "锁定共角查影响", "保持共角先查影响"}:
        return "check", dev, True
    if text in {"允许分角先查影响", "允许分角查影响"}:
        return "check", dev, False
    if text in {"试改支承座", "试算换型方案", "生成候选", "按建议试改", "试改受影响的支承座"}:
        return "preview", dev, locked
    if text in {"只改大件", "只试改大件", "只试改大件到120°", "仅改大件到120°", "只改大件到120°"}:
        return "large120" if "120" in text else "large", dev, locked
    raise ValueError(
        "未识别范围。可说「偏差改为 ±0.032 mm，先查影响」或「按建议试改」。安装面、工件与检测头受保护。"
    )


def confirmed(spec, dev, locked):
    if set(spec) != set(BASE) or locked and spec["20"]["angle"] != spec["32"]["angle"]:
        raise ValueError("已锁定共角，不能采用不同夹角")
    rows = {k: limits(int(k), s["angle"], s["height"], dev) for k, s in spec.items()}
    for k, row in rows.items():
        if not row["ok"]:
            raise ValueError(f"Ø{k} {row['reason']}，不能采用。请检查交线高和夹角")
    return rows


def retire_stop(manifest):
    manifest.pop("brief", None)
    if previous := manifest.pop("stop", None):
        manifest["priorStop"] = previous["spec"]
    return manifest


def retire_axial(manifest):
    retire_stop(manifest)
    if previous := manifest.pop("axial", None):
        manifest["priorAxial"] = previous["inputs"]
    return manifest


def retire_route(manifest):
    retire_axial(manifest)
    if old := manifest.pop("route", None):
        manifest["priorRoute"] = old
    return manifest


class Supports(Projects):
    def ensure(self):
        with initializing:
            with self.connect() as db:
                if db.execute("SELECT head FROM cad_projects WHERE id=%s", (PROJECT,)).fetchone():
                    return
            parts = {k: self.store.save(PROJECT, build_seat(int(k), **s)) for k, s in BASE.items()}
            manifest = {
                "parts": parts,
                "dev": 0.030,
                "locked": False,
                "spec": BASE,
                "boundary": release("A"),
            }
            self._load_revision(PROJECT, manifest)
            with self.connect() as db:
                if db.execute(
                    "INSERT INTO cad_projects VALUES (%s,1) ON CONFLICT DO NOTHING RETURNING head",
                    (PROJECT,),
                ).fetchone():
                    db.execute(
                        """INSERT INTO cad_revisions (project,revision,label,manifest,thicknesses)
                                  VALUES (%s,1,%s,%s,%s)""",
                        (PROJECT, "初始共角 110°", Jsonb(manifest), Jsonb({})),
                    )

    @staticmethod
    def _thicknesses(parts):
        # This revision has no bracket dimensions. Drivers live in manifest.spec.
        return {}

    def _load_revision(self, project, manifest):
        if project != PROJECT or set(manifest["parts"]) != set(BASE):
            raise Conflict("换型配置不完整")
        rows = confirmed(manifest["spec"], manifest["dev"], manifest["locked"])
        instances = {}
        for k, data in manifest["parts"].items():
            part = self.store.load(project, data)
            r = part["report"]
            if (
                r["diameter"] != int(k)
                or r["height"] != rows[k]["height"]
                or r["angle"] != rows[k]["angle"]
                or tuple(r["translation"]) != ORIGIN
            ):
                raise Conflict("实测面与本次修订要求不一致，请复核")
            instances[k] = {**part, "translation": ORIGIN}
        pin = manifest.get("boundary", LEGACY)
        items = {
            k: {
                "id": p["id"],
                "step": self.store.get(project, manifest["parts"][k], "design.step"),
                "shaftZ": p["report"]["study"]["shaftZ"],
            }
            for k, p in instances.items()
        }
        boundary = assess(pin, read_release(pin), items)
        scope = (boundary, items["32"], rows["32"]["angle"], manifest["dev"], manifest["locked"])
        active = adopted(manifest.get("route"), *scope)
        chain = axial.recover(manifest.get("axial"), active)
        former = manifest.get("priorRoute")
        review = None
        if former and pin["revision"] == "B":
            review = plan(*scope, former["clearance"], former["lift"], former["offset"])
        # The original component report is immutable. Expose only the live head
        # study in the assembly response, never the historic V0.2 box clearances.
        for k, part in instances.items():
            study = part["report"]["study"]
            study["envelopes"].pop("head", None)
            for entry in (*study["samples"], *study["changeover"]):
                entry.pop("head", None)
            part["report"]["checks"].pop("head", None)
        concept = stop.recover(manifest.get("stop"), active, chain, items)
        return {
            "brief": brief.recover(manifest.get("brief"), scope, items, active, chain, concept),
            "stop": concept,
            "priorStop": manifest.get("priorStop"),
            "axial": chain,
            "priorAxial": manifest.get("priorAxial"),
            "route": active,
            "routeReview": review,
            "routeRetired": bool(former),
            "boundary": boundary,
            "instances": instances,
            "dev": manifest["dev"],
            "locked": manifest["locked"],
            "rows": rows,
        }

    def current(self):
        self.ensure()
        with self.connect() as db:
            rev = db.execute("SELECT head FROM cad_projects WHERE id=%s", (PROJECT,)).fetchone()[
                "head"
            ]
            manifest = self._revision(db, PROJECT, rev)
            history = db.execute(
                """SELECT revision,label,created_at FROM cad_revisions
             WHERE project=%s AND revision<=%s ORDER BY revision DESC""",
                (PROJECT, rev),
            ).fetchall()
        return dict(
            revision=rev,
            history=history,
            catalog=[release(r) for r in HASHES],
            axialExamples={k: axial.example(k) for k in ("center", "end")},
            **self._load_revision(PROJECT, manifest),
        )

    def task_list(self):
        self.ensure()
        with self.connect() as db:
            head = db.execute(
                "SELECT head FROM cad_projects WHERE id=%s FOR SHARE", (PROJECT,)
            ).fetchone()["head"]
            return tasks.list_tasks(db, PROJECT, head, self._revision(db, PROJECT, head))

    @staticmethod
    def _candidate(db, project, base, client, epoch, candidate):
        row = Projects._candidate(db, project, base, client, epoch, candidate)
        task = row["manifest"].get("brief", {}).get("task")
        tasks.require_latest(db, project, base, task)
        return row

    def _brief_scope(self, req, ref):
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            tasks.require_latest(db, PROJECT, req.base, ref)
            current = self._revision(db, PROJECT, req.base)
        state = self._load_revision(PROJECT, current)
        items = {
            k: {
                "step": self.store.get(PROJECT, current["parts"][k], "design.step"),
                "shaftZ": p["report"]["study"]["shaftZ"],
            }
            for k, p in state["instances"].items()
        }
        scope = (
            state["boundary"],
            items["32"],
            state["rows"]["32"]["angle"],
            state["dev"],
            state["locked"],
        )
        return current, state, items, scope

    def discuss(self, req):
        """Read and recompute only. Writes stay behind keep_task and commit."""
        ref = req.task.model_dump(mode="json")
        _, state, items, scope = self._brief_scope(req, ref)
        cond = brief.validate(req.conditions.model_dump())
        changes = req.changes.model_dump() if req.changes else None

        def solve():
            return brief.compare(scope, items, brief.context(state, req.base, cond, changes))

        original = solve()
        baseline = brief.summary(original)
        if tasks.proof(baseline, ref) != req.proof:
            raise Conflict("当前试算与追问依据不同，请重新比较方案")
        reply = dialogue.interpret(req, original)
        if "delta" in reply:
            if "maximum" in reply:
                cond = {**cond, "maximum": reply["maximum"]}
            else:
                changes = reply["patch"]
            try:
                updated = solve()
            except ValueError as e:
                reply = dialogue.clarify(str(e))
            else:
                summary = brief.summary(updated)
                selected = dialogue.focus(updated)
                message, details = dialogue.explain(updated, selected)
                reply = dialogue.response(
                    message,
                    *details,
                    kind="trial",
                    delta=reply["delta"],
                    carried=dialogue.locks(cond) + "。其余条件沿用。",
                    focus=selected["id"],
                    trial={
                        "base": req.base,
                        "proof": tasks.proof(summary, ref),
                        "task": ref,
                        "synced": tasks.matches(summary, ref),
                        "result": updated,
                    },
                )
        if reply["kind"] == "trial":
            reply["probe"] = dialogue.within_limit(scope, updated, selected)
        elif reply.pop("explain", False):
            chosen = next(r for r in original["rows"] if r["id"] == req.choice)
            reply["probe"] = dialogue.within_limit(scope, original, chosen)
            if chosen["ok"] and not tasks.matches(baseline, ref):
                reply["details"].append("条件有改动。请先保存任务新版，再确认是否采用。")
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            tasks.require_latest(db, PROJECT, req.base, ref)
        return {**reply, "epoch": req.epoch, "base": req.base, "task": ref, "proof": req.proof}

    def keep_task(self, req):
        with self.connect() as db:
            replay = tasks.replay(db, PROJECT, req)
        if replay:
            return {**replay, "proof": tasks.bind(replay["calculation"], replay["ref"])}
        return self.compare_brief(req)

    def compare_brief(self, req):
        ref = req.task.model_dump(mode="json") if req.task else None
        instruction = getattr(req, "instruction", None)
        if (instruction is None) == (req.conditions is None):
            raise ValueError("请提交一条完整委托或一组已核对条件")
        if instruction is not None and req.action != "check":
            raise ValueError("自然语言只允许试算，采用前请核对条件")
        cond = (
            brief.interpret(instruction)
            if instruction is not None
            else brief.validate(req.conditions.model_dump())
        )
        current, state, items, scope = self._brief_scope(req, ref)
        changes = req.changes.model_dump() if req.changes else None
        report = brief.compare(scope, items, brief.context(state, req.base, cond, changes))
        summary = brief.summary(report)
        proof = tasks.proof(summary, ref)
        if req.action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
                tasks.require_latest(db, PROJECT, req.base, ref)
            return {
                "proof": proof,
                "base": req.base,
                "result": report,
                **({"task": ref, "synced": tasks.matches(summary, ref)} if ref else {}),
            }
        if req.proof != proof:
            raise Conflict("联合方案或采用版已变化，请在当前工位重新比较")
        if req.action == "keep":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
                saved = tasks.append(db, PROJECT, req, summary, ref)
            return {**saved, "proof": tasks.bind(saved["calculation"], saved["ref"])}
        if not req.concept_only:
            raise ValueError("请确认当前选择只作为联合预案")
        record = brief.decision(report, req.choice, ref)
        row = next(r for r in report["rows"] if r["id"] == req.choice)
        path = recipe(row["route"])
        chain = axial.stored(row["chain"])
        concept = stop.stored(row["stop"])
        if (
            current.get("route") == path
            and current.get("axial") == chain
            and current.get("stop") == concept
        ):
            raise ValueError("当前工程已经采用这组动作和条件")
        revised = {**current, "route": path, "axial": chain, "stop": concept, "brief": record}
        for k in ("priorStop", "priorAxial", "priorRoute"):
            revised.pop(k, None)
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            self._claim(db, PROJECT, req.client, req.epoch)
        label = (
            ref["title"] + " · " if ref else ""
        ) + f"Ø32 联合预案 · 让位 {path['offset']:g} · 退销 {row['stroke']:g} mm"
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return {"candidate": candidate, "epoch": req.epoch, "base": req.base, "label": label}

    def design_stop(self, req):
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            current = self._revision(db, PROJECT, req.base)
        state = self._load_revision(PROJECT, current)
        items = {
            k: {
                "step": self.store.get(PROJECT, current["parts"][k], "design.step"),
                "shaftZ": p["report"]["study"]["shaftZ"],
            }
            for k, p in state["instances"].items()
        }
        result = stop.evaluate(state["route"], state["axial"], items, req.inputs.model_dump())
        proof = digest(encoded([req.base, stop.evidence(result)]))
        if req.action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
            return {"base": req.base, "proof": proof, "result": result}
        if req.proof != proof:
            raise Conflict("止挡参数或工位已变化，请重查")
        if not result["ok"] or not req.concept_only:
            raise ValueError("仅允许采用已核对的止挡预案，须确认安装和驱动仍待验证")
        save = stop.stored(result)
        if current.get("stop") == save:
            raise ValueError("止挡预案已采用")
        revised = {**current, "stop": save}
        revised.pop("brief", None)
        revised.pop("priorStop", None)
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            self._claim(db, PROJECT, req.client, req.epoch)
        s = save["spec"]
        label = f"止挡预案 · Ø{s['diameter']:g} · 退 {s['stroke']:g} mm"
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return {"candidate": candidate, "epoch": req.epoch, "base": req.base, "label": label}

    def check_axial(self, req):
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            current = self._revision(db, PROJECT, req.base)
        state = self._load_revision(PROJECT, current)
        route = state["route"]
        result = axial.evaluate(route, req.inputs.model_dump())
        prior = state["axial"]["inputs"] if state["axial"] else state["priorAxial"]
        for row in result["inputs"]["links"]:
            if row["source"] == "project" and (not prior or row not in prior["links"]):
                raise ValueError("请在联合试算中按版本修订项目条件，或明确标为手改")
        proof = digest(encoded([req.base, result]))
        if req.action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
            return {"base": req.base, "proof": proof, "result": result}
        if proof != req.proof:
            raise Conflict("尺寸链依据或工位已变，请重新只查")
        if not result["ok"]:
            raise ValueError("轴向输入不完整或最小间隙不足，不能采用")
        save = axial.stored(result)
        if current.get("axial") == save:
            raise ValueError("已采用相同的尺寸链")
        revised = retire_stop({**current, "axial": save})
        revised.pop("priorAxial", None)
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            self._claim(db, PROJECT, req.client, req.epoch)
        datum = "中心" if req.inputs.datum == "center" else "+Y 端面"
        label = f"Ø32 轴向尺寸链 · {datum}定位 · 最小 {result['minimum']:g} mm"
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return {"candidate": candidate, "epoch": req.epoch, "base": req.base, "label": label}

    def compare_route(self, req):
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            current = self._revision(db, PROJECT, req.base)
        state = self._load_revision(PROJECT, current)
        part = state["instances"]["32"]
        item = {
            "step": self.store.get(PROJECT, current["parts"]["32"], "design.step"),
            "shaftZ": part["report"]["study"]["shaftZ"],
        }
        result = plan(
            state["boundary"],
            item,
            part["report"]["angle"],
            current["dev"],
            current["locked"],
            req.clearance,
            req.lift,
            req.offset,
        )
        proof = digest(encoded([req.base, result]))
        if req.action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
            return {
                "base": req.base,
                "before": state["boundary"]["basis"],
                "proof": proof,
                "result": result,
            }
        if req.proof != proof:
            raise Conflict("路径或基线已变化，请重新复核")
        if not result["detour"]["ok"]:
            raise ValueError("这条路径未达到净空要求，不能采用")
        choice = recipe(result)
        if current.get("route") == choice:
            raise ValueError("当前工位已采用这条路径")
        revised = retire_axial({**current, "route": choice})
        revised.pop("priorRoute", None)
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            self._claim(db, PROJECT, req.client, req.epoch)
        label = (
            f"Ø32 绕让 · 抬 {choice['lift']:g} / 退 {choice['offset']:g} mm"
            f" · 净空目标 {choice['clearance']:g} mm"
        )
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return {"candidate": candidate, "epoch": req.epoch, "base": req.base, "label": label}

    def inspect_incoming(self, placement, raw):
        report, _ = self.incoming_at(placement, raw, historical=False)
        return report

    def incoming_resources(self, base, *, historical):
        with self.connect() as db:
            if not historical:
                self._head(db, PROJECT, base)
            manifest = self._revision(db, PROJECT, base)
        state = self._load_revision(PROJECT, manifest)
        active = state["route"]
        station = {
            "diameter": 32,
            "shaftZ": state["instances"]["32"]["report"]["study"]["shaftZ"],
            "original": state["boundary"]["pin"]["revision"],
            "adopted": active is not None,
            "points": active["detour"]["points"] if active else [[0, 0], [0, 64]],
            "target": active["clearance"] if active else None,
            "stop": state["stop"]["spec"] if state["stop"] else None,
        }
        seat = self.store.get(PROJECT, manifest["parts"]["32"], "design.step")
        return (
            seat,
            station,
            {
                "revision": base,
                "boundary": state["boundary"],
                "instances": {"32": state["instances"]["32"]},
                "stop": state["stop"],
            },
        )

    def incoming_at(self, placement, raw, *, historical):
        seat, station, state = self.incoming_resources(placement.base, historical=historical)
        report = incoming.inspect_part(placement, raw, seat, station)
        if not historical:
            with self.connect() as db:
                self._head(db, PROJECT, placement.base)
        return report, state

    def compare_boundary(self, req):
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            current = self._revision(db, PROJECT, req.base)
        target = release(req.revision)
        if req.sha256 != target["sha256"]:
            raise Conflict("指定的检测头与登记原件不同，请刷新发布记录")
        if current.get("boundary") == target:
            raise ValueError("该检测头已经采用")
        previous = self._load_revision(PROJECT, current)["boundary"]
        revised = retire_route({**current, "boundary": target})
        result = self._load_revision(PROJECT, revised)["boundary"]
        old = previous["pin"]
        delta = difference(
            old["revision"], target["revision"], read_release(old), read_release(target)
        )
        proof = digest(encoded([req.base, evidence(previous), evidence(result), delta]))
        if req.action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
            return {
                "base": req.base,
                "proof": proof,
                "before": previous["basis"],
                "delta": delta,
                "boundary": result,
            }
        if req.proof != proof:
            raise Conflict("检测头或支承座依据已改变，请重新检查")
        if result["blocked"] and not req.accept_blocked:
            raise ValueError("存在干涉或接触，需明确保留为受阻边界，不能放行装卸")
        revised["headReview"] = {
            "from": old,
            "delta": delta,
            "base": req.base,
            "proof": proof,
            "checked": result["basis"],
            "blocked": result["blocked"],
        }
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            self._claim(db, PROJECT, req.client, req.epoch)
        label = f"检测头 {req.revision} · " + (
            "装卸受阻" if result["blocked"] else "离散位姿已复核"
        )
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return {"candidate": candidate, "epoch": req.epoch, "base": req.base, "label": label}

    def evaluate(self, req):
        dev, locked = req.dev, req.locked
        if req.instruction is not None:
            action, dev, locked = interpret(req.instruction, dev, locked)
        else:
            action = req.action
        if action not in ("check", "preview", "manual", "large", "large120"):
            raise ValueError("请选择只查、试改或手改")
        if (action == "manual") != (req.manual is not None) or (
            req.action and req.instruction is not None
        ):
            raise ValueError("每次只能提交一项委托")
        if round(dev, 3) != dev:
            raise ValueError("偏差精度为 0.001 mm")
        with self.connect() as db:
            self._head(db, PROJECT, req.base)
            manifest = self._revision(db, PROJECT, req.base)
            if action != "check":
                self._claim(db, PROJECT, req.client, req.epoch)
        self._load_revision(PROJECT, manifest)
        spec = manifest["spec"]
        study = analyze(spec, dev, locked)
        if action == "check":
            with self.connect() as db:
                self._head(db, PROJECT, req.base)
            return {"action": "check", "base": req.base, "analysis": study}
        if action == "manual":
            k = str(req.manual.diameter)
            target = {**spec, k: {"height": req.manual.height, "angle": req.manual.angle}}
        else:
            if not study["proposal"]:
                raise ValueError("四个夹角中没有满足当前条件的组合。请复核工艺能力或调整设计条件")
            target = drivers(study["proposal"])
            if action.startswith("large") and (
                target["20"] != spec["20"]
                or (action == "large120" and target["32"]["angle"] != 120)
            ):
                raise ValueError("所提方案与指定范围不一致，未生成候选")
        confirmed(target, dev, locked)
        changed = [k for k in spec if target[k] != spec[k]]
        if not changed and dev == manifest["dev"] and locked == manifest["locked"]:
            raise ValueError("当前版本已符合这项委托，无需重复采用")
        parts = manifest["parts"].copy()
        for k in changed:
            parts[k] = self.store.save(PROJECT, build_seat(int(k), **target[k]))
        revised = retire_route(
            {**manifest, "parts": parts, "dev": dev, "locked": locked, "spec": target}
        )
        loaded = self._load_revision(PROJECT, revised)
        scope = "、".join(f"Ø{k} {target[k]['angle']}°" for k in changed) or "仅更新条件"
        label = f"{scope} · ±{dev:.3f} mm" + (" · 锁定共角" if locked else "")
        candidate = self._save_preview(PROJECT, req.base, req.client, req.epoch, label, revised)
        return dict(
            action="preview",
            candidate=candidate,
            base=req.base,
            epoch=req.epoch,
            label=label,
            analysis=study,
            changed=changed,
            **loaded,
        )

    def export(self, revision):
        from .support_delivery import package

        with self.connect() as db:
            versions = {
                "baseline": self._revision(db, PROJECT, 1),
                "current": self._revision(db, PROJECT, revision),
            }
        states = {stage: self._load_revision(PROJECT, v) for stage, v in versions.items()}
        return package(self.store, revision, versions, states)
