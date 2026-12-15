import type { MeshData } from './model'
import type { Exercise } from './practiceData'
import type { Ref } from './recordStudy'
import type { Land, End, Shaft, Study, Reading } from './shaftStudy'
import type { Result, Trial, Trace } from './windowStudy'

type Spec = {
  sha256: string
  size: number
  brief: string
  pick: { basis: string; target: string | null; end: string | null } | null
  requiredPitch: number | null
}
export type Query = {
  parts: Spec[]
  pitch: number
  microns: number
  screen: boolean
  oneStop: boolean
  extension: number
  declined: boolean
}
export const defaults = {
  pitch: 22,
  microns: 30,
  screen: false,
  oneStop: false,
  extension: 0,
  declined: false,
}
export type Issue = {
  stage: string
  code: string
  diameter: number | null
  ray: string | null
  item: string
}
type Beam = Pick<Trace, 'code' | 'distance' | 'trial' | 'window' | 'coverage' | 'fixed'> &
  Pick<Reading, 'hit' | 'name' | 'length' | 'edgeMargin'>
export type State = {
  diameter: 20 | 32
  source: string
  basis: string
  axis: string
  terms: { side?: string; reach?: number; land?: string }
  end: End
  land: Land | null
  cut: Trial['cut']
  placement: Study['placement']
  beams: Beam[]
  reach: number | null
  midY: number | null
  slack: number | null
  limits: number[] | null
  geometry: null | { ok: boolean; area: number }
  option: null | {
    reason: string
    limits: number[] | null
    lower: { name: string }
    upper: { name: string }
  }
  problems: Issue[]
}
export type Decision = {
  outcome: 'range' | 'conditional' | 'blocked'
  first: Issue | null
  faults: Issue[]
  stop: 'shared' | 'separate' | 'unresolved'
  shared: number | null
  intersection: number[] | null
  heightDifference: number
  range: {
    diameter: number
    ray: string
    far: number
    required: number
    distance: number
    shift: number[]
    suggestion: number | null
    currentMargin: number
    status: 'original' | 'declined' | 'trial'
  }
}
export type Proof = {
  report: { query: Query; states: State[]; decision: Decision; format: string; provisional: true }
  fingerprint: string
  confirm: string[]
}
export type View = { part: Shaft; result: Result; scene: Study; stop: MeshData | null }
export type Preview = Proof & { data: Exercise; views: View[] }
export type Row = {
  revision: number
  ref: Ref
  title: string
  outcome: Decision['outcome']
  created: string
  series: string
}
export type Save = {
  query: Query
  expected: string
  confirm: string[]
  operation: string
  decision: 'study'
  base: Ref | null
  title: string
}
export type RecordItem = Row & { proof: Proof; form: Save; latest: Ref & { revision: number } }
export const titles = { range: '量程不足或临界', blocked: '有条件待解决', conditional: '试算覆盖' }
export const names: Record<string, string> = {
  head: '检测头',
  base: '基座',
  seat: '支承',
  carrier: '安装架',
  stop: '止挡',
  screen: '试挡片',
  shaft: '工件',
}
export const mm = (n: number, places = 6) => String(+n.toFixed(places))
export const span = (a: number[] | null) => (a ? a.map((v) => mm(v)).join(' 至 ') : '无交集')
export function reason(f: Issue) {
  const detail: Record<string, string> = {
    pitch: '安装孔距不符',
    land: '需指定测量段',
    height: '轴高超限',
    screen: '先碰到挡片',
    outside: '超出量程',
    edge: '量程临界',
    contact: '实体接触异常',
    support: '台肩或支承冲突',
    short: '轴段放不下两条测线',
    wrong: '未可靠命中所选段',
    split: '同一止挡无法覆盖',
    budget: '定位余量不足',
    order: '极限下段序失效',
    locked: '固定外伸超出可用区间',
    travel: '行程不足',
    invalid: '无有效位置',
    grid: '外伸无可编程值',
  }
  return [
    f.diameter ? 'Ø' + f.diameter : '两批',
    f.ray,
    f.stage === 'stop' && f.code === 'outside' ? '外伸超限' : (detail[f.code] ?? '需复核定位'),
  ]
    .filter(Boolean)
    .join(' · ')
}

const sha = (s: string) => /^[a-f0-9]{64}$/.test(s)
export const uid = (s: string) => /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(s)
export function equal(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (
    !a ||
    !b ||
    typeof a !== 'object' ||
    typeof b !== 'object' ||
    Array.isArray(a) !== Array.isArray(b)
  )
    return false
  const aa = a as Record<string, unknown>,
    bb = b as Record<string, unknown>
  return (
    Object.keys(aa).length === Object.keys(bb).length &&
    Object.keys(aa).every((k) => Object.hasOwn(bb, k) && equal(aa[k], bb[k]))
  )
}
export function checkProof(p: Proof, q: Query) {
  const r = p.report,
    d = r.decision
  const fail = () => {
    throw Error('两批工件、定位或性能条件已变，请再次复核。')
  }
  if (
    r.format !== 'cad-design/M12-batches-1' ||
    !r.provisional ||
    !equal(q, r.query) ||
    q.parts.length !== 2 ||
    !sha(p.fingerprint) ||
    p.confirm.length !== 2 ||
    !p.confirm.every(sha) ||
    r.states.length !== 2 ||
    r.states
      .map((s) => s.diameter)
      .sort()
      .join() !== '20,32' ||
    !equal(d.first, d.faults[0] ?? null)
  )
    fail()
  const faults = r.states.flatMap((s) => s.problems)
  const local = d.faults.filter((f) => f.diameter !== null)
  if (!faults.every((f) => local.some((g) => equal(g, f))) || faults.length !== local.length) fail()
  const ready = !d.faults.some((f) => f.stage !== 'range')
  if (
    d.outcome !== (!ready ? 'blocked' : d.faults.length ? 'range' : 'conditional') ||
    (!ready && d.range.suggestion !== null) ||
    d.range.status !== (q.declined ? 'declined' : q.extension ? 'trial' : 'original')
  )
    fail()
  const beams = r.states.flatMap((s) => s.beams)
  if (
    Math.abs(d.range.currentMargin - Math.min(...beams.map((b) => b.coverage.margin))) > 1e-9 ||
    Math.abs(d.range.required - Math.max(...beams.map((b) => b.distance[1] - b.window[1]))) > 1e-9
  )
    fail()
  if (
    d.range.suggestion !== null &&
    d.range.suggestion !== Math.ceil((d.range.required + 2e-6) * 1000) / 1000
  )
    fail()
  if (d.stop === 'shared' && (d.shared === null || r.states[0].end.side !== r.states[1].end.side)) fail()
  r.states.forEach((s, i) => {
    const a = q.parts[i]
    if (
      s.source !== a.sha256 ||
      !sha(s.basis) ||
      !s.end ||
      s.beams.length !== 2 ||
      (a.pick &&
        (a.pick.basis !== s.basis ||
          (a.pick.target && s.land?.key !== a.pick.target) ||
          (a.pick.end && a.pick.end !== s.end.key))) ||
      (d.stop === 'shared' &&
        (s.reach !== d.shared ||
          s.reach === null ||
          !s.limits ||
          s.reach < s.limits[0] ||
          s.reach > s.limits[1])) ||
      (ready && (!s.land || !s.geometry?.ok || !s.cut.ok || s.slack === null || s.slack < 0))
    )
      fail()
    s.beams.forEach((b, j) => {
      const margin = Math.min(b.distance[0] - b.window[0], b.window[1] + q.extension - b.distance[1])
      if (
        b.code !== (j ? 'P02' : 'P01') ||
        !equal(b.trial, [b.window[0], b.window[1] + q.extension]) ||
        Math.abs(b.coverage.margin - margin) > 1e-9 ||
        b.coverage.state !== (margin < -1e-6 ? 'outside' : margin <= 1e-6 ? 'edge' : 'inside') ||
        (ready && (b.hit !== 'target' || b.name !== s.land?.name)) ||
        (d.outcome === 'conditional' && b.coverage.state !== 'inside')
      )
        fail()
    })
  })
}
export function checkView(x: Preview, q: Query, base?: RecordItem) {
  checkProof(x, q)
  if (
    x.views.length !== 2 ||
    (base &&
      (!equal(base.proof.report, x.report) ||
        x.fingerprint !== base.proof.fingerprint ||
        !equal(base.proof.confirm, x.confirm)))
  )
    throw Error('本次复算与记录不同，请核实版本。')
  x.views.forEach(({ part, scene, result, stop }, i) => {
    const s = x.report.states[i]
    if (
      part.sha256 !== s.source ||
      part.basis !== s.basis ||
      part.part.axis !== s.axis ||
      part.diameter !== s.diameter ||
      !equal(scene.placement, s.placement) ||
      !equal(scene.target, s.land) ||
      !equal(scene.datum, s.end) ||
      !equal(s.cut, result.trial.cut) ||
      scene.request.pitch !== q.pitch ||
      scene.request.delta !== q.extension ||
      !!stop !== !!s.geometry ||
      scene.rays.some((b, j) => b.hit !== s.beams[j].hit || b.length !== s.beams[j].length)
    )
      throw Error('视图与所选工况不一致，请重新载入。')
  })
}
export function checkRecord(a: RecordItem, id: string, cmd?: Save) {
  if (
    !uid(id) ||
    !sha(a.ref.seal) ||
    a.ref.id !== id ||
    a.form.operation !== id ||
    a.form.decision !== 'study' ||
    a.form.expected !== a.proof.fingerprint ||
    !equal(a.form.confirm, a.proof.confirm) ||
    a.title !== a.form.title ||
    a.revision < 1 ||
    a.latest.revision < a.revision ||
    (a.latest.revision === a.revision && a.latest.id !== id) ||
    (cmd && !equal(cmd, a.form)) ||
    a.proof.report.states.some((s) => !s.land)
  )
    throw Error('评审记录与确认内容不一致，请刷新列表。')
  checkProof(a.proof, a.form.query)
}
