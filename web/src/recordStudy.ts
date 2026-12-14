import type { Approval, FirstReport, FirstReceipt, Inquiry, ProposalView } from './startStudy'
import type { Assessment, Query, Receipt, Review } from './replacementStudy'
import type { Study, Shaft } from './shaftStudy'
import type { Design, Setup, Report } from './retainerStudy'
import type { Part } from './RetainerScene'
import type { Design as Parent } from './fenceStudy'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'

export type Ref = { id: string; seal: string }
export type Cursor = { mode: number; index: number; reverse: boolean; picked: Part | null }
export type Scope = 'trial' | 'prefer' | 'hard'
export const scopes: Record<Scope, string> = { trial: '本版试值', prefer: '优先保留', hard: '项目硬点' }
export type Control = {
  format: 'cad-design/M12-reach-1'
  scope: Scope
  side: 'left' | 'right'
  reach: number
  datumY: number
  unit: 'mm'
  source: string
  origin: string
  updated: string
  event: 'declare' | 'release' | 'amend' | 'adjust'
  base: Ref
  prior: { rule: string; scope: Scope; reach: number } | null
  reason: string
}
export type Declaration = {
  operation: string
  base: Ref
  decision: 'declare' | 'release'
  previous: string | null
  side: 'left' | 'right'
  reach: number
  scope: Scope
  reason: string
}
export type Amendment = { rule: string; before: number; after: number; reason: string }
export function applicable(e?: Edition) {
  const value = e?.control
  return value?.scope === 'trial' ? undefined : value
}
export type Item = {
  scope?: Scope
  ref: Ref
  created: string
  revision: number
  series: string
  title: string
  diameter: number
  land: string
  datum: string
  issues: Report['issues']
}
export type Edition = Item & {
  control?: Control
  start?: FirstReceipt
  change?: Receipt
  format: string
  report: Report
  fingerprint: string
  reason: string
  todo: string
  base: Ref | null
  mode: 'new' | 'append' | 'fork'
  view: Cursor
  location: {
    midY: number
    slack: number
    window: [number, number]
    endKey: string
    targetKey: string
    rays: string[]
  }
  dependencies: {
    sample: string
    files: Record<string, string>
    station: string
    window: string
    engine: string
    jawSeed: string
    screwSeed: string
  }
  delta: Delta | null
}
export type Opened = { record: Edition; data: Exercise; result: Result; parent: Parent; design: Design }
export type Delta = {
  edits: Partial<Record<keyof Setup, [Setup[keyof Setup], Setup[keyof Setup]]>>
  affected: string[]
  previousIssues: Report['issues']
  slack: Partial<Record<Report['critical'], [number, number]>>
}

function same(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (
    !a ||
    !b ||
    typeof a !== 'object' ||
    typeof b !== 'object' ||
    Array.isArray(a) !== Array.isArray(b)
  )
    return false
  return (
    Object.keys(a).length === Object.keys(b).length &&
    Object.entries(a).every(
      ([k, v]) => Object.hasOwn(b, k) && same(v, (b as Record<string, unknown>)[k])
    )
  )
}

function checkProposal(r: FirstReport) {
  const opt = r.chosen,
    q = r.query,
    l = q.locks,
    req = r.requirements
  const bad = () => {
    throw Error('来件、委托或工位结果不一致，请重新试算。')
  }
  if (
    r.format !== 'cad-design/M12-start-1' ||
    !r.provisional ||
    r.length !== 72 ||
    !validAxis(r.rotation, r.axis) ||
    ![20, 32].includes(r.diameter) ||
    !r.choices.length ||
    r.choices.some((p) => p.diameter !== r.diameter) ||
    !Object.entries(r.interpreted).every(([k, v]) => req[k as keyof typeof req] === v) ||
    (l &&
      (l.basis !== r.basis ||
        (l.target && l.target !== r.target?.key) ||
        (['side', 'drive', 'reach', 'tool'] as const).some((k) => l[k] != null && l[k] !== req[k]))) ||
    (req.land && req.land !== r.target?.name) ||
    (req.diameter && req.diameter !== r.diameter) ||
    (req.tool && r.setup.diameter !== req.tool) ||
    (req.drive && r.setup.drive !== req.drive)
  )
    bad()
  if (!opt || !r.target) {
    if (opt || r.target || r.outcome !== 'choose' || r.alternatives.length || r.choices.length < 2) bad()
    return
  }
  if (
    !r.choices.some((x) => same(x, r.target)) ||
    r.alternatives.length !== 2 ||
    !r.alternatives.some((x) => same(x, opt)) ||
    r.alternatives[0].end.side !== 'left' ||
    r.alternatives[1].end.side !== 'right' ||
    (req.side && req.side !== opt.end.side) ||
    (req.reach != null && req.reach !== opt.reach) ||
    r.outcome !== (opt.issues.length ? 'blocked' : 'ready')
  )
    bad()
  if (r.outcome !== 'ready') return
  const sign = opt.end.side === 'left' ? -1 : 1
  if (
    !opt.geometry?.ok ||
    !opt.fixed ||
    !opt.parent ||
    opt.slack == null ||
    opt.slack < 0 ||
    opt.y == null ||
    opt.reach == null ||
    !opt.window ||
    opt.window[0] > opt.y ||
    opt.window[1] < opt.y ||
    Math.abs(opt.slack - Math.min(opt.y - opt.window[0], opt.window[1] - opt.y)) > 1e-6 ||
    Math.abs(opt.reach - (12 + sign * opt.y)) > 1e-6 ||
    !same(opt.axes, [
      [-6, sign * 19.5],
      [6, sign * 19.5],
    ]) ||
    (req.access && req.access !== opt.end.side) ||
    opt.extremes.length !== 4 ||
    opt.extremes
      .slice(0, 3)
      .some((x) => x.support !== 'seated' || !same(x.hits, ['target', 'target'])) ||
    !same(opt.checks, r.toolChecks) ||
    opt.checks.length !== 10 ||
    opt.checks.some((x) => x.slack < 0)
  )
    bad()
}

export function assertPlan(x: ProposalView, query: Inquiry) {
  const { report: r, workpiece: w, centered: c, placed: p } = x
  checkProposal(r)
  const check = (s: Study) =>
    s.request.basis === r.basis &&
    s.request.sha256 === query.sha256 &&
    s.request.diameter === r.diameter &&
    s.request.source === r.source &&
    s.geometry === r.station &&
    same(s.target, r.target) &&
    same(s.placement.localCenter, r.center) &&
    same(s.placement.rotation, r.rotation) &&
    s.request.offset === s.placement.center[1]
  if (
    !same(r.query, query) ||
    !/^[\da-f]{64}$/.test(x.fingerprint) ||
    r.station !== x.result.trial.geometry ||
    x.data.source !== r.source ||
    w.sha256 !== query.sha256 ||
    w.basis !== r.basis ||
    w.source !== r.source ||
    w.diameter !== r.diameter ||
    w.part.unit !== 'mm' ||
    w.part.length !== r.length ||
    w.part.axis !== r.axis ||
    !same(w.part.center, r.center) ||
    !same(w.part.rotation, r.rotation) ||
    !same(
      r.choices,
      w.part.lands.filter((l) => l.diameter === r.diameter)
    ) ||
    !check(c) ||
    c.request.offset !== 0 ||
    r.alternatives.some((a) => !w.part.planes.some((e) => same(e, a.end))) ||
    !!x.stop !== !!p ||
    (r.outcome === 'ready' && !p) ||
    (p &&
      (!check(p) ||
        p.request.offset !== r.chosen?.y ||
        !same(p.datum, r.chosen?.end) ||
        p.rays.length !== 2 ||
        p.rays.some(
          (ray) => ray.face !== r.target?.face || ray.hit !== 'target' || ray.range?.state !== 'inside'
        ) ||
        p.support.state !== 'seated'))
  )
    throw Error('来件与三维工位或测量结果不一致，请重新选择。')
}
export function assertCreated(saved: Edition, cmd: Approval, x: FirstReceipt) {
  assertEdition(saved, cmd.operation)
  if (
    !same(saved.start, { report: x.report, fingerprint: x.fingerprint }) ||
    saved.title !== cmd.title ||
    saved.reason !== cmd.reason ||
    saved.todo !== cmd.todo ||
    saved.start?.fingerprint !== cmd.expected ||
    cmd.axis !== x.report.axis ||
    cmd.confirm.target !== saved.location.targetKey ||
    cmd.confirm.end !== saved.location.endKey ||
    !same(cmd.query, x.report.query)
  )
    throw Error('首版回执与采纳内容不一致，请先查阅列表。')
}

function prior(c: Control | undefined) {
  return c ? { rule: c.updated, scope: c.scope, reach: c.reach } : null
}
export function declaration(e: Edition, scope: Scope, reason: string, operation: string): Declaration {
  return {
    operation,
    base: e.ref,
    decision: e.control?.scope === 'hard' ? 'release' : 'declare',
    previous: e.control?.updated ?? null,
    side: e.report.sign < 0 ? 'left' : 'right',
    reach: e.report.reach,
    scope,
    reason: reason.trim(),
  }
}
export function assertDeclared(base: Edition, cmd: Declaration, result: Edition) {
  assertEdition(result, cmd.operation)
  const c = result.control
  if (
    !c ||
    !same(cmd, declaration(base, cmd.scope, cmd.reason, cmd.operation)) ||
    c.updated !== cmd.operation ||
    c.origin !== cmd.operation ||
    c.event !== cmd.decision ||
    c.source !== cmd.reason ||
    c.reason !== cmd.reason ||
    c.scope !== cmd.scope ||
    !same(c.prior, prior(base.control)) ||
    !same(c.base, cmd.base) ||
    !same(result.base, base.ref) ||
    result.mode !== 'append' ||
    result.change ||
    result.series !== base.series ||
    result.revision !== base.revision + 1 ||
    result.title !== base.title ||
    result.reason !== cmd.reason ||
    result.todo !== base.todo ||
    !same(result.view, base.view) ||
    !same(result.location, base.location) ||
    !same(result.dependencies, base.dependencies) ||
    !same(result.report, base.report) ||
    result.fingerprint !== base.fingerprint
  )
    throw Error('外伸依据或引用版本不符，请先查阅列表。')
}
function unboundStrategy(r: Review) {
  if (!r.query.strategy) return true
  const limits = r.limits?.window
  if (!limits || r.outcome !== 'rebuild' || !r.proposal) return false
  const sign = r.current.end.side === 'left' ? -1 : 1
  const [lo, hi] = limits.map((y) => 12 + sign * y).sort((a, b) => a - b)
  const nearest = Math.max(
    Math.ceil(lo * 1000 - 1e-6) / 1000,
    Math.min(Math.floor(hi * 1000 + 1e-6) / 1000, r.reach)
  )
  return r.query.strategy === 'nearest' && nearest === r.proposal.reach
}
function checkImpact(r: Review, expected: Control | undefined) {
  const c = r.control,
    i = r.impact
  if (!same(c, expected) || !!i !== !!c || (!c && !unboundStrategy(r))) return false
  if (!c || !i) return true
  const sign = c.side === 'left' ? -1 : 1
  const limits = r.limits?.window?.map((y) => 12 + sign * y).sort((a, b) => a - b)
  let band: number[] | null = null
  if (limits) {
    const a = Math.ceil(limits[0] * 1000 - 1e-6) / 1000,
      b = Math.floor(limits[1] * 1000 + 1e-6) / 1000
    if (a <= b) band = [a, b]
  }
  const nearest = band ? Math.max(band[0], Math.min(band[1], c.reach)) : null
  const p = r.proposal
  return (
    c.scope !== 'trial' &&
    c.side === r.current.end.side &&
    c.reach === r.reach &&
    same(i.available, band) &&
    i.nearest === nearest &&
    i.requiresChange === (r.outcome === 'rebuild' && c.scope === 'hard') &&
    (p
      ? i.delta != null &&
        Math.abs(i.delta - (p.reach - r.reach)) < 1e-6 &&
        Math.abs(p.y - sign * (p.reach - 12)) < 1e-6 &&
        (!r.query.strategy || p.reach === nearest)
      : i.delta === null)
  )
}
function checkControl(e: Edition) {
  const c = e.control,
    r = e.change?.report
  if (!c) return !r?.control && !r?.impact && (!r || unboundStrategy(r))
  if (
    !e.base ||
    e.start ||
    c.format !== 'cad-design/M12-reach-1' ||
    !Object.hasOwn(scopes, c.scope) ||
    !c.source.trim() ||
    !c.reason.trim() ||
    !c.updated ||
    !c.origin ||
    !c.base?.seal ||
    c.unit !== 'mm' ||
    c.side !== (e.report.sign < 0 ? 'left' : 'right') ||
    c.reach !== e.report.reach ||
    !Number.isFinite(c.datumY) ||
    Math.abs(c.datumY - e.report.sign * (24 + c.reach)) > 1e-6 ||
    Math.abs(c.datumY - e.location.midY - e.report.sign * 36) > 1e-6
  )
    return false
  const local = c.updated === e.ref.id
  if (local && (!same(c.base, e.base) || e.mode !== 'append')) return false
  if (!r) {
    if (!local) return c.scope !== 'trial'
    return (
      c.origin === e.ref.id &&
      c.reason === e.reason &&
      c.source === c.reason &&
      (!c.prior || (c.prior.scope !== c.scope && c.prior.reach === c.reach)) &&
      c.event === (c.prior?.scope === 'hard' ? 'release' : 'declare')
    )
  }
  const old = r.control
  if (!old || !checkImpact(r, old)) return false
  if (r.outcome === 'keep') return !local && same(old, c)
  return (
    r.outcome === 'rebuild' &&
    local &&
    c.origin === old.origin &&
    c.scope === old.scope &&
    c.source === old.source &&
    same(c.prior, prior(old)) &&
    c.reach !== old.reach &&
    (c.scope === 'hard' ? c.event === 'amend' : c.event === 'adjust' && c.reason === e.reason)
  )
}
export function amendmentFor(r: Review, why: string): Amendment {
  if (
    r.outcome !== 'rebuild' ||
    r.control?.scope !== 'hard' ||
    !r.proposal ||
    !r.impact?.requiresChange ||
    !why.trim()
  )
    throw Error('请先核对硬点冲突并填写变更依据。')
  return { rule: r.control.updated, before: r.reach, after: r.proposal.reach, reason: why.trim() }
}

export function assertEdition(e: Edition, id: string) {
  if (!checkControl(e)) throw Error('外伸要求与本版装配或变更记录不一致。')
  const r = e.report,
    t = r.request.parent.request.trial
  const view = e.view,
    frame = r.path[view.index]
  if (e.start) {
    const first = e.start.report
    checkProposal(first)
    if (
      e.mode !== 'new' ||
      e.base ||
      e.change ||
      e.revision !== 1 ||
      e.ref.id !== e.series ||
      first.outcome !== 'ready' ||
      first.query.sha256 !== t.sha256 ||
      first.basis !== t.basis ||
      first.source !== t.source ||
      first.station !== e.dependencies.window ||
      first.chosen?.end.key !== t.datumKey ||
      first.target?.key !== t.target ||
      first.chosen?.fixed !== e.fingerprint ||
      first.chosen?.parent !== r.request.parent.expected ||
      first.chosen?.reach !== r.reach ||
      first.chosen?.y !== e.location.midY ||
      first.target?.name !== e.land ||
      first.chosen?.end.name !== e.datum ||
      e.issues.length ||
      e.location.endKey !== t.datumKey ||
      e.location.targetKey !== t.target ||
      !same(first.chosen?.axes, r.axes) ||
      !same(first.setup, r.request.setup) ||
      !same(first.budget, r.request.parent.request.budget) ||
      e.dependencies.sample !== 'workpiece.step' ||
      !/^[\da-f]{64}$/.test(e.start.fingerprint)
    )
      throw Error('首版方案与原委托或来件不符，请重新查阅。')
  } else if (!e.base && e.dependencies.sample === 'workpiece.step') {
    throw Error('缺少首版设计依据，请先查阅原件。')
  }
  if (
    (e.change?.report.query.sample === 'local' &&
      (e.dependencies.sample !== 'workpiece.step' ||
        e.change.report.query.sha256 !== t.sha256 ||
        !e.change.report.query.axis ||
        !validAxis(e.change.report.new.rotation, e.change.report.query.axis))) ||
    (e.change &&
      (!same(e.change.report.query.base, e.base) ||
        e.change.report.new.sha256 !== t.sha256 ||
        e.change.report.proposal?.fixed !== e.fingerprint ||
        e.change.report.query.selection?.target !== e.location.targetKey ||
        e.change.report.query.selection?.end !== e.location.endKey ||
        e.change.report.proposal?.y !== e.location.midY ||
        e.change.report.proposal?.reach !== r.reach)) ||
    e.format !== 'cad-design/M12-history-1' ||
    !r.provisional ||
    e.ref.id !== id ||
    !/^[\da-f]{64}$/.test(e.ref.seal) ||
    e.dependencies.files[e.dependencies.sample] !== t.sha256 ||
    e.dependencies.station !== t.source ||
    e.diameter !== t.diameter ||
    e.land !== r.land ||
    e.datum !== r.datum ||
    !same(e.issues, r.issues) ||
    !r.checks.some((row) => row.id === r.critical) ||
    r.checks.length !== 10 ||
    r.path.length !== (r.request.setup.drive === 'separate' ? 20 : 12) ||
    !frame ||
    ![0, 1, 2].includes(view.mode) ||
    ((view.picked === 'toolA' || view.picked === 'toolB') &&
      !frame.drivers.includes(view.picked === 'toolA' ? 0 : 1)) ||
    (view.picked === 'shaft' && (frame.stage !== 'work' || view.mode !== 1))
  )
    throw Error('记录与工件或装配步骤不符。请重新打开方案。')
}
export function assertReopen(e: Edition, x: Opened) {
  assertEdition(x.record, e.ref.id)
  const r = e.report,
    origin = r.request.parent,
    t = origin.request.trial,
    cond = x.result.trial.conditions
  if (
    !same(e, x.record) ||
    !same(x.design.report, r) ||
    x.design.fingerprint !== e.fingerprint ||
    x.data.source !== t.source ||
    x.result.trial.geometry !== e.dependencies.window ||
    !same(cond, {
      source: t.source,
      pitch: t.pitch,
      microns: t.microns,
      screen: t.screen,
      diameter: t.diameter,
      axial: 'proxy72',
      mode: t.mode,
      delta: t.delta,
    }) ||
    x.parent.fingerprint !== origin.expected ||
    !same(x.parent.report.request, origin.request) ||
    x.parent.report.target.key !== e.location.targetKey ||
    x.parent.report.options[x.parent.report.selected].end.key !== e.location.endKey ||
    x.parent.report.reach !== r.reach ||
    x.parent.report.position !== e.location.midY ||
    x.parent.meshes.length !== 4
  )
    throw Error('重算结果与查阅版本不一致。保留原记录，请重新核实。')
}
export function assertSave(
  e: Edition,
  command: {
    operation: string
    base: Ref | null
    mode: string
    title: string
    reason: string
    todo: string
    view: Cursor
  },
  d: Design,
  from?: Edition
) {
  assertEdition(e, command.operation)
  if (
    !same(e.control, applicable(from)) ||
    e.title !== command.title ||
    e.mode !== command.mode ||
    e.reason !== command.reason ||
    e.todo !== command.todo ||
    !same(e.base, command.base) ||
    !same(e.view, command.view) ||
    !same(e.report, d.report) ||
    e.fingerprint !== d.fingerprint
  )
    throw Error('保存回执与当前方案不符。请从工位方案核对。')
}
function validAxis(rotation: number[][], axis: string) {
  const i = ['X', 'Y', 'Z'].indexOf(axis)
  return i >= 0 && rotation[1]?.[i] === 1 && rotation[0]?.[i] === 0 && rotation[2]?.[i] === 0
}

export function assertComparison(base: Edition, q: Query, x: Assessment) {
  const r = x.report,
    p = r.proposal,
    pick = q.selection
  const ok = r.outcome === 'keep' || r.outcome === 'rebuild'
  const trial = base.report.request.parent.request.trial
  if (
    !checkImpact(r, applicable(base)) ||
    r.format !== 'cad-design/M12-replacement-1' ||
    !r.provisional ||
    !same(r.query, q) ||
    !same(q.base, base.ref) ||
    (q.sample === 'local' &&
      (q.sha256 !== r.new.sha256 ||
        !Number.isSafeInteger(q.size) ||
        q.size < 1 ||
        q.size > 2 * 1024 * 1024 ||
        r.current.end.side === 'shoulder' ||
        q.axis !== (pick ? x.newPart.part.axis : null) ||
        !validAxis(r.new.rotation, x.newPart.part.axis))) ||
    r.source !== base.fingerprint ||
    !/^[0-9a-f]{64}$/.test(x.fingerprint) ||
    x.data.source !== trial.source ||
    x.result.trial.geometry !== base.dependencies.window ||
    r.old.sha256 !== trial.sha256 ||
    r.old.basis !== trial.basis ||
    r.original.target?.key !== base.location.targetKey ||
    r.original.end.key !== base.location.endKey ||
    r.current.end.side !== r.original.end.side ||
    r.reach !== base.report.reach ||
    !same(r.setup, base.report.request.setup) ||
    !same(r.axes, base.report.axes) ||
    [
      [x.oldPart, x.oldStudy, r.old, r.original],
      [x.newPart, x.newStudy, r.new, r.current],
    ].some((row) => {
      const [part, study, id, state] = row as [Shaft, Study, Review['old'], Review['original']]
      return (
        part.basis !== id.basis ||
        part.sha256 !== id.sha256 ||
        part.diameter !== trial.diameter ||
        part.part.unit !== 'mm' ||
        !same(part.part.center, id.center) ||
        !same(part.part.rotation, id.rotation) ||
        !same(study.placement.localCenter, id.center) ||
        !same(study.placement.rotation, id.rotation) ||
        Math.abs(part.part.length - x.oldPart.part.length) > 1e-6 ||
        study.request.source !== trial.source ||
        study.request.basis !== id.basis ||
        study.request.sha256 !== id.sha256 ||
        study.request.offset !== base.location.midY ||
        !same(study.rays, state.rays) ||
        !same(study.placement.center, state.center) ||
        !same(study.target, state.target) ||
        !same(study.datum, state.end) ||
        !same(study.support, state.support) ||
        state.center[1] !== base.location.midY
      )
    }) ||
    r.choices.some(
      (c) => c.land.diameter !== base.diameter || !x.newPart.part.lands.some((l) => same(l, c.land))
    ) ||
    (pick
      ? pick.basis !== r.new.basis ||
        pick.target !== r.current.target?.key ||
        pick.end !== r.current.end.key ||
        !r.limits
      : r.current.target !== null ||
        p !== null ||
        r.limits !== null ||
        !['same', 'choose'].includes(r.outcome)) ||
    !!x.nextStudy !== !!p ||
    !!x.proposedStop !== !!p ||
    (p &&
      (!same(p.axes, r.axes) ||
        x.nextStudy?.request.basis !== r.new.basis ||
        x.nextStudy?.target?.key !== pick?.target ||
        x.nextStudy.datum?.key !== pick?.end ||
        !same(x.nextStudy.rays, p.at.rays) ||
        x.nextStudy.request.offset !== p.y ||
        !same(x.nextStudy.placement.center, p.at.center))) ||
    (ok &&
      (!pick ||
        !p ||
        r.old.sha256 === r.new.sha256 ||
        !p.geometry.ok ||
        p.fixedIssues.length > 0 ||
        p.slack < 0 ||
        (r.outcome === 'keep') !== (p.reach === r.reach) ||
        (r.outcome === 'keep' && p.y !== base.location.midY) ||
        !r.limits?.window ||
        p.y < r.limits.window[0] ||
        p.y > r.limits.window[1] ||
        p.extremes.length !== 4 ||
        p.extremes
          .slice(0, 3)
          .some(
            (v) => v.support !== 'seated' || v.hits.length !== 2 || v.hits.some((k) => k !== 'target')
          )))
  )
    throw Error('换版评估与原方案、目标段或定位端不一致。请重新评估。')
}

export function assertAdoption(
  base: Edition,
  x: Assessment,
  e: Edition,
  cmd: { operation: string; title: string; reason: string; todo: string; amendment?: Amendment }
) {
  assertEdition(e, cmd.operation)
  const expected = x.report.impact?.requiresChange
    ? amendmentFor(x.report, e.control?.reason ?? '')
    : undefined
  if (
    !same(cmd.amendment, expected) ||
    !checkImpact(x.report, applicable(base)) ||
    !same(e.base, base.ref) ||
    e.mode !== 'append' ||
    e.series !== base.series ||
    e.revision !== base.revision + 1 ||
    e.change?.fingerprint !== x.fingerprint ||
    !same(e.change?.report, x.report) ||
    e.title !== cmd.title ||
    e.reason !== cmd.reason ||
    e.todo !== cmd.todo ||
    e.fingerprint !== x.report.proposal?.fixed ||
    e.report.request.parent.expected !== x.report.proposal?.parent ||
    e.location.targetKey !== x.report.query.selection?.target ||
    e.location.endKey !== x.report.query.selection?.end ||
    e.location.midY !== x.report.proposal?.y ||
    e.report.reach !== x.report.proposal?.reach ||
    !same(e.report.request.setup, base.report.request.setup) ||
    !same(e.report.axes, base.report.axes) ||
    e.report.request.parent.request.trial.sha256 !== x.report.new.sha256
  )
    throw Error('换件回执与采纳的方案不同。请返回版本列表核实。')
}

export function recordURL(id = '') {
  return (
    '?practice=1&records=' +
    encodeURIComponent(id) +
    (new URLSearchParams(location.search).has('cpu') ? '&cpu' : '')
  )
}
export function holdURL() {
  return (
    '?practice=1&review=1&changeover&stepped&fence&hold' +
    (new URLSearchParams(location.search).has('cpu') ? '&cpu' : '')
  )
}
