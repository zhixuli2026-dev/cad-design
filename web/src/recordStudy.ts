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
