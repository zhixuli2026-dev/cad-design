import type { Detail, DetailRecord } from './batchStudy'
import type { MeshData } from './model'
import type { Ref } from './recordStudy'

export type Input = {
  mechanism: Ref
  locators: 'relieved' | 'single' | 'rounds'
  thickness: number
  error: number
  lift: number
  drive: 'sequential' | 'paired'
  handle: 44 | 48
}
export type Save = { operation: string; base: Ref | null; spec: Input; expected: string; note: string }
export type Edition = {
  form: Save
  revision: number
  ref: Ref
  latest: Ref & { revision: number }
  sha256: string
}
export type Obstacle = 'seat' | 'head'
export type Issue = Obstacle | 'drivers' | 'work' | 'pitch' | 'yaw' | 'redundant'
type Witness = { travel: number; volume: number; gap: number; zone?: number[] }
type TravelCheck = {
  part: Obstacle
  span: [number, number]
  clearance: number
  witness: Witness
  start?: Witness
  entry?: Witness
  end?: Witness
}
export type Track = {
  sign: number
  lift: number
  travel: number
  limits: [number, number] | null
  suggested: number | null
  checks: TravelCheck[]
  first: Obstacle | null
  contact: number | null
  lowerBound: number
  freeEnds: boolean
}
export type Position = {
  diameter: number
  datum: string
  land: string
  reach: number
  slack: number
  yoke: 'yoke' | 'reverse'
  path: Track
  interface: { baseHoles: number[][]; bores: number[][]; axis: number[]; direct: number[] }
  work: { contacts: string[][]; issues: [string, string, number][]; gaps: Record<string, number> }
}
type MeshSet = Record<string, MeshData>
type Fit = { limit: number; reserve: number }
export type Result = {
  report: {
    format: string
    spec: Input
    mechanical: string
    sourceSha256: string
    review: Ref
    meter: { status: string; currentMargin: number }
    states: Position[]
    location: {
      pitch: number
      radial: number
      nominalYawDegrees: number
      pinDiameter: number
      flatWidth: number
      alternatives: { relieved: Fit; rounds: Fit }
    }
    drivers: { pitch: number; active: boolean; blocked: boolean; gap: number; volume: number }
    issues: Issue[]
    pending: string[]
    provisional: boolean
    production: boolean
    definitions: Record<string, number[]>
  }
  fingerprint: string
  views: Record<string, MeshSet>
  items: MeshSet
}
export type Data = { preview: Result; record: Edition | null; parent: DetailRecord }
export function initial(mechanism: Ref): Input {
  return {
    mechanism,
    locators: 'relieved',
    thickness: 5,
    error: 0.06,
    lift: 16,
    drive: 'sequential',
    handle: 48,
  }
}
export const match = (a: Ref | null, b: Ref | null) =>
  a === null || b === null ? a === b : a.id === b.id && a.seal === b.seal
export function same(a: Input, b: Input) {
  return (
    match(a.mechanism, b.mechanism) &&
    a.locators === b.locators &&
    a.thickness === b.thickness &&
    a.error === b.error &&
    a.lift === b.lift &&
    a.drive === b.drive &&
    a.handle === b.handle
  )
}
export function numbers(spec: Input, lift: string, error: string) {
  if (!/^\d{1,2}(?:\.\d)?$/.test(lift) || +lift < 10 || +lift > 22)
    return '抬高需在 10 至 22 mm 内，最多一位小数。'
  if (!/^0(?:\.\d{1,3})?$/.test(error) || +error > 0.3) return '孔距偏差取 0 至 0.300 mm，最多三位小数。'
  return { ...spec, lift: +lift, error: +error }
}
const sha = (s: string) => /^[0-9a-f]{64}$/.test(s)
function verify(ok: unknown): asserts ok {
  if (!ok) throw Error('支承方案与当前机械版或输入不符，请重新核对。')
}
export function verifyEdition(item: Edition, command?: Save) {
  const f = item.form
  verify(
    item.ref.id === f.operation &&
      sha(item.ref.seal) &&
      sha(item.sha256) &&
      Number.isInteger(item.revision) &&
      item.revision >= 1
  )
  verify(
    (item.revision === 1) === (f.base === null) &&
      item.latest.revision >= item.revision &&
      sha(item.latest.seal)
  )
  verify((item.revision === item.latest.revision) === match(item.ref, item.latest))
  if (command)
    verify(
      same(command.spec, f.spec) &&
        command.operation === f.operation &&
        command.note === f.note &&
        command.expected === f.expected &&
        match(command.base, f.base)
    )
}
export function verifyRead(
  data: Data,
  source: DetailRecord,
  detail: Detail,
  request: { identity: string | null } | { spec: Input; base: Ref | null }
) {
  const { record, parent, preview } = data
  const r = preview.report
  verify(
    match(parent.ref, source.ref) && parent.sha256 === source.sha256 && r.sourceSha256 === parent.sha256
  )
  verify(
    match(r.review, source.form.spec.review) &&
      r.mechanical === detail.fingerprint &&
      r.mechanical === source.form.expected
  )
  verify(
    sha(preview.fingerprint) &&
      r.format === 'cad-design/M12-mounting-1' &&
      r.production === false &&
      r.provisional === true &&
      r.pending.includes('metrology')
  )
  if (record) {
    verifyEdition(record)
    verify(match(record.form.spec.mechanism, source.ref))
  }
  if ('identity' in request) {
    verify(!request.identity || request.identity === record?.ref.id)
    verify(same(r.spec, record?.form.spec ?? initial(source.ref)))
    if (record) verify(record.form.expected === preview.fingerprint && !r.issues.length)
  } else
    verify(
      same(r.spec, request.spec) &&
        match(parent.ref, parent.latest) &&
        match(request.base, record?.ref ?? null)
    )
  verify(
    match(r.spec.mechanism, source.ref) &&
      r.states.length === 2 &&
      preview.items.yoke &&
      r.location.pitch === 46 &&
      r.location.pinDiameter === 6.54
  )
  verify(
    r.drivers.active === (r.spec.drive === 'paired') &&
      r.drivers.gap === 46 - r.spec.handle &&
      r.drivers.blocked === (r.drivers.active && r.drivers.gap < 0.5)
  )
  const issues = new Set<Issue>()
  if (r.spec.locators === 'single') issues.add('yaw')
  else {
    if (r.spec.locators === 'rounds') issues.add('redundant')
    if (r.location.alternatives[r.spec.locators].reserve < 0) issues.add('pitch')
  }
  if (r.drivers.blocked) issues.add('drivers')
  for (let i = 0; i < 2; i++) {
    const s = r.states[i],
      base = detail.report.states[i],
      p = s.path,
      v = preview.views[String(s.diameter)]
    verify(
      s.diameter === base.diameter &&
        s.land === base.joint.land &&
        s.datum === base.joint.datum &&
        s.reach === base.axial.reach &&
        s.slack === base.axial.slack
    )
    verify(
      p.sign === -base.joint.sign &&
        p.travel === 74 &&
        p.lift === r.spec.lift &&
        p.checks.length === 2 &&
        s.work.contacts.length === 18
    )
    const [a, b] = p.checks
    verify(a.part === 'seat' && a.span[0] === 24 && b.part === 'head' && b.span[0] === 32)
    verify(
      Math.abs(a.clearance - (p.lift - 14)) < 1e-6 &&
        Math.abs(b.clearance - (24 - p.lift - r.spec.thickness)) < 1e-6
    )
    const hit = p.checks.find((c) => c.clearance < 0.5)
    verify(
      (hit?.part ?? null) === p.first && p.contact === (hit && hit.clearance <= 0 ? hit.span[0] : null)
    )
    if (hit) issues.add(hit.part)
    if (s.work.issues.length) issues.add('work')
    verify(
      v.seat &&
        v.head &&
        v.jaw &&
        v.base &&
        v.table &&
        v.shaft &&
        v.neighbor &&
        v.carrier &&
        v.A &&
        v.B &&
        preview.items[s.yoke]
    )
  }
  for (let i = 0; i < 4; i++)
    verify(preview.items['shoe' + i] && preview.items['bolt' + i] && preview.items['driver' + i])
  verify(issues.size === r.issues.length && [...issues].every((k) => r.issues.includes(k)))
}
export type Mode = 'work' | 'datum' | 'path' | 'tools'
export const stationNames = { seat: '支承座', head: '检测头' } as const
export function aim(r: Result['report']) {
  const track = r.states[0].path
  if (track.first) return { mode: 'path' as Mode, travel: track.first === 'seat' ? 25 : 33 }
  if (r.drivers.blocked) return { mode: 'tools' as Mode, travel: 74 }
  if (r.issues.some((t) => ['pitch', 'yaw', 'redundant'].includes(t)))
    return { mode: 'datum' as Mode, travel: 74 }
  return { mode: 'work' as Mode, travel: 74 }
}
export function proposed(q: Input, issues: Issue[]): Input {
  const pins = issues.includes('pitch') || issues.includes('redundant') || issues.includes('yaw')
  const thickness = issues.includes('work') || q.thickness > 9 ? 5 : q.thickness
  const target = (24 - thickness + 14) / 2
  return {
    ...q,
    thickness,
    locators: pins ? 'relieved' : q.locators,
    lift:
      issues.includes('seat') || issues.includes('head') || thickness !== q.thickness ? target : q.lift,
    drive: issues.includes('drivers') ? 'sequential' : q.drive,
  }
}
