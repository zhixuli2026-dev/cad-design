import type { Edition as Holding, Result as Assembly } from './holdingStudy'
import type { Ref } from './recordStudy'

const match = (a: Ref | null, b: Ref | null) =>
  a === null || b === null ? a === b : a.id === b.id && a.seal === b.seal
export type Span = { near: number; far: number }
export type Draft = { hold: Ref; p01: Span; p02: Span; root20: number; root32: number; reserve: number }
export type Save = { spec: Draft; operation: string; expected: string; note: string; base: Ref | null }
export type RecordItem = Omit<Holding, 'form'> & { form: Save }
export type Code = 'P01' | 'P02'
export type End = 'near' | 'nominal' | 'far'
export type Choice = { diameter: 20 | 32; code: Code; pose: End; kind: 'distance' | 'height' }
type Status = 'inside' | 'outside' | 'edge'
type Test = { margin: number; state: Status; side: 'near' | 'far' }
type Evaluation = { nominal: Test; full: Test; net: Test; sides: number[] }
export type Sample = {
  d: number
  beta: number
  root: number
  z: number
  x: number
  hitX: number
  offset: number
  physical: number
  reading: number
  contributions?: number[]
}
type Bound = {
  poses: Record<End, Sample>
  interval: number[]
  axisOk: boolean
  axisMargin: number
  seatMargin: number
  rootUm: number
  limitUm: number
  heights: number[]
  contacts: number[]
  critical: 'near' | 'far'
  corners: number
}
export type Beam = {
  code: Code
  origin: [number, number, number]
  point: [number, number, number]
  length: number
  gap: number
  window: number[]
  trial: number[]
  test: number[]
  distance: number[]
  fixed: Evaluation
  upstream: Evaluation
  candidate: Evaluation
  originalTolerance: Evaluation
  edgeMargin: number
  band: number[]
}
export type Batch = {
  diameter: 20 | 32
  side: number
  land: string
  datum: string
  mount: number
  angle: number
  height: number
  chain: Bound
  original: Bound
  lines: Beam[]
  heldSha256: string
}
export type Report = {
  format: string
  source: {
    hold: Ref
    mount: Ref
    mechanism: Ref
    review: Ref
    root: number
    pitch: number
    revision: number
    meter: { status: string; currentMargin: number }
    sha256: string
  }
  states: Batch[]
  spec: Draft
  selected: Choice
  axisOk: boolean
  distanceOnly: boolean
  coverage: Status
  modified: number[]
  originalFits: boolean
  margin: number
  shift: number[]
  shiftFits: boolean
  recommend: { code: Code; span: number[]; unchanged: number[] }[]
  qualified: boolean
  production: boolean
  pending: string[]
}
export type Result = { report: Report; fingerprint: string }
export type Data = {
  preview: Result
  record: RecordItem | null
  outdated: boolean
  parent: Holding
  advice: { kind: string; reply: string; affected: string[]; changed: string[] }
}
type Request = { identity: string | null } | { base: Ref | null; spec: Draft; intent: string }
export const codes: Code[] = ['P01', 'P02']
export const ends: End[] = ['near', 'nominal', 'far']
export const labels = { near: '最近', nominal: '名义', far: '最远' }
export const keyOf = (d: number) => (d === 20 ? 'root20' : 'root32')
export const keyLine = (c: Code) => (c === 'P01' ? 'p01' : 'p02')
export const fields = ['p01near', 'p01far', 'p02near', 'p02far', 'root20', 'root32', 'reserve'] as const
export type Field = (typeof fields)[number]
export const names: Record<Field, string> = {
  p01near: 'P01 近端',
  p01far: 'P01 远端',
  p02near: 'P02 近端',
  p02far: 'P02 远端',
  root20: '小轴交线总偏差',
  root32: '大轴交线总偏差',
  reserve: '两端预留',
}
export const raw = (q: Draft) => ({
  p01near: String(q.p01.near),
  p01far: String(q.p01.far),
  p02near: String(q.p02.near),
  p02far: String(q.p02.far),
  root20: String(q.root20),
  root32: String(q.root32),
  reserve: String(q.reserve),
})
export function parse(text: Record<Field, string>, hold: Ref): Draft | string {
  for (const k of fields) {
    if (!/^\d{1,2}(?:\.\d{1,6})?$/.test(text[k])) return names[k] + ' 需要完整的非负数，最多六位小数。'
    if (k.startsWith('root') && (!/^\d+$/.test(text[k]) || +text[k] < 10 || +text[k] > 60))
      return '交线总偏差取 10 至 60 的整数，单位 μm。'
  }
  if (+text.reserve > 0.5 || !/^\d+(?:\.\d{1,3})?$/.test(text.reserve))
    return '预留取 0 至 0.5 mm，最多三位小数。'
  const p01 = { near: +text.p01near, far: +text.p01far },
    p02 = { near: +text.p02near, far: +text.p02far }
  if ([p01, p02].some((s) => s.near > 29 || s.far > 30 || s.near >= s.far))
    return '近端应小于远端。近端最多 29，远端最多 30 mm。'
  return { hold, root20: +text.root20, root32: +text.root32, reserve: +text.reserve, p01, p02 }
}
export function same(a: Draft, b: Draft) {
  const u = raw(a),
    v = raw(b)
  return match(a.hold, b.hold) && fields.every((k) => u[k] === v[k])
}
function verify(x: unknown): asserts x {
  if (!x) throw Error('量程回执与保持版、试算条件或极限距离不一致。请重开。')
}
const close = (a: number, b: number) => Math.abs(a - b) < 1e-7
const hash = (v: string) => /^[0-9a-f]{64}$/.test(v)
export function saved(item: RecordItem, cmd?: Save) {
  const s = item.form
  verify(
    s.operation === item.ref.id &&
      hash(item.ref.seal) &&
      hash(item.sha256) &&
      hash(s.expected) &&
      item.revision >= 1 &&
      item.revision <= item.latest.revision
  )
  verify(
    (item.revision === 1) === (s.base === null) &&
      (item.revision === item.latest.revision) === match(item.ref, item.latest)
  )
  if (cmd)
    verify(
      s.operation === cmd.operation &&
        s.note === cmd.note &&
        match(cmd.base, s.base) &&
        cmd.expected === s.expected &&
        same(cmd.spec, s.spec)
    )
}
export const state = (x: number): Status => (x < -1e-6 ? 'outside' : x <= 1e-6 ? 'edge' : 'inside')
function compare(t: Test, lo: number, hi: number) {
  const x = Math.min(lo, hi)
  verify(close(t.margin, x) && t.state === state(t.margin) && t.side === (lo < hi ? 'near' : 'far'))
}
function evaluation(e: Evaluation, c: Bound, values: number[], extra = 0) {
  const [a, b] = values,
    [lo, hi] = c.interval,
    z = c.poses.nominal.reading
  compare(e.nominal, z - a, b - z)
  compare(e.full, lo - a, b - hi)
  compare(e.net, lo - (a + extra), b - extra - hi)
  verify(close(e.sides[0], lo - a - extra) && close(e.sides[1], b - hi - extra))
}
function bounds(c: Bound, b: Batch, um: number) {
  verify(
    c.corners === 16 && c.rootUm === um && c.axisOk === Math.min(c.axisMargin, c.seatMargin) > 1e-11
  )
  for (const k of ends) {
    const t = c.poses[k],
      sign = k === 'near' ? 1 : k === 'far' ? -1 : 0
    verify(
      close(t.d, b.diameter + sign * 0.1) &&
        close(t.beta, b.angle / 2 - sign * 0.02) &&
        close(t.root, b.height + (sign * um) / 1000) &&
        close(t.offset, -sign * b.mount)
    )
    verify(
      close(t.z, t.root + t.d / 2 / Math.sin((t.beta * Math.PI) / 180)) &&
        close(t.x, (t.d / 2) * Math.cos((t.beta * Math.PI) / 180))
    )
    verify(
      close(t.hitX, Math.sqrt((t.d / 2) ** 2 - (63 - t.z) ** 2)) &&
        close(t.physical, 22 - t.hitX) &&
        close(t.reading, t.physical + t.offset)
    )
    if (sign)
      verify(
        t.contributions?.length === 4 &&
          close(
            t.contributions.reduce((a, b) => a + b, c.poses.nominal.reading),
            t.reading
          )
      )
  }
  const { near: n, far: f } = c.poses
  verify(
    close(c.interval[0], n.reading) &&
      close(c.interval[1], f.reading) &&
      close(c.axisMargin, Math.min(f.z - 59.9, 60.1 - n.z))
  )
  verify(
    close(c.heights[0], f.z) &&
      close(c.heights[1], n.z) &&
      close(c.contacts[0], f.x) &&
      close(c.contacts[1], n.x)
  )
  verify(
    c.critical === (f.z - 59.9 <= 60.1 - n.z ? 'far' : 'near') &&
      c.limitUm === Math.floor((c.axisMargin + um / 1000 - 1e-11) * 1000)
  )
}
export function checked(data: Data, parent: Holding, assembly: Assembly, req: Request) {
  const { preview, record, advice } = data,
    r = preview.report,
    q = r.spec,
    h = assembly.report,
    s = r.source
  verify(
    hash(preview.fingerprint) &&
      r.format === 'cad-design/M12-metrology-1' &&
      r.qualified === false &&
      r.production === false &&
      r.pending.includes('uncertainty') &&
      r.pending.includes('release')
  )
  verify(
    match(data.parent.ref, parent.ref) &&
      match(q.hold, parent.ref) &&
      match(s.hold, parent.ref) &&
      s.sha256 === parent.sha256 &&
      s.revision === parent.revision &&
      assembly.fingerprint === parent.form.expected
  )
  verify(
    match(s.mount, h.spec.mount) &&
      match(s.mechanism, h.mechanism) &&
      match(s.review, h.review) &&
      s.meter.status === h.meter.status &&
      close(s.meter.currentMargin, h.meter.currentMargin)
  )
  verify(
    typeof parse(raw(q), s.hold) !== 'string' &&
      typeof data.outdated === 'boolean' &&
      [30, 32].includes(s.root)
  )
  if (record) {
    saved(record)
    verify(match(record.form.spec.hold, s.hold))
  }
  if ('identity' in req) {
    verify(!req.identity || record?.ref.id === req.identity)
    if (record) verify(same(q, record.form.spec) && record.form.expected === preview.fingerprint)
    else
      verify(
        q.root20 === s.root &&
          q.root32 === s.root &&
          q.reserve === 0 &&
          codes.every(
            (k, i) =>
              q[keyLine(k)].near === r.states[0].lines[i].trial[0] &&
              q[keyLine(k)].far === r.states[0].lines[i].trial[1]
          )
      )
  } else {
    verify(
      !data.outdated &&
        match(req.base, record?.ref ?? null) &&
        (!record || match(record.latest, record.ref))
    )
    if (!req.intent || ['guard', 'clarify'].includes(advice.kind)) verify(same(q, req.spec))
    else
      verify(
        ['original', 'inherited', 'plan', 'nominal', 'translate', 'window', 'root', 'restore'].includes(
          advice.kind
        )
      )
  }
  verify(r.states.length === 2 && r.recommend.length === 2)
  const prev = 'spec' in req ? req.spec : q,
    changed = ['p01', 'p02'].filter((k) => {
      const key = k as 'p01' | 'p02'
      return prev[key].near !== q[key].near || prev[key].far !== q[key].far
    })
  for (const key of ['root20', 'root32', 'reserve'] as const) if (prev[key] !== q[key]) changed.push(key)
  const affected = r.states.flatMap((b) =>
    codes
      .filter((c) => [keyLine(c), keyOf(b.diameter), 'reserve'].some((k) => changed.includes(k)))
      .map((c) => b.diameter + '-' + c)
  )
  verify(advice.changed.join() === changed.join() && advice.affected.join() === affected.join())
  verify(
    r.modified.join() ===
      r.states
        .filter((b) => q[keyOf(b.diameter)] !== s.root)
        .map((b) => b.diameter)
        .join()
  )
  if (advice.kind === 'root') verify(changed.length <= 1 && changed.every((k) => k.startsWith('root')))
  if (advice.kind === 'window') verify(changed.length <= 1 && changed.every((k) => k.startsWith('p0')))
  if (['translate', 'nominal', 'original'].includes(advice.kind))
    verify(changed.every((k) => k.startsWith('p0')))
  if (advice.kind === 'plan')
    verify(
      r.recommend.every(
        (o) => o.span[0] === q[keyLine(o.code)].near && o.span[1] === q[keyLine(o.code)].far
      )
    )
  const scores: number[] = []
  let min = -Infinity,
    max = Infinity
  r.states.forEach((b, i) => {
    const orig = h.states.find((v) => v.diameter === b.diameter)
    verify(
      b.diameter === (i === 0 ? 20 : 32) &&
        orig &&
        orig.interface.land === b.land &&
        orig.interface.datum === b.datum &&
        orig.interface.side === b.side
    )
    verify(
      hash(b.heldSha256) &&
        b.mount === 0.1 &&
        b.angle === 110 &&
        b.height === (i ? 40.47 : 47.79) &&
        b.lines.length === 2
    )
    bounds(b.chain, b, q[keyOf(b.diameter)])
    bounds(b.original, b, s.root)
    b.lines.forEach((l, j) => {
      const ref = orig.work.beams[j],
        w = q[keyLine(l.code)]
      verify(
        l.code === codes[j] &&
          l.code === ref.code &&
          close(l.gap, ref.gap) &&
          l.edgeMargin > 0 &&
          ref.point.every((n, i) => close(n, l.point[i])) &&
          ref.origin.every((n, i) => close(n, l.origin[i])) &&
          l.trial[0] === r.states[0].lines[j].trial[0] &&
          l.trial[1] === r.states[0].lines[j].trial[1] &&
          l.gap >= 0.5 &&
          l.origin[0] === 22 &&
          l.origin[1] === 2 * j &&
          l.origin[2] === 63
      )
      verify(
        close(l.point[0], b.chain.poses.nominal.hitX) &&
          l.point[1] === l.origin[1] &&
          l.point[2] === 63 &&
          l.test[0] === w.near &&
          l.test[1] === w.far
      )
      verify(
        l.window[0] === (j ? 6 : 3) &&
          l.window[1] === (j ? 10 : 7) &&
          l.distance.every((x, k) => close(x, b.original.interval[k]))
      )
      evaluation(l.fixed, b.original, l.window)
      evaluation(l.upstream, b.original, l.trial)
      evaluation(l.originalTolerance, b.original, l.test, q.reserve)
      evaluation(l.candidate, b.chain, l.test, q.reserve)
      scores.push(l.candidate.net.margin)
      min = Math.max(min, b.chain.interval[1] + q.reserve - l.window[1])
      max = Math.min(max, b.chain.interval[0] - q.reserve - l.window[0])
    })
  })
  verify(
    r.axisOk === r.states.every((b) => b.chain.axisOk) &&
      close(r.margin, Math.min(...scores)) &&
      r.coverage === state(r.margin) &&
      r.distanceOnly === (r.axisOk && r.coverage === 'inside')
  )
  verify(
    r.originalFits ===
      r.states.every((b) => b.lines.every((l) => l.originalTolerance.net.state === 'inside')) &&
      close(r.shift[0], min) &&
      close(r.shift[1], max) &&
      r.shiftFits === max - min > 2e-6
  )
  for (const [i, row] of r.recommend.entries()) {
    const line = r.states[0].lines[i]
    verify(row.code === codes[i])
    for (const [which, pair] of [
      ['chain', row.span],
      ['original', row.unchanged],
    ] as const) {
      const lo = Math.min(...r.states.map((b) => b[which].interval[0])) - q.reserve,
        hi = Math.max(...r.states.map((b) => b[which].interval[1])) + q.reserve
      verify(
        pair[0] === Math.min(line.window[0], Math.floor((lo - 2e-6) * 1000) / 1000) &&
          pair[1] === Math.max(line.window[1], Math.ceil((hi + 2e-6) * 1000) / 1000)
      )
    }
  }
  const tip = r.selected,
    v = r.states.find((b) => b.diameter === tip.diameter),
    test = v?.lines.find((l) => l.code === tip.code)?.candidate.net
  verify(
    v &&
      test &&
      (r.axisOk
        ? tip.kind === 'distance' && close(test.margin, r.margin) && tip.pose === test.side
        : tip.kind === 'height' && !v.chain.axisOk && tip.pose === v.chain.critical)
  )
}
