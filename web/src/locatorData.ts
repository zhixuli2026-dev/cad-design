import type { MeshData, XYZ } from './model'
import type { Shapes } from './attitudeData'

export type Setup = {
  permission: 'review' | 'removable' | 'modify'
  authority: string
  method: 'matched' | 'stock'
  source: string
  space: string
  spacing: string
  land: string
  transfer: string
  grind: string
  seat: string
  shift: string
}
export const blank: Setup = {
  permission: 'review',
  method: 'stock',
  authority: '',
  source: '',
  space: '',
  land: '6',
  spacing: '',
  transfer: '',
  grind: '',
  seat: '',
  shift: '',
}
export const trial: Setup = {
  permission: 'removable',
  authority: '装配 T12',
  source: '配作 Q18',
  method: 'matched',
  space: '55',
  transfer: '0.006',
  grind: '0.005',
  seat: '0.004',
  shift: '0.003',
  land: '6',
  spacing: '20',
}
export type Bound = { effective: number; x: number; yaw: number; ok: boolean }
export type Plan = {
  preview: string
  setup: Setup
  basis: {
    revision: number
    x: number
    yaw: number
    skin: number
    base: number
    stock: number
    pitch: number
    codes: string[]
    axis: number
    driver: number
    selection: string
    decision: string
  }
  step: number
  land: number
  spacing: number
  space: number
  release: number
  capacity: number
  budget: number | null
  minSpacing: number | null
  maxSpacing: number
  bound: Bound | null
  rawBound: Bound
  blocks: string[]
  issues: string[]
  missing: string[]
  advice: 'keep' | 'hold' | 'pair'
  origins: [XYZ, XYZ]
}
type Contact = {
  seat: { status: string; volume: number; zone?: number[] }
  area: number
  released: { gap: number }
}
type Placement = {
  contacts: { base: Contact; carrier: Contact }
  checks: Record<string, { safe: boolean; lower: number }>
}
export type Result = {
  plan: Plan
  proof: {
    volume: number
    placements: Placement[]
    channels: Record<string, Record<string, { lower: number }>>
  }
  issues: string[]
  receipt: string
  state: 'fail' | 'review' | 'conditional'
  archive?: string
  sha256?: string
  meshes: Shapes
}
export const labels = {
  authority: '临时占用许可',
  space: '临时 X 上界 mm',
  source: '能力依据',
  spacing: '两处间距 mm',
  land: '下台肩高度 mm',
  transfer: '配作残差',
  grind: '台阶加工',
  seat: '找正贴合',
  shift: '紧固及撤离',
}
export const reasons: Record<string, string> = {
  source: '请补充工艺能力来源。',
  unknown: '有未给出的误差，不按零计算。',
  upstream: '原件改造需要回到连接设计，本次不改变基座或安装件。',
  readonly: '仅分析，尚未授权试用可拆定位件。',
  authority: '请给出临时占用空间的许可依据。',
  access: '请确认定位块和向外抽出的临时空间。',
  preload: '两处贴合和预压未确认，无法推断保持精度。',
  capacity: '误差超过所选方案的保持预算。',
  edge: '靠近边缘，不能保证两处都完整贴合。',
  land: '下台肩侵入底脚避让区。',
  sight: '检测通道余量待核。',
  clearance: '工具、邻件或取轴空间不足。',
  pair: '两块之间空间不足。',
  contact: '未能建立两处完整定位接触。',
  release: '抽出终点未分离。',
  collision: '实体发生干涉，不能交接。',
}
export const advice = { keep: '现有保持条件已够用', pair: '建议双点配作找正', hold: '暂不建议采用' }
export const outcomes = {
  fail: '定位块发生干涉',
  review: '定位条件仍需复核',
  conditional: '定位几何已复验',
}
export const upper = (n: number) => (Math.ceil(n * 1e6) / 1e6).toFixed(6)

export function download(r: Pick<Result, 'state' | 'archive' | 'sha256'>, prefix = 'setting') {
  if (r.state !== 'conditional' || !r.archive || !r.sha256) throw Error('请先复验候选方案')
  const blob = new Blob([Uint8Array.from(atob(r.archive), (v) => v.charCodeAt(0))], {
    type: 'application/zip',
  })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = prefix + '-' + r.sha256.slice(0, 12) + '.zip'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30000)
}

// An axis-aligned preview of the same three prismatic regions. Replaced by OCCT meshes on verification.
export function preview(p: Plan, o: XYZ): MeshData {
  const [x, y, z] = o,
    s = p.step,
    h = p.land
  const xz = [
    [0, 0],
    [s + 6, 0],
    [s + 6, 20],
    [s, 20],
    [s, 12],
    [s + 2, 12],
    [s + 2, h],
    [0, h],
  ]
  const corners = (offset: number) => xz.map(([u, v]) => [x + u, y + offset, z + v])
  const lo = corners(-4),
    hi = corners(0)
  const points = [...lo, ...hi]
  const indices: number[] = [],
    edges: number[][][] = []
  // Split the end cap at reflex vertices. Positive XZ winding looks towards -Y.
  const triangles = [
    [0, 1, 6],
    [6, 7, 0],
    [6, 1, 5],
    [5, 1, 2],
    [5, 2, 3],
    [5, 3, 4],
  ]
  for (const [a, b, c] of triangles) indices.push(a, b, c, a + 8, c + 8, b + 8)
  for (let i = 0; i < 8; i++) {
    const j = (i + 1) % 8
    indices.push(i, i + 8, j + 8, i, j + 8, j)
    edges.push([lo[i], lo[j]], [hi[i], hi[j]], [lo[i], hi[i]])
  }
  return {
    faces: [
      {
        id: 1,
        role: 'surface',
        positions: indices.flatMap((i) => points[i]),
        indices: indices.map((_, i) => i),
      },
    ],
    edges,
  }
}
export function contactVolume(r: Result) {
  return r.proof.placements.reduce((n, p) => n + p.contacts.carrier.seat.volume, 0)
}
