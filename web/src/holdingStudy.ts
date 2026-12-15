import type { DetailRecord } from './batchStudy'
import type { Edition as Mount, Result as Base } from './mountingStudy'
import type { MeshData } from './model'
import type { Ref } from './recordStudy'

export type Mode = 'work' | 'clear' | 'path' | 'beam' | 'tools'
export type Input = {
  mount: Ref
  style: 'both' | 'top' | 'end'
  step32?: true
  bar: 'off' | 'loosen'
  size: number
  driver: number
  draw: number
  release20: number
  release32: number
}
export type Save = { operation: string; spec: Input; expected: string; base: Ref | null; note: string }
export type Edition = Omit<Mount, 'form'> & { form: Save }
type Hit = { gap: number; volume: number; zone?: number[] }
type Beam = {
  code: string
  gap: number
  origin: [number, number, number]
  point: [number, number, number]
  nearest: string
}
export type Issue =
  | 'axial'
  | 'lift'
  | 'land'
  | 'fit'
  | 'driver'
  | 'end'
  | 'margin'
  | 'bridge'
  | 'beam'
  | 'sweep'
export type Position = {
  diameter: 20 | 32
  interface: {
    diameter: number
    side: number
    land: string
    datum: string
    reach: number
    slack: number
    top: number
    step?: { ring: number[]; edge: number; height: number; tipLength: number }
    pad: number[] | null
    free: number
    limits: number[]
    stop: number
    removed: string[]
    seatTop: number
  }
  path: {
    release: number
    draw: number
    gap: number | null
    raise: number
    out: number
    first: number | null
    part: 'end' | 'pad' | null
    at?: number
    entry?: Hit
    witness?: Hit
    start?: Hit
    end?: Hit
    freeEnds: boolean
    suggested: number
    sweep: { part: string; gap: number }[]
  }
  work: {
    contacts: string[][]
    issues: [string, string, number][]
    frameGap: number
    topGap: number | null
    shoulderGap?: number
    tool: Hit | null
    beams: Beam[]
  }
  issues: Issue[]
}
export type Result = {
  report: {
    format: string
    spec: Input
    states: Position[]
    mounting: string
    sourceSha256: string
    mechanism: Ref
    review: Ref
    meter: { status: string; currentMargin: number }
    issues: Issue[]
    pending: string[]
    provisional: boolean
    production: boolean
  }
  views: Record<string, Record<string, MeshData>>
  fingerprint: string
  reused: number[]
}
export type Data = { parent: Mount; mechanical: DetailRecord; record: Edition | null; preview: Result }

export const initial = (mount: Ref): Input => ({
  mount,
  style: 'both',
  bar: 'off',
  size: 8,
  driver: 10,
  draw: 6,
  release20: 8,
  release32: 8,
})
export const match = (a: Ref | null, b: Ref | null) =>
  a === null || b === null ? a === b : a.id === b.id && a.seal === b.seal
export function same(a: Input, b: Input) {
  return (
    match(a.mount, b.mount) &&
    a.style === b.style &&
    a.step32 === b.step32 &&
    a.bar === b.bar &&
    a.size === b.size &&
    a.driver === b.driver &&
    a.draw === b.draw &&
    a.release20 === b.release20 &&
    a.release32 === b.release32
  )
}
export function numbers(q: Input, a: string, b: string) {
  for (const [label, v] of [
    ['Ø20', a],
    ['Ø32', b],
  ])
    if (!/^\d{1,2}(?:\.\d)?$/.test(v) || +v < 2 || +v > 10)
      return label + ' 的退距需在 2 至 10 mm 内，最多一位小数。'
  return { ...q, release20: +a, release32: +b }
}
export function withHold(url: string, id: string | null) {
  if (id === null) return url
  const saved =
    typeof location !== 'undefined' && id ? new URLSearchParams(location.search).get('meter') : null
  return (
    url +
    '&hold=' +
    encodeURIComponent(id) +
    (saved === null ? '' : '&meter=' + encodeURIComponent(saved))
  )
}
export const holdParam = () => new URLSearchParams(location.search).get('hold')
export const releaseKey = (d: number) => (d === 20 ? 'release20' : 'release32')
export function pathRange(s: Position) {
  const t = s.path
  return t.part === 'pad' ? { min: 0, max: t.raise } : { min: 1, max: t.draw + t.out - t.raise }
}
export function offset(s: Position, travel: number) {
  const t = s.path,
    { min, max } = pathRange(s),
    x = Math.min(max, Math.max(min, travel))
  if (t.part === 'pad') return { y: 0, z: x }
  return {
    y: s.interface.side * Math.min(x, t.draw),
    z: Math.round((t.raise + Math.max(0, x - t.draw)) * 10) / 10,
  }
}
export function focus(s: Position): { mode: Mode; travel: number } {
  if (s.issues.includes('driver')) return { mode: 'tools', travel: 0 }
  if (s.issues.some((i) => ['bridge', 'end', 'margin', 'sweep'].includes(i)))
    return { mode: 'path', travel: s.path.at ?? 1 }
  if (s.issues.includes('beam')) return { mode: 'beam', travel: 0 }
  return { mode: 'work', travel: 0 }
}
export function proposed(q: Input, issue: Issue, s: Position): Input {
  if (issue === 'axial' || issue === 'lift') return { ...q, style: 'both' }
  if (issue === 'land' && s.diameter === 32 && s.interface.step && !q.step32 && q.style !== 'end')
    return { ...q, step32: true }
  if (issue === 'driver') return { ...q, driver: 10 }
  if (issue === 'bridge') return { ...q, bar: 'off' }
  if (issue === 'end' || issue === 'margin') return { ...q, [releaseKey(s.diameter)]: s.path.suggested }
  return q
}
const sha = (s: string) => /^[0-9a-f]{64}$/.test(s)
function verify(ok: unknown): asserts ok {
  if (!ok) throw Error('保持方案与所选安装、位置或输入不符，请重新核对。')
}
export function verifyEdition(item: Edition, cmd?: Save) {
  const f = item.form
  verify(
    sha(f.expected) &&
      sha(item.ref.seal) &&
      sha(item.latest.seal) &&
      sha(item.sha256) &&
      f.operation === item.ref.id
  )
  verify(
    Number.isInteger(item.revision) &&
      item.revision > 0 &&
      Number.isInteger(item.latest.revision) &&
      item.latest.revision >= item.revision
  )
  verify(
    (item.revision === 1) === (f.base === null) &&
      (item.revision === item.latest.revision) === match(item.ref, item.latest)
  )
  if (cmd)
    verify(
      cmd.operation === f.operation &&
        match(cmd.base, f.base) &&
        same(cmd.spec, f.spec) &&
        cmd.note === f.note &&
        cmd.expected === f.expected
    )
}
export function verifyRead(
  data: Data,
  source: Mount,
  detail: Base,
  request: { identity: string | null } | { base: Ref | null; spec: Input }
) {
  const { preview: p, parent, mechanical, record } = data,
    r = p.report,
    q = r.spec
  verify(
    match(source.ref, parent.ref) &&
      source.sha256 === parent.sha256 &&
      r.sourceSha256 === parent.sha256 &&
      match(q.mount, source.ref)
  )
  verify(
    r.mounting === source.form.expected &&
      r.mounting === detail.fingerprint &&
      match(mechanical.ref, detail.report.spec.mechanism) &&
      match(r.mechanism, mechanical.ref)
  )
  verify(
    match(r.review, detail.report.review) &&
      r.meter.currentMargin === detail.report.meter.currentMargin &&
      r.meter.status === detail.report.meter.status
  )
  verify(
    sha(p.fingerprint) &&
      r.provisional === true &&
      r.production === false &&
      r.format === 'cad-design/M12-holding-1' &&
      r.pending.includes('forces') &&
      r.pending.includes('metrology')
  )
  if (record) {
    verifyEdition(record)
    verify(match(record.form.spec.mount, source.ref))
  }
  if ('identity' in request) {
    verify(!request.identity || request.identity === record?.ref.id)
    verify(same(q, record?.form.spec ?? initial(source.ref)))
    if (record) verify(record.form.expected === p.fingerprint && r.issues.length === 0)
  } else
    verify(
      same(q, request.spec) &&
        match(parent.ref, parent.latest) &&
        match(mechanical.ref, mechanical.latest) &&
        match(record?.ref ?? null, request.base) &&
        (!record || match(record.ref, record.latest))
    )
  verify(
    r.states.length === 2 &&
      r.states[0].diameter !== r.states[1].diameter &&
      p.reused.every((d) => d === 20 || d === 32) &&
      new Set(p.reused).size === p.reused.length
  )
  const issues = new Set<Issue>()
  for (let i = 0; i < 2; i++) {
    const s = r.states[i],
      t = s.path,
      f = s.interface,
      w = s.work,
      b = detail.report.states[i],
      v = p.views[String(s.diameter)]
    verify(
      s.diameter === b.diameter &&
        s.diameter === f.diameter &&
        b.path.sign === f.side &&
        f.land === b.land &&
        f.datum === b.datum &&
        b.reach === f.reach &&
        b.slack === f.slack
    )
    verify(
      f.side * f.free > 0 &&
        f.side * f.stop < 0 &&
        Math.abs(f.side * (f.free - f.stop) - 72) < 1e-5 &&
        Math.abs(Math.abs(f.stop) - 24 - f.reach) < 1e-5
    )
    verify(
      t.release === q[releaseKey(s.diameter)] &&
        t.draw === q.draw &&
        t.suggested === q.draw + 2 &&
        t.raise === 2 &&
        t.out === 50 &&
        t.sweep.length === 2
    )
    verify(
      [
        'base',
        'yoke',
        'shaft',
        'seat',
        'head',
        'carrier',
        'jaw',
        'frame',
        'anchor0',
        'anchor1',
        'footTool0',
        'footTool1',
      ].every((k) => v[k])
    )
    verify(
      f.removed.length === 2 &&
        f.removed.every((k) => !v[k]) &&
        !!v.end === (q.style !== 'top') &&
        !!v.bridge === (q.style !== 'end')
    )
    if (q.style !== 'end') verify(v.cap0 && v.cap1 && v.pad && v.capTool1 && w.tool)
    if (q.style !== 'top') verify(v.endTool)
    const step = f.step
    verify(q.step32 === undefined || q.step32 === true)
    if (step) {
      const [low, high, radius] = step.ring
      const y = f.side * 12
      verify(
        s.diameter === 32 &&
          q.style !== 'end' &&
          step.ring.length === 3 &&
          radius === 15 &&
          step.edge >= 0.5 &&
          Math.abs(Math.min(y - low, high - y) - 2 - step.edge) < 1e-5 &&
          step.tipLength === 2 &&
          Math.abs(step.height + 1 - f.top) < 1e-5
      )
      if (q.step32)
        verify(
          f.pad?.length === 3 &&
            step.ring.every((n, j) => n === f.pad?.[j]) &&
            Number.isFinite(w.shoulderGap) &&
            w.shoulderGap! >= 0
        )
      else verify(f.pad === null && w.shoulderGap === undefined)
    } else verify((s.diameter !== 32 || !q.step32) && w.shoulderGap === undefined)
    const local = new Set<Issue>()
    if (q.style === 'top') local.add('axial')
    if (q.style === 'end') local.add('lift')
    if (q.style !== 'end' && !f.pad) local.add('land')
    if (w.issues.length || w.frameGap < 0.5 || (w.shoulderGap ?? 0.5) < 0.5) local.add('fit')
    verify(
      w.beams.length === 2 &&
        w.beams.every(
          (a, index) => a.code === 'P0' + (index + 1) && a.origin[1] === 2 * index && a.gap >= 0
        )
    )
    if (w.beams.some((k) => k.gap < 0.5)) local.add('beam')
    if (w.tool && w.tool.gap < 0.5) local.add('driver')
    if (q.style !== 'end') verify(w.tool?.gap === (q.driver === 14 ? 0 : 1))
    if (q.bar === 'loosen' && q.style !== 'end') {
      verify(
        t.part === 'pad' &&
          t.first === 1 &&
          t.at === 2 &&
          t.witness &&
          t.witness.volume > 0 &&
          t.gap === null
      )
      local.add('bridge')
    } else if (q.style !== 'top') {
      verify(
        t.part === 'end' &&
          t.gap !== null &&
          Math.abs(t.release - t.draw - t.gap) < 1e-5 &&
          t.first === (t.gap <= 0 ? t.release : null)
      )
      verify(t.at === Math.min(t.release + 1, t.draw) && t.witness && t.gap < 0 === t.witness.volume > 0)
      verify(
        t.start &&
          t.end &&
          t.freeEnds === Math.min(t.start.gap, t.end.gap, ...t.sweep.map((v) => v.gap)) >= 0.5
      )
      if (t.gap < 0.5) local.add(t.gap < 0 ? 'end' : 'margin')
    } else verify(t.part === null)
    if (t.first !== null) verify(t.entry?.gap === 0 && t.entry.volume === 0)
    if (t.sweep.some((k) => k.gap < 0.5)) local.add('sweep')
    verify(local.size === s.issues.length && [...local].every((k) => s.issues.includes(k)))
    for (const k of local) issues.add(k)
  }
  verify(issues.size === r.issues.length && [...issues].every((k) => r.issues.includes(k)))
}
