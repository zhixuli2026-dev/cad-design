import type { Assessment, Query, Receipt, Review } from './replacementStudy'
import type { Study, Shaft } from './shaftStudy'
import type { Design, Setup, Report } from './retainerStudy'
import type { Part } from './RetainerScene'
import type { Design as Parent } from './fenceStudy'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'

export type Ref = { id: string; seal: string }
export type Cursor = { mode: number; index: number; reverse: boolean; picked: Part | null }
export type Item = {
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

export function assertEdition(e: Edition, id: string) {
  const r = e.report,
    t = r.request.parent.request.trial
  const view = e.view,
    frame = r.path[view.index]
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
  d: Design
) {
  assertEdition(e, command.operation)
  if (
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
  cmd: { operation: string; title: string; reason: string; todo: string }
) {
  assertEdition(e, cmd.operation)
  if (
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
