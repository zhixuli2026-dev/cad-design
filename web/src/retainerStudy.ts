import type { Design as Source, Request as FenceRequest } from './fenceStudy'
import type { MeshData } from './model'

export const fields = {
  length: ['杆长', 8, 16, 11],
  diameter: ['套筒外径', 11, 18, 13],
  setback: ['台面退让', 0, 20, 12],
  drop: ['下方净深', 12, 50, 33],
  advance: ['可用行程', 0, 5, 3],
  spread: ['夹口偏差', 0, 500, 200],
  relief: ['单端无效段', 0, 2, 0.6],
} as const
export type Key = keyof typeof fields
export const keys = Object.keys(fields) as Key[]
export type Setup = Record<Key, number> & { drive: 'separate' | 'together'; thread: boolean }
export type Ask = { parent: { request: FenceRequest; expected: string }; setup: Setup }
export function initial(source: Source): Ask {
  return {
    parent: { request: source.report.request, expected: source.fingerprint },
    setup: {
      ...(Object.fromEntries(keys.map((k) => [k, fields[k][3]])) as Record<Key, number>),
      drive: 'separate',
      thread: true,
    },
  }
}
export const steps = {
  outside: '夹口退开',
  sliding: '向内滑入',
  seated: '止挡落位',
  approach: '引入套筒',
  ready: '对准螺钉',
  socket: '套入六角头',
  turn: '旋进中点',
  touch: '平端贴底',
  withdraw: '退出六角头',
  away: '移走套筒',
  parked: '工具移开',
  work: '工件靠挡',
}
const reversed = {
  outside: '止挡取出',
  sliding: '向外滑出',
  seated: '准备取出止挡',
  approach: '移走套筒',
  ready: '退出六角头',
  socket: '螺钉退开',
  turn: '旋退中点',
  touch: '套入六角头',
  withdraw: '对准螺钉',
  away: '引入套筒',
  parked: '准备松开',
  work: '先移开工件',
}
export type Frame = {
  stage: keyof typeof steps
  drivers: number[]
  advance: number[]
  withdraw: number
  slide: number
  toolSlide: number
}
export function label(p: Frame, reverse = false) {
  return (
    (p.drivers.length ? p.drivers.map((i) => 'AB'[i]).join(' + ') + ' · ' : '') +
    (reverse ? reversed : steps)[p.stage]
  )
}
export const titles = {
  lip: '下唇与台面',
  head: '六角头与台面',
  bodyFloor: '螺钉与下界',
  entry: '滑入让位',
  neck: '头部余隙',
  engagement: '有效接合',
  travel: '旋进行程',
  wall: '套筒与台面',
  adjacent: '邻位间距',
  floor: '套筒与下界',
}
export const reasons = {
  thread: '现有底孔还不能保持螺钉',
  lip: '下唇与台面空间不足',
  head: '六角头转动受限',
  bodyFloor: '螺钉触及下方边界',
  entry: '压紧端妨碍套入',
  neck: '杆长不足，头部余隙不够',
  engagement: '有效接合长度不足',
  travel: '旋进行程不足',
  wall: '套筒被台面挡住',
  adjacent: '套筒与邻位间距不足',
  floor: '套筒没有退出空间',
}
type Row = {
  id: keyof typeof titles
  actual: number
  required: number
  slack: number
  stage: Frame['stage']
}
export type Report = {
  format: string
  request: Ask
  provisional: true
  sign: number
  datum: string
  land: string
  reach: number
  lead: number
  pitch: number
  park: number
  axes: [number, number][]
  checks: Row[]
  critical: Row['id']
  issues: (keyof typeof reasons)[]
  path: Frame[]
  witness: string[][]
  limits: {
    length: [number, number] | null
    suggested: number | null
    advance: number[]
    gap: number[]
    maxDiameter: number | null
    minSetback: number
    minDrop: number
  }
}
export type Design = {
  report: Report
  fingerprint: string
  meshes: Record<'table' | 'floor' | 'screw' | 'screwTurn' | 'tool' | 'toolTurn' | 'jaw', MeshData>
}
export type Proof = {
  manifest: {
    format: string
    stem: number
    provisional: boolean
    screwCount: number
    sha256: Record<string, string>
  }
  checks: { screws: { area: number; toolToNeighbor: number; toolToDeck: number }[] }
  archive: string
  sha256: string
}

export function values(s: Setup) {
  return Object.fromEntries(keys.map((k) => [k, String(s[k])])) as Record<Key, string>
}
export function valid(k: Key, v: string) {
  const [, a, b] = fields[k]
  return (k === 'spread' ? /^\d+$/ : /^\d+(?:\.\d{1,3})?$/).test(v) && +v >= a && +v <= b
}
export function parse(input: string): Partial<Setup> | undefined {
  const text = input
    .trim()
    .replace(/\s+/g, '')
    .replace(/[。？?]$/, '')
  if (/^(?:改为|改成)?(?:两处)?(?:同时|同步)操作$/.test(text)) return { drive: 'together' }
  if (/^(?:改为|改成)?(?:两处)?(?:依次|分开|分别)操作$/.test(text)) return { drive: 'separate' }
  const m = text.match(
    /^(?:把)?(杆长|套筒外径|台面退让|下方净深|可用行程|单端无效段|夹口偏差)(?:改为|改到|设为)(\d+(?:\.\d+)?)(毫米|mm|微米|μm|um)$/i
  )
  if (!m) return
  const k = keys.find((k) => fields[k][0] === m[1])
  if (!k || !valid(k, m[2]) || (k === 'spread') !== /^(?:微米|μm|um)$/i.test(m[3])) return
  return { [k]: +m[2] }
}
export function belongs(d: Design, q: Ask) {
  const r = d.report,
    s = r.request.setup,
    p = r.request.parent
  const a = p.request,
    b = q.parent.request
  return (
    r.format === 'cad-design/M12-retainer-1' &&
    r.provisional === true &&
    /^[a-f0-9]{64}$/.test(d.fingerprint) &&
    p.expected === q.parent.expected &&
    a.checksum === b.checksum &&
    a.end === b.end &&
    a.access === b.access &&
    a.reach === b.reach &&
    Object.keys(b.trial).every(
      (k) => a.trial[k as keyof typeof a.trial] === b.trial[k as keyof typeof b.trial]
    ) &&
    Object.keys(b.budget).every(
      (k) => a.budget[k as keyof typeof a.budget] === b.budget[k as keyof typeof b.budget]
    ) &&
    [...keys, 'drive', 'thread'].every((k) => s[k as keyof Setup] === q.setup[k as keyof Setup]) &&
    r.path.length === (s.drive === 'separate' ? 20 : 12) &&
    r.path.at(-1)?.stage === 'work' &&
    r.axes.length === 2 &&
    r.checks.length === 10 &&
    r.witness.length === 4
  )
}
export function focus(t: Report) {
  const row = t.checks.find((x) => x.id === (t.issues[0] ?? t.critical))
  return Math.max(
    0,
    t.path.findIndex((p) => p.stage === (row?.stage ?? 'seated'))
  )
}
export async function file(d: Design, p: Proof) {
  const m = p.manifest
  if (
    d.report.issues.length ||
    m.format !== 'cad-design/M12-retainer-candidate-1' ||
    !m.provisional ||
    m.screwCount !== 2 ||
    m.stem !== d.report.request.setup.length ||
    m.sha256['study.json'] !== d.fingerprint
  )
    throw Error('出件条件已变，请重新核对。')
  const raw = Uint8Array.from(atob(p.archive), (c) => c.charCodeAt(0))
  const hash = await crypto.subtle.digest('SHA-256', raw)
  if (Array.from(new Uint8Array(hash), (i) => i.toString(16).padStart(2, '0')).join('') !== p.sha256)
    throw Error('下载摘要不符，已停止。')
  return new Blob([raw], { type: 'application/zip' })
}

export function option(t: Report): { label: string; patch: Partial<Setup> } | undefined {
  const {
    limits: l,
    issues,
    request: { setup: s },
  } = t
  if (!issues.length || !s.thread) return
  if (
    issues.every((k) => k === 'adjacent' || k === 'wall') &&
    l.maxDiameter !== null &&
    l.maxDiameter < s.diameter
  ) {
    const n = Math.floor(l.maxDiameter * 2) / 2
    return { label: '试用套筒外径 ' + n + ' mm', patch: { diameter: n } }
  }
  if (
    issues.every((k) => k === 'neck' || k === 'floor' || k === 'bodyFloor') &&
    l.suggested !== null &&
    s.length !== l.suggested
  ) {
    return { label: '试用杆长 ' + l.suggested + ' mm', patch: { length: l.suggested } }
  }
}
