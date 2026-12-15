import type { Ref } from './recordStudy'
import type { Result as Assembly } from './holdingStudy'
import type { Beam, Code, Data, End, RecordItem, Result } from './metrologyStudy'

export type Dia = 20 | 32
export const parts = {
  shaft: '工件',
  seat: 'V 形支承',
  head: '测头',
  jaw: '止挡',
  pad: '上压杆',
  end: '端杆',
  bridge: '桥板',
  base: '基座',
  carrier: '安装架',
  frame: '端架',
}
export type Part = keyof typeof parts
export type Mode = 'installed' | 'local' | 'section'
export type Focus = { d: Dia; part: Part; code: Code; pose: End; mode: Mode }
export type Query = { meter: Ref; target: Dia; line: Code; intent: string }
type Source = 'review' | 'mechanism' | 'mount' | 'hold' | 'meter'
export const steps: Record<Source, string> = {
  review: '工位评审',
  mechanism: '机械详设',
  mount: '支承安装',
  hold: '工件保持',
  meter: '量程评审',
}
type Test = Beam['candidate']['net']
type Track = {
  diameter: Dia
  rootChanged: boolean
  axisBefore: number
  axisAfter: number
  affected: boolean
  seat: 'redesign' | 'verify' | 'same'
  contactReview: boolean
  lines: {
    code: Code
    from: Test
    to: Test
    source: Test
    physical: Test
    reasons: string[]
    action: string
    changed: boolean
    gap: number
  }[]
}
type Angle = {
  angle: number
  interval: number[]
  contacts: number[]
  grid: number[]
  flank: boolean
  possible: boolean
}
type Kind = 'root' | 'reserve' | 'original' | 'offer' | 'window' | 'explain'
export type Reason = {
  format: string
  query: Query
  kind: Kind
  basis: string
  after: Result
  hardpoints: { fixed: boolean; common: boolean }
  originalCoverage: string
  physicalCoverage: string
  physicalMargin: number
  physicalFocus: [Dia, Code, End, number]
  states: Track[]
  affected: string[]
  screen: { common: number[]; windows: Record<string, Angle[]>; increment: number; qualified: false }
  primary: 'height' | 'coverage' | 'physical' | 'method'
  focus: [Dia, Code, End, Part]
  pending: string[]
  canTry: boolean
  accepted: false
  modifiedBodies: string[]
  qualified: false
  production: false
}
export type Reply = {
  kind: Kind | 'guard' | 'clarify'
  reply: string
  analysis: null | { fingerprint: string; report: Reason }
}
export type Command = { query: Query; expected: string; operation: string }
export type Note = { ref: Ref; created: string; form: Command; sha256: string }
type Layer = {
  name: Source
  ref: Ref
  revision: number
  latest: Ref & { revision: number }
  expected: string
  note: string
}
export type Station = {
  project: {
    title: string
    series: string
    briefs: string[]
    history: Layer[]
    created: string
    locked: boolean
  }
  assembly: Assembly
  boxes: Record<string, Record<string, number[]>>
  notes: Note[]
  selected: Reply | null
  data: Data & { record: RecordItem }
}
export type Row = {
  title: string
  series: string
  locked: boolean
  ref: Ref
  versions: number[]
  note: string
  time: string
}
export type Page = { items: Row[]; before: string | null }

export function match(a: Ref, b: Ref) {
  return a.id === b.id && a.seal === b.seal
}
export const valid = (s: string) => /^[0-9a-f]{64}$/.test(s)
export const uid = (s: string) => /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(s)
export const token = (p: Ref) => uid(p.id) && valid(p.seal)
const equal = (a: number, b: number) => Math.abs(a - b) < 1e-8
function assert(x: unknown): asserts x {
  if (!x) throw Error('工位依据、变更或目标位置不一致。请重开核对。')
}
const compare = (a: Test, b: Test) =>
  a.state === b.state && a.side === b.side && equal(a.margin, b.margin)
export function validateNote(n: Note, owner: Ref, cmd?: Command) {
  const q = n.form.query
  assert(
    match(q.meter, owner) &&
      token(n.ref) &&
      n.form.operation === n.ref.id &&
      valid(n.sha256) &&
      valid(n.form.expected)
  )
  if (cmd)
    assert(
      cmd.operation === n.ref.id &&
        cmd.expected === n.form.expected &&
        q.line === cmd.query.line &&
        q.target === cmd.query.target &&
        q.intent === cmd.query.intent
    )
}
export function verify(w: Station, id: string, seal: string | null, note: Ref | null) {
  const p = w.project,
    item = w.data.record,
    r = w.data.preview.report,
    s = r.source
  assert(
    item.ref.id === id &&
      (!seal || item.ref.seal === seal) &&
      w.assembly.fingerprint === w.data.parent.form.expected
  )
  assert(p.history.length === 5 && p.briefs.length === 2 && uid(p.series))
  p.history.forEach((h, i) => {
    assert(
      h.name === Object.keys(steps)[i] &&
        token(h.ref) &&
        match(h.ref, [s.review, s.mechanism, s.mount, s.hold, item.ref][i])
    )
    assert(
      h.revision >= 1 &&
        h.latest.revision >= h.revision &&
        match(h.ref, h.latest) === (h.latest.revision === h.revision) &&
        valid(h.expected)
    )
  })
  assert(
    p.history[4].expected === w.data.preview.fingerprint &&
      p.history[3].expected === w.assembly.fingerprint
  )
  assert(
    p.locked === (w.data.outdated || !match(item.ref, item.latest)) &&
      p.locked === p.history.some((h) => !match(h.ref, h.latest))
  )
  for (const b of r.states) {
    const d = String(b.diameter),
      box = w.boxes[d],
      v = w.assembly.views[d]
    assert(Object.keys(v).length === 24 && Object.keys(box).length === 24)
    for (const key of Object.keys(parts))
      assert(v[key] && box[key].length === 6 && box[key].every(Number.isFinite))
    const spot = w.assembly.report.states.find((a) => a.diameter === b.diameter)!.interface
    assert(
      Math.abs(box.shaft[1] - spot.limits[0]) < 0.0001 &&
        Math.abs(box.shaft[4] - spot.limits[1]) < 0.0001
    )
    assert(Math.abs((box.shaft[2] + box.shaft[5]) / 2 - b.chain.poses.nominal.z) < 0.0001)
  }
  w.notes.forEach((n) => validateNote(n, item.ref))
  if (note) {
    const n = w.notes.find((x) => match(note, x.ref))
    assert(n && w.selected?.analysis?.fingerprint === n.form.expected)
    checkAnswer(w, n.form.query, w.selected)
  } else assert(w.selected === null)
}
export function checkAnswer(w: Station, q: Query, a: Reply) {
  assert(match(w.data.record.ref, q.meter))
  if (!a.analysis) {
    assert(a.kind === 'guard' || a.kind === 'clarify')
    return
  }
  const r = a.analysis.report,
    before = w.data.preview.report,
    after = r.after.report
  assert(
    valid(a.analysis.fingerprint) &&
      r.format === 'cad-design/M12-impact-1' &&
      r.basis === w.data.preview.fingerprint &&
      r.kind === a.kind
  )
  assert(
    match(q.meter, r.query.meter) &&
      q.line === r.query.line &&
      q.target === r.query.target &&
      q.intent === r.query.intent
  )
  assert(
    !r.accepted &&
      !r.qualified &&
      !r.production &&
      !r.modifiedBodies.length &&
      r.pending.includes('release') &&
      r.pending.includes('measurand')
  )
  assert(!r.screen.qualified && r.screen.increment === 0.01 && r.states.length === 2)
  const touched: string[] = [],
    margins: number[] = []
  for (const [i, t] of r.states.entries()) {
    const x = before.states[i],
      y = after.states[i],
      root = x.chain.rootUm !== y.chain.rootUm
    assert(t.diameter === x.diameter && t.diameter === y.diameter && x.heldSha256 === y.heldSha256)
    assert(
      t.rootChanged === root &&
        t.contactReview === root &&
        equal(t.axisBefore, x.chain.axisMargin) &&
        equal(t.axisAfter, y.chain.axisMargin)
    )
    assert(t.seat === (!y.chain.axisOk ? 'redesign' : root ? 'verify' : 'same') && t.lines.length === 2)
    t.lines.forEach((l, j) => {
      const u = x.lines[j],
        v = y.lines[j]
      const reasons = [
        ...(root ? ['root'] : []),
        ...(u.test.join() !== v.test.join() ? ['window'] : []),
        ...(before.spec.reserve !== after.spec.reserve ? ['reserve'] : []),
      ]
      assert(
        l.code === v.code &&
          compare(l.from, u.candidate.net) &&
          compare(l.to, v.candidate.net) &&
          compare(l.source, u.fixed.full)
      )
      assert(
        l.changed === !compare(l.from, l.to) &&
          l.reasons.join() === reasons.join() &&
          equal(l.gap, v.gap)
      )
      assert(l.action === (!reasons.length ? 'none' : l.to.state === 'inside' ? 'check' : 'coordinate'))
      if (reasons.length) touched.push(t.diameter + '-' + l.code)
      const lo = y.chain.interval[0] - v.window[0],
        hi = v.window[1] - y.chain.interval[1]
      assert(
        equal(l.physical.margin, Math.min(lo, hi)) && l.physical.side === (lo < hi ? 'near' : 'far')
      )
      margins.push(l.physical.margin)
    })
    assert(t.affected === t.lines.some((l) => !!l.reasons.length))
    const angles = r.screen.windows[t.diameter]
    assert(angles.length === 4)
    angles.forEach((o, j) => {
      assert(o.angle === [90, 100, 110, 120][j] && o.possible === (o.flank && o.grid.length > 0))
      assert(o.flank === (o.contacts[0] > 5.5 && o.contacts[1] < 12))
      const min = Math.floor(o.interval[0] * 100) + 1,
        max = Math.ceil(o.interval[1] * 100) - 1
      assert(
        o.grid.length === Math.max(0, max - min + 1) && o.grid.every((n, k) => equal(n, (min + k) / 100))
      )
    })
  }
  const common = r.screen.windows[20]
    .filter((v, i) => v.possible && r.screen.windows[32][i].possible)
    .map((v) => v.angle)
  assert(
    r.screen.common.join() === common.join() &&
      touched.join() === r.affected.join() &&
      r.canTry === touched.length > 0
  )
  assert(equal(Math.min(...margins), r.physicalMargin) && equal(r.physicalFocus[3], r.physicalMargin))
  const [dia, ray, pose] = r.physicalFocus
  const target = r.states.find((t) => t.diameter === dia)?.lines.find((l) => l.code === ray)?.physical
  assert(target && target.side === pose && equal(target.margin, r.physicalMargin))
  const expected =
    r.physicalMargin < -0.000001 ? 'outside' : r.physicalMargin > 0.000001 ? 'inside' : 'edge'
  assert(r.physicalCoverage === expected)
  assert(
    r.primary ===
      (!after.axisOk
        ? 'height'
        : !after.distanceOnly
          ? 'coverage'
          : expected !== 'inside'
            ? 'physical'
            : 'method')
  )
  assert(
    r.pending.includes('process') === !after.axisOk &&
      r.pending.includes('metrology') === (expected !== 'inside' || after.coverage !== 'inside')
  )
  assert(['far', 'near', 'nominal'].includes(r.focus[2]))
  if (r.kind === 'explain') assert(r.focus.join() === [q.target, q.line, 'nominal', 'shaft'].join())
  else if (!after.axisOk)
    assert(r.focus.join() === [after.selected.diameter, 'P01', after.selected.pose, 'seat'].join())
  else {
    const byMargin = r.states
      .flatMap((t) =>
        t.lines.filter((l) => l.reasons.length || !touched.length).map((l) => ({ d: t.diameter, l }))
      )
      .sort((a, b) => a.l.to.margin - b.l.to.margin)
    const { d, l } = byMargin[0]
    assert(r.focus.join() === [d, l.code, l.to.side, 'head'].join())
  }
  assert(
    (r.primary === 'height') === !after.axisOk &&
      [20, 32].includes(r.focus[0]) &&
      ['P01', 'P02'].includes(r.focus[1]) &&
      Object.hasOwn(parts, r.focus[3])
  )
}
export function focusParam(params: URLSearchParams, initial: Focus): Focus {
  const d = Number(params.get('d')),
    name = params.get('object') ?? '',
    line = params.get('ray'),
    end = params.get('pose'),
    mode = params.get('view')
  return {
    d: d === 20 || d === 32 ? d : initial.d,
    part: Object.hasOwn(parts, name) ? (name as Part) : initial.part,
    code: line === 'P01' || line === 'P02' ? line : initial.code,
    pose: end === 'near' || end === 'far' || end === 'nominal' ? end : initial.pose,
    mode: mode === 'local' || mode === 'section' || mode === 'installed' ? mode : initial.mode,
  }
}
export function address(base: string, ref?: Ref, focus?: Focus, note?: Ref) {
  let s = base + '&takeover=' + (ref ? encodeURIComponent(ref.id) : '')
  if (ref) s += '&basis=' + encodeURIComponent(ref.seal)
  if (focus)
    s +=
      '&d=' +
      focus.d +
      '&object=' +
      focus.part +
      '&ray=' +
      focus.code +
      '&pose=' +
      focus.pose +
      '&view=' +
      focus.mode
  if (note) s += '&notice=' + encodeURIComponent(note.id) + '&stamp=' + encodeURIComponent(note.seal)
  return s
}
