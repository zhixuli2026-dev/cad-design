import type { Receipt } from './ReceiptBrief'
import type { MeshData } from './model'
import type { Ref } from './recordStudy'
import type { Note } from './takeoverStudy'
export type Views = Record<string, MeshData>
type Chain = {
  axisOk: boolean
  axisMargin: number
  contacts: number[]
  heights: number[]
  poses: { nominal: { z: number } }
}
export type Policy = {
  common: boolean
  angles: { angle: number; interval: number[]; grid: number[] }[]
  grid: number[]
  original: Chain
  small: Chain
  fixedMargin: number
  reference: Ref
  notice: Ref
  text: string
  concept: boolean
  approvedForProduction: false
}
export type Trial = {
  notice: Ref
  base: Ref | null
  height: number
  obstacle: boolean
  authorization: 'allow-split'
}
export type Save = { trial: Trial; expected: string; operation: string; confirm: true; note: string }
export type Item = { ref: Ref; revision: number; created: string; sha256: string; form: Save }
export type Shape = {
  angle: number
  height: number
  origin: number[]
  bores: number[][]
  mountArea: number
  chain: Chain
  lines: { code: string; point: number[]; clearance: number; original: number; trial: number }[]
  oldZ: number
  shiftZ: number
  reach: number
  side: number
  land: string
  datum: string
  mount: { lift: number; lowerBound: number; first: string | null }
  locators: { alternatives: { relieved: { reserve: number } } }
  contacts: Record<string, [string, number]>
  work: { contacts: string[][]; issues: unknown[] }
  trail: {
    draw: number
    release: number
    raise: number
    out: number
    sweep: { part: string; gap: number }[]
  }
  prior: Record<string, number[]>
  bodies: Record<string, number[]>
  changed: string[]
  small: string
  station: string
  issues: string[]
  obstacle: null | {
    box: number[]
    first: number
    entry: { gap: number; volume: number }
    start: { gap: number }
    end: { gap: number }
    mid: { volume: number }
  }
}
export type Result = {
  report: {
    format: string
    trial: Trial
    geometry: Shape
    policy: Policy
    series: string
    production: false
    quantityApproved: false
  }
  view: Views
  fingerprint: string
}
export type Data = {
  receipt?: Receipt
  project: { title: string; series: string; locked: boolean }
  policy: Policy
  history: Item[]
  record: Item | null
  latest: Item | null
  preview: Result | null
  original: Record<string, Views>
}
export function locationFor(note: Note | { ref: Ref }, edition = '') {
  const params = new URLSearchParams(location.search)
  return (
    '?practice=1&records=&insert=' +
    encodeURIComponent(note.ref.id) +
    '&stamp=' +
    encodeURIComponent(note.ref.seal) +
    (params.get('received') ? '&received=' + encodeURIComponent(params.get('received')!) : '') +
    (params.has('cpu') ? '&cpu' : '') +
    (edition ? '&edition=' + encodeURIComponent(edition) : '')
  )
}
export const match = (a: Ref | null, b: Ref | null) =>
  a === b || !!(a && b && a.id === b.id && a.seal === b.seal)
const sha = (s: string) => /^[0-9a-f]{64}$/.test(s)
export function validate(result: Result, input: Trial, data: Data) {
  const { report: r, view } = result
  const g = r.geometry,
    t = r.trial
  const pass = (key: string) => g.contacts[key]?.[0] === 'contact'
  if (
    !sha(result.fingerprint) ||
    r.format !== 'cad-design/M12-rebuild-1' ||
    r.quantityApproved !== false ||
    r.production !== false ||
    r.policy.common ||
    !match(r.policy.notice, data.policy.notice) ||
    !match(r.policy.reference, data.policy.reference) ||
    r.series !== data.project.series ||
    !match(input.notice, t.notice) ||
    !match(t.notice, r.policy.notice) ||
    !match(input.base, t.base) ||
    t.authorization !== 'allow-split' ||
    t.height !== input.height ||
    t.height !== g.height ||
    t.obstacle !== input.obstacle ||
    t.obstacle !== !!g.obstacle ||
    g.angle !== 120 ||
    !data.policy.grid.includes(t.height) ||
    g.changed.join() !== 'pad,seat,shaft' ||
    !g.chain.axisOk ||
    g.chain.axisMargin <= 0 ||
    !sha(g.small) ||
    !sha(g.station) ||
    g.mount.first ||
    g.work.issues.length ||
    !pass('shaft') ||
    !pass('base') ||
    !pass('yoke') ||
    g.lines.length !== 2 ||
    g.lines.some((b) => b.clearance < 0.5) ||
    g.trail.sweep.length !== 2 ||
    g.trail.sweep.some((v) => v.gap < 0.5) ||
    g.trail.release - g.trail.draw < 0.5 ||
    Object.keys(g.bodies).length !== 24 ||
    Object.keys(view).length !== 24 + Number(t.obstacle) ||
    Object.entries(g.bodies).some(
      ([k, v]) =>
        !view[k]?.faces.length ||
        v.length !== 7 ||
        !g.prior[k] ||
        g.changed.includes(k) === (g.prior[k].join() === v.join())
    ) ||
    (g.obstacle
      ? g.issues.join() !== 'exit' ||
        !view.obstacle ||
        g.obstacle.mid.volume <= 0 ||
        g.obstacle.start.gap < 0.5 ||
        g.obstacle.end.gap < 0.5
      : g.issues.length > 0)
  )
    throw Error('支承实体、受保护件或工艺条件与试案不一致。请重开。')
}
export function verify(data: Data, ref: Ref, id: string | null) {
  const p = data.policy,
    r = data.record
  if (
    !match(p.notice, ref) ||
    p.approvedForProduction !== false ||
    p.original.axisOk ||
    !p.small.axisOk ||
    !sha(p.reference.seal) ||
    p.grid.join() !== '41.52,41.53' ||
    Object.keys(data.original['20']).length !== 24 ||
    Object.keys(data.original['32']).length !== 24 ||
    (id && id !== r?.ref.id) ||
    !!r !== !!data.preview ||
    (r &&
      (!sha(r.sha256) ||
        r.form.operation !== r.ref.id ||
        !r.form.confirm ||
        r.form.expected !== data.preview!.fingerprint))
  )
    throw Error('项目或原支承与所选通知不一致。')
  if (r && data.preview) validate(data.preview, r.form.trial, data)
}
