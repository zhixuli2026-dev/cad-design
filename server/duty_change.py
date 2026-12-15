"""Review two installed stops against the same new STEP and sign off their scope together."""

from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from . import duty_plan as plan
from . import duty_records as boards
from . import fence_plan as fence
from . import incoming, position_goal, precedent, shaft
from . import reach_policy as policy
from . import retainer_records as records
from . import workpiece_change as part
from .chain_plan import Input
from .changeover import browser_numbers
from .datum import Sha
from .engine import digest
from .projects import Conflict

FORMAT = "cad-design/M12-duty-change-1"


class Selection(Input):
    basis: Sha
    axis: Literal["X", "Y", "Z"]
    targets: tuple[Sha, Sha]


class Query(Input):
    base: policy.Ref
    sha256: Sha
    size: int = Field(strict=True, gt=0, le=incoming.MAX_BYTES)
    selection: Selection | None
    precedent: policy.Ref | None = Field(default=None, exclude_if=lambda v: v is None)
    goal: position_goal.Goal | None = Field(default=None, exclude_if=lambda v: v is None)


class Action(Input):
    prior: policy.Ref | None
    target: Sha
    end: Sha
    decision: Literal["keep", "nearest", "margin", "new", "defer", "goal"]
    reach: float | None = Field(strict=True, ge=4, le=20)
    amendment: policy.Amendment | None


class Adopt(Input):
    operation: UUID
    query: Query
    expected: Sha
    reason: str = Field(min_length=1, max_length=156)
    actions: tuple[Action, Action]

    @field_validator("reason")
    @classmethod
    def line(cls, text):
        if not text.isprintable():
            raise ValueError("请单行填写换件依据")
        return text


def current_board(db, ref):
    row = boards.fetch(db, ref.id)
    value = boards.unpack(row)
    if ref.seal != row["seal"] or boards.head(db, row["series"])["id"] != ref.id:
        raise Conflict("分工已有后续版本或依据已变，请从最新分工复核")
    return row, value


def current_station(db, link, task, *, lock=False):
    row = db.execute(
        "SELECT * FROM cad_retainer_records WHERE id=%s" + (" FOR UPDATE" if lock else ""),
        (UUID(link["id"]),),
    ).fetchone()
    value = records.unpack(row)
    boards.verify_link(row, value, link, task)
    if boards.current(db, row)["id"] != row["id"]:
        raise Conflict("关联工位已有新版，请先核实并调整原分工")
    return row, value


def read_inputs(projects, query, raw):
    if len(raw) != query.size or digest(raw) != query.sha256:
        raise Conflict("换件原文已变，请重新选择")
    with projects.connect() as db:
        _, base = current_board(db, query.base)
        note = precedent.discover(db, base, query.base)
        if query.precedent:
            if not query.goal or not query.selection:
                raise Conflict("先确认本次目标和两项新外圆，再参考原决定")
            precedent.require(note, query.precedent)
        tasks = base["proof"]["report"]["tasks"]
        for link, task in zip(base["links"], tasks, strict=True):
            if link:
                current_station(db, link, task)
    old_info = None
    items = []
    for link, task in zip(base["links"], tasks, strict=True):
        if not link:
            items.append(None)
            continue
        row, stored, save, original = records.material(projects, policy.Ref.model_validate(link))
        boards.verify_link(row, stored, link, task)
        if old_info is None:
            if raw == original:
                raise Conflict("选择的是原来件。只改分工请回到调整分工。")
            with records._reading:
                old_info = shaft.discover(original)
        if old_info["sha256"] != digest(original) or old_info["basis"] != task["report"]["basis"]:
            raise Conflict("两项工位的原件或装配依据不相同")
        records.recheck(stored, save, original)
        items.append((row, stored, save.job.request))
    with records._reading:
        new_info = shaft.discover(raw)
    if (
        new_info["diameter"] != old_info["diameter"]
        or abs(new_info["part"]["length"] - 72) > shaft.EPS
    ):
        raise Conflict("支承规格或总长改变，请协调定位和安装条件")
    if len([l for l in new_info["part"]["lands"] if l["diameter"] == new_info["diameter"]]) < 2:
        raise ValueError("新件不足两个同规格测量段，请先核对图样")
    pick = query.selection
    if pick:
        if pick.axis != new_info["part"]["axis"] or pick.basis != new_info["basis"]:
            raise Conflict("新版轴向或识别依据不符")
        if pick.targets[0] == pick.targets[1]:
            raise ValueError("两项不能选择同一外圆")
        for key in pick.targets:
            if shaft.selected(new_info["part"]["lands"], key)["diameter"] != new_info["diameter"]:
                raise Conflict("所选测量段不符合支承规格")
    return base, items, old_info, new_info, note


def brief(intent, targets):
    # Segment names change with geometry. Carry the order, explicit owners and work conditions.
    text = []
    for i, target in enumerate(targets):
        prefix = ("先", "再")[i] if intent["ordered"] else ""
        text.append(prefix + (intent["owners"][i] or "") + "测" + target["name"])
    if intent["route"] == "split":
        text.append("分工位")
    if intent["route"] == "relocate":
        text.append("同工位换位")
    limits = intent["limits"]
    if "diameter" in limits:
        text.append(f"Ø{limits['diameter']}")
    if "side" in limits:
        text.append("左端定位" if limits["side"] == "left" else "右端定位")
    if "access" in limits:
        text.append(
            {"left": "仅从左侧安装", "right": "仅从右侧安装", "none": "两侧禁装"}[limits["access"]]
        )
    if "drive" in limits:
        text.append("依次操作" if limits["drive"] == "separate" else "同时操作")
    for key, prefix in (("tool", "套筒Ø"), ("reach", "外伸")):
        if key in limits:
            text.append(prefix + f"{limits[key]:g}")
    result = "，".join(text)
    check = plan.interpret(result)
    if any(check[k] != intent[k] for k in ("ordered", "owners", "route", "limits")):
        raise Conflict("新编号下的委托有变化，请先复核")
    return result


def mapped(base, query, new, placements, *, display):
    original = base["proof"]["report"]
    pick = query.selection
    targets = [shaft.selected(new["part"]["lands"], k) for k in pick.targets]
    new_query = plan.Query(
        size=query.size,
        sha256=query.sha256,
        brief=brief(original["intent"], targets),
        picks=plan.Picks(
            basis=pick.basis, targets=pick.targets, side=None, installations=tuple(placements)
        ),
    )
    return plan.from_entry(new_query, new, plan.interpret(new_query.brief), display=display)


def measure_worst(receipt, budget, *, proposed=False):
    r = receipt["report"]
    if proposed and not r["proposal"]:
        return None
    current = r["proposal"]["at"] if proposed else r["current"]
    target = current["target"]
    if not target or not r["limits"]:
        return None
    limits = r["proposal"] if proposed else r["limits"]
    poses = [p for p in limits["extremes"] if not p["entry"]]
    if not poses:
        return None
    # Beam displacement and edge error share the sign of a physical extreme.
    # The approach pose only tests support and is not a reading.
    end = current["end"]
    readings = []
    for direction, pose in zip((0, -1, 1), poses, strict=True):
        errors = fence.deviations(end, budget, direction)
        moved = fence.moved([target], end, errors)[0]
        for i, ray in enumerate(current["rays"]):
            y = ray["origin"][1] + errors["beam"]
            lo, hi = [moved[s] + current["center"][1] for s in ("low", "high")]
            low = y - lo <= hi - y
            distance = fence.mm(min(y - lo, hi - y))
            if abs(distance - pose["edges"][i]) > shaft.EPS:
                raise Conflict("极限测线与边距复算不一致")
            readings.append(
                {
                    "index": i,
                    "ray": ray["code"],
                    "edge": "low" if low else "high",
                    "edgeY": fence.mm(lo if low else hi),
                    "rayY": fence.mm(y),
                    "hit": pose["hits"][i],
                    "distance": distance,
                    "direction": direction,
                    "reserve": shaft.RESERVE,
                    "nominal": fence.mm(ray["edgeMargin"]),
                }
            )
    return min(readings, key=lambda v: v["distance"])


def portion(view):
    return {k: view[k] for k in ("report", "fingerprint")}


def choices_for(info, old):
    return [
        {
            "land": l,
            "overlap": fence.mm(max(0, min(old["high"], l["high"]) - max(old["low"], l["low"]))),
        }
        for l in info["part"]["lands"]
        if l["diameter"] == info["diameter"]
    ]


def by_goal(query, slots, items, old, new, scenes, *, display):
    scope = position_goal.bind(query.goal, query.selection, slots)
    plan = position_goal.solve(scope, slots)
    if plan["status"] != "candidate":
        return position_goal.complete(plan, None, None)
    i = scope["index"]
    s = slots[i]
    _, stored, req = items[i]
    local = part.FileQuery.model_validate(s["check"]["report"]["query"])
    answer, _ = part.compare(local, stored, req, old, new, display=display, criterion=plan)
    s["byGoal"] = portion(answer)
    if display:
        scenes[i].update(goalStudy=answer["nextStudy"], goalStop=answer["proposedStop"])
    worst = measure_worst(answer, req.parent.request.budget, proposed=True)
    return position_goal.complete(plan, s["byGoal"], worst)


def validate_goal(form, r):
    q = form.query
    modes = [a.decision for a in form.actions]
    slots = r["slots"]
    if not q.goal:
        if "objective" in r or "goal" in modes or any("byGoal" in s for s in slots):
            raise Conflict("缺少定位余量委托")
        return
    scope = position_goal.bind(q.goal, q.selection, slots)
    i = scope["index"]
    plan = position_goal.solve(scope, slots)
    goal = r.get("objective") or {}
    s = slots[i]
    receipt = s.get("byGoal")
    if (
        modes[i] != "goal"
        or modes[1 - i] != "keep"
        or not receipt
        or "byGoal" in slots[1 - i]
        or plan["status"] != "candidate"
        or goal.get("status") != "ready"
        or position_goal.complete(plan, receipt, goal.get("worst")) != goal
    ):
        raise Conflict("请按定位余量方案和另一项原挡整体确认。要改变范围请先撤销委托")
    c = receipt["report"]
    baseline = s["check"]["report"]
    p = c["proposal"]
    if (
        part.signature(c) != receipt["fingerprint"]
        or c.get("criterion") != plan
        or any(
            c.get(k) != baseline.get(k)
            for k in (
                "query",
                "original",
                "current",
                "old",
                "new",
                "limits",
                "source",
                "axes",
                "setup",
                "control",
                "reach",
            )
        )
        or p["axes"] != c["axes"]
        or p["y"] != fence.position(s["end"], p["reach"])
        or p["slack"]
        != fence.mm(min(p["y"] - c["limits"]["window"][0], c["limits"]["window"][1] - p["y"]))
        or goal["worst"]["distance"]
        != fence.mm(min(d for pose in p["extremes"] if not pose["entry"] for d in pose["edges"]))
        or (c["outcome"] == "keep") != (p["reach"] == c["reach"])
    ):
        raise Conflict("定位余量方案的设计依据不匹配")


@shaft.record_session()
def assess(projects, query, raw, *, display=True):
    base, items, old, new, note = read_inputs(projects, query, raw)
    tasks = base["proof"]["report"]["tasks"]
    pick = query.selection
    placements = [
        plan.Installation(side=t["report"]["chosen"]["end"]["side"], reach=None, initialY=0)
        for t in tasks
    ]
    fresh = mapped(base, query, new, placements, display=display)[0] if pick else None
    slots = []
    scenes = []
    for i, (item, task) in enumerate(zip(items, tasks, strict=True)):
        prior = task["report"]
        options = choices_for(new, prior["target"])
        target = shaft.selected(new["part"]["lands"], pick.targets[i]) if pick else None
        end = next(p for p in new["part"]["planes"] if p["side"] == placements[i].side)
        old_ref = base["links"][i]
        slot = {
            "old": prior["target"],
            "prior": old_ref,
            "owner": base["form"]["duties"][i]["owner"],
            "end": end,
            "choices": options,
            "target": target,
            "overlap": next((x["overlap"] for x in options if x["land"] == target), None),
            "check": None,
            "near": None,
            "worst": None,
            "different": False,
            "independent": fresh["report"]["tasks"][i]["report"]["chosen"] if pick else None,
        }
        slots.append(slot)
        if not item:
            scenes.append(None)
            continue
        _, stored, req = item
        local = part.FileQuery(
            base=policy.Ref.model_validate(old_ref),
            sample="local",
            sha256=query.sha256,
            size=query.size,
            axis=pick.axis if pick else None,
            selection=part.Selection(basis=pick.basis, target=target["key"], end=end["key"])
            if pick
            else None,
        )
        answer, _ = part.compare(local, stored, req, old, new, display=display)
        slot["check"] = portion(answer)
        r = answer["report"]
        slot["worst"] = measure_worst(answer, req.parent.request.budget)
        alt = None
        if r["outcome"] == "rebuild":
            alt, _ = part.compare(
                local.model_copy(update={"strategy": "nearest"}),
                stored,
                req,
                old,
                new,
                display=display,
            )
            if alt["report"]["outcome"] == "rebuild":
                slot["near"] = portion(alt)
                slot["different"] = alt["report"]["proposal"]["reach"] != r["proposal"]["reach"]
        if display:
            scene = {
                k: answer[k] for k in ("oldStudy", "newStudy", "nextStudy", "stop", "proposedStop")
            }
            scene["nearStudy"] = alt["nextStudy"] if slot["near"] else None
            scene["nearStop"] = alt["proposedStop"] if slot["near"] else None
            if not scenes or not any(scenes):
                shared = {k: answer[k] for k in ("data", "result")}
            scenes.append(scene)
    note = precedent.screen(note, slots)
    basis = precedent.require(note, query.precedent) if query.precedent else None
    goal = by_goal(query, slots, items, old, new, scenes, display=display) if query.goal else None
    report = browser_numbers(
        {
            "format": FORMAT,
            **({"objective": goal} if goal else {}),
            **({"comparison": precedent.compare(basis, goal, slots)} if basis else {}),
            "query": query.model_dump(mode="json"),
            "source": old["sha256"],
            "basis": new["basis"],
            "oldAxis": old["part"]["axis"],
            "axis": new["part"]["axis"],
            "slots": slots,
        }
    )
    payload = {"report": report, "fingerprint": part.signature(report)}
    if display:
        payload.update(
            **shared,
            **({"precedent": note} if note else {}),
            oldPart=old,
            newPart=new,
            scenes=scenes,
            independent=fresh["scenes"] if pick else None,
        )
    return payload, (base, items, new)


def selected(slot, action):
    if (
        (action.prior.model_dump(mode="json") if action.prior else None) != slot["prior"]
        or action.target != slot["target"]["key"]
        or action.end != slot["end"]["key"]
    ):
        raise Conflict("提交的原工位、外圆或定位端与复核不一致")
    if not slot["overlap"]:
        raise Conflict("新旧测量段没有轴向重叠，请重选或独立设计")
    mode = action.decision
    change = slot["check"]
    if mode == "defer":
        if action.reach is not None or action.amendment:
            raise Conflict("暂缓的工位不能发起变更")
        return None
    if not change or not slot["owner"]:
        raise Conflict("待分配的测量段还没有原工位")
    if mode == "new":
        proposal = slot["independent"]
        if proposal["issues"] or action.amendment or action.reach != proposal["reach"]:
            raise Conflict("请核对独立新建设计的定位条件")
        if change["report"].get("control", {}).get("scope") == "hard":
            raise Conflict("原工位有项目硬点，不可通过独立新建改动原接口")
        return None
    if mode == "nearest":
        change = slot["near"]
        if not slot["different"]:
            raise Conflict("没有可独立选用的最小调整方案")
    if mode == "goal":
        change = slot.get("byGoal")
    reuse = mode == "keep" or (mode == "goal" and action.reach == slot["check"]["report"]["reach"])
    if not change or change["report"]["outcome"] != ("keep" if reuse else "rebuild"):
        raise Conflict("处理方式与工位可行性不符")
    r = change["report"]
    if action.reach != r["proposal"]["reach"]:
        raise Conflict("外伸与已选方案不符")
    if r.get("impact", {}).get("requiresChange"):
        step = action.amendment
        if (
            not step
            or str(step.rule) != r["control"]["updated"]
            or step.before != r["reach"]
            or step.after != action.reach
        ):
            raise Conflict("请逐项确认项目硬点的原值、新值及变更依据")
    elif action.amendment:
        raise Conflict("本项没有待确认的硬点变更")
    return change


def resolved(form, review):
    q = form.query
    r = review["report"]
    if (
        not q.selection
        or r["format"] != FORMAT
        or r["query"] != q.model_dump(mode="json")
        or r["basis"] != q.selection.basis
        or r["axis"] != q.selection.axis
        or review["fingerprint"] != form.expected
        or part.signature(r) != form.expected
    ):
        raise Conflict("复核结论已变，请重新确认新件和两项职责")
    validate_goal(form, r)
    precedent.validate(q, r)
    changes = [selected(s, a) for s, a in zip(r["slots"], form.actions, strict=True)]
    if all(a.decision == "defer" for a in form.actions):
        raise ValueError("至少落实一项。全部暂缓时请放弃本次试算")
    return changes


def validate_saved(value, form):
    archive = value["change"]
    request = Adopt.model_validate(archive["command"])
    review = archive["review"]
    changes = resolved(request, review)
    assert_form = (
        request.query.base == form.base
        and request.operation == form.operation
        and request.reason == form.reason
        and form.axis == request.query.selection.axis
        and form.query.sha256 == request.query.sha256
        and form.query.size == request.query.size
        and form.basis == request.query.selection.basis
        and form.query.picks
        and form.query.picks.targets == request.query.selection.targets
    )
    if not assert_form:
        raise Conflict("换件分工与原确认不一致")
    for duty, action, slot, change, task in zip(
        form.duties,
        request.actions,
        review["report"]["slots"],
        changes,
        value["proof"]["report"]["tasks"],
        strict=True,
    ):
        c = task["report"]["chosen"]
        if (
            duty.target != action.target
            or duty.end != action.end
            or duty.link
            or duty.owner != (None if action.decision == "defer" else slot["owner"])
            or (duty.owner and c["reach"] != action.reach)
            or (change and c["fixed"] != change["report"]["proposal"]["fixed"])
            or (action.decision == "new" and c["fixed"] != slot["independent"]["fixed"])
        ):
            raise Conflict("分工与换件方案对应关系已变")


def prepare(projects, raw, form, item, change, action, job):
    row, stored, req = item
    before = stored["save"]
    work = records.Save(
        operation=uuid4(),
        mode="append",
        base=action.prior,
        title=before["title"],
        reason=form.reason,
        todo=before["todo"],
        job=job,
        view=records.View(
            index=len(stored["report"]["path"]) - 1, mode=1, picked="shaft", reverse=False
        ),
    )
    if (
        not records.valid_change(change, work)
        or change["report"]["source"] != before["job"]["expected"]
        or job.request.setup != req.setup
        or job.request.parent.request.budget != req.parent.request.budget
        or job.request.parent.request.access != req.parent.request.access
    ):
        raise Conflict("原位复算与本次工位的姿态、预算或工具不匹配")
    control = policy.transition(stored, work, change, action.amendment)
    return boards.capture(
        projects, work, raw, row["series"], row["revision"] + 1, change=change, control=control
    )


def replay(db, row, command):
    saved = boards.unpack(row)
    if saved.get("change", {}).get("command") != command:
        raise Conflict("该编号已保存过另一项分工，请先查阅原版")
    return {"board": boards.describe(db, row), "replayed": True}


@shaft.record_session()
def adopt(projects, form, raw):
    q = form.query
    if not q.selection:
        raise ValueError("请先核对两个测量段和新轴向")
    if q.size != len(raw) or q.sha256 != digest(raw):
        raise Conflict("来件已变，请重新复核")
    command = form.model_dump(mode="json")
    with projects.connect() as db:
        found = boards.fetch(db, form.operation)
        if found:
            return replay(db, found, command)
    review, (base, items, new) = assess(projects, q, raw, display=False)
    slots = review["report"]["slots"]
    changes = resolved(form, review)
    placements = []
    assignments = []
    for action, slot, change in zip(form.actions, slots, changes, strict=True):
        placements.append(
            plan.Installation(
                side=slot["end"]["side"],
                reach=action.reach if change else None,
                initialY=change["report"]["original"]["center"][1] if change else 0,
            )
        )
        assignments.append(
            plan.Assignment(
                target=action.target,
                end=action.end,
                owner=slot["owner"] if action.decision != "defer" else None,
                link=None,
            )
        )
    proof, jobs = mapped(base, q, new, placements, display=False)
    accepted = plan.Accept(
        operation=form.operation,
        base=q.base,
        query=proof["report"]["query"],
        expected=proof["fingerprint"],
        axis=q.selection.axis,
        basis=q.selection.basis,
        title=base["form"]["title"],
        reason=form.reason,
        decision="partial" if any(not a.owner for a in assignments) else base["form"]["decision"],
        duties=tuple(assignments),
    )
    archive = {"command": command, "review": review}
    validate_saved({"proof": proof, "change": archive}, accepted)
    plan.confirm(accepted, proof, deferred=True)
    prepared = []
    for action, change, item, task, job in zip(
        form.actions, changes, items, proof["report"]["tasks"], jobs, strict=True
    ):
        if change:
            prepared.append(prepare(projects, raw, form, item, change, action, job))
        elif action.decision == "new":
            prepared.append(boards.prepare(projects, accepted, raw, task, job))
        else:
            prepared.append(None)
    with projects.connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(44129,1)")
        found = boards.fetch(db, form.operation)
        if found:
            return replay(db, found, command)
        row, prior = current_board(db, q.base)
        if q.precedent:
            basis = precedent.require(precedent.discover(db, prior, q.base, lock=True), q.precedent)
            if basis != review["report"]["comparison"]["basis"]:
                raise Conflict("采用期间原依据发生变化，需重新复核")
        for link, task in zip(prior["links"], prior["proof"]["report"]["tasks"], strict=True):
            if link:
                current_station(db, link, task, lock=True)
        links = [records.insert(db, *item)["record"]["ref"] if item else None for item in prepared]
        return boards.publish(
            db,
            accepted,
            row["series"],
            row["revision"] + 1,
            accepted.model_dump(mode="json"),
            proof,
            links,
            change=archive,
        )
