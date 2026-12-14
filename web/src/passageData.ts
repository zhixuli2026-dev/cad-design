import type { Restore } from './datumData'
import type { MeshData } from './model'
import type { SessionView } from './changeData'
import type { Spec, Trial } from './saddleData'

export const axes = ['x', 'y', 'z', 'rx', 'ry', 'rz'] as const
type Axis = (typeof axes)[number]
export const task = '不动横梁和原孔组，怎样让工装退出'
export const defaults = {
  owner: '',
  edition: '',
  instruction: task,
  clearance: '0.1',
  manual: '',
  locked: false,
  x: '0',
  y: '0',
  z: '0',
  rx: '0',
  ry: '0',
  rz: '0',
}
export type Form = typeof defaults
export type Intent = Omit<Form, Axis> & {
  pose: Record<Axis, number> & { base: number; sha256: string }
  parent: string
  source: string
  design: Spec['inputs']
}
export type Handoff = {
  datum?: Restore
  session: SessionView
  plan: Spec
  request: Intent
  reference: string
}
// Keep small solved angles in the decimal notation expected by the placement editor.
export function decimal(value: number) {
  return value !== 0 && Math.abs(value) < 1e-6 ? value.toFixed(16).replace(/0+$/, '') : String(value)
}
export function recall(v?: Intent): Form {
  if (!v) return defaults
  const out = {
    owner: v.owner,
    edition: v.edition,
    manual: v.manual,
    instruction: v.instruction,
    clearance: v.clearance,
    locked: v.locked,
  }
  return { ...defaults, ...out, ...Object.fromEntries(axes.map((k) => [k, decimal(v.pose[k])])) }
}
export function placement(form: Form, source: string, p: Spec, base: number, sha256: string): Intent {
  const { owner, edition, manual, instruction, clearance, locked } = form
  const pose = { base, sha256 } as Intent['pose']
  for (const k of axes) {
    if (
      !/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(form[k].trim()) ||
      Math.abs(+form[k]) > (k.length === 1 ? 1000 : 360)
    )
      throw Error('请核对 ' + k.toUpperCase() + ' 的数值和方向')
    pose[k] = +form[k]
  }
  return {
    owner,
    edition,
    manual,
    instruction,
    clearance,
    locked,
    pose,
    source,
    design: p.inputs,
    parent: p.preview,
  }
}
export function header(req: object) {
  return JSON.stringify(req).replace(
    /[\u007f-\uffff]/g,
    (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0')
  )
}
export function part(key: string) {
  const map: Record<string, string> = {
    wing: '托翼',
    stem: '抓柄',
    jaw0: '−Y 夹指',
    jaw1: '+Y 夹指',
    stop: '定高块',
    carrier: '安装件',
    base: '基座',
    neighbor: '邻件',
    shaft: '轴',
    seat: '座体',
    head: '检测头',
    driver0: '紧固工具 A',
    driver1: '紧固工具 B',
    shank0: '紧固轴 A',
    shank1: '紧固轴 B',
  }
  if (key.startsWith('setting'))
    return (
      (key[7] === '0' ? '左定位块' : '右定位块') +
      ({ land: '台肩', neck: '颈部', upper: '上部' } as Record<string, string>)[key.split('.')[1]]
    )
  return map[key] ?? (key.startsWith('leg-') ? '取轴段 ' + (+key.slice(4) + 1) : key)
}
export type Encounter = {
  name: string
  ties: string[]
  phase: 'withdraw' | 'seat' | 'grip' | 'release'
  progress: [number, number]
  pose: null | { x: number; open: number; status: string; volume: number; zone?: number[] }
}
export function instant(event: Encounter) {
  const v = event.pose
  const d = event.progress[1]
  switch (event.phase) {
    case 'seat':
      return v ? 11 - v.x : 3 + d
    case 'withdraw':
      return 13 + (v?.x ?? d)
    case 'grip':
      return v ? 3 - v.open : d
    case 'release':
      return 21 + (v?.open ?? d)
  }
}
export const why = {
  interference: '公称干涉',
  contact: '公称接触',
  margin: '余量不足',
  clear: '运动间隙满足',
}
export type Sweep = {
  width: number
  minimum: number
  nominal: number
  state: keyof typeof why
  fails: string[]
  exit: Encounter | null
  entry: Encounter | null
  hull: { status: string }
  endpoints: Record<'seat' | 'pulled' | 'handoff', { gap: number; hits: string[] }>
}
export type Preview = {
  boundary: {
    sha256: string
    bounds: number[]
    local: number[]
    matrix: number[]
    volume: number
    faces: number
  }
  advice: 'keep' | 'resize' | 'review' | 'blocked'
  candidate: Spec
  mesh: MeshData
  before: Sweep
  after: Sweep
  preview: string
  mode: 'check' | 'auto'
  gap: number
  request: Intent
  proposed: number | null
  negotiate: null | {
    atWidth: number
    shift: number
    other: number
    previous: number
    blockedBy: string
  }
}
export type Combined = Trial & {
  ticket: string
  passage: {
    receipt: string
    review: Omit<Preview, 'mesh'>
    checks: Record<string, { lower: number }>
    channels: Record<string, { lower: number }>
  }
}
export function exportTicket(r: Combined) {
  const url = URL.createObjectURL(new Blob([r.ticket], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'reopen-' + r.passage.receipt.slice(0, 12) + '.json'
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
