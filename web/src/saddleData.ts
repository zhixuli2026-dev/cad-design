import type { MeshData, XYZ } from './model'
import type { Shapes } from './attitudeData'
import type { Control } from './changeData'

export type Inputs = { width: string; depth: string; owner: string; side: string; top: string }
export const defaults: Inputs = { width: '', depth: '4.5', owner: '', side: '18', top: '53' }
export type Spec = {
  source: string
  parent: string
  preview: string
  issues: string[]
  control: Control
  inputs: Inputs
  initial: { nominalWidth: number; spacing: number; land: number; remaining: number }
  width: number
  guard: number
  depth: number
  minWidth: number
  suggested: number
  spacing: number
  land: number
  origin: XYZ
  tools: Record<string, number[]>
  volume: number
  bearing: number
  side: number
  top: number
  bottom: number
  withdrawn: number
  seat: number
  limit: number
  rear: number
  reserve: number
  edge: number
  stem: number
  codes: string[]
}
export type Trial = {
  state: 'conditional'
  receipt: string
  sha256: string
  archive: string
  plan: Spec
  meshes: Shapes
  proof: {
    volume: number
    grip: Record<string, { area: number; opened: { exactGap: number } }>
    stop: { area: number }
    joints: Record<string, { area: number }>
    checks: Record<string, { lower: number }>
    channels: Record<string, { lower: number }>
  }
}
export const stops = [
  [0, '交入', '外部承托在退出位接管，顶面靠定高块。'],
  [3, '夹持', '两侧夹指各收进 3 mm，保持定高。夹持能力待证。'],
  [11, '靠紧', '整套沿 −X 压向基座，安装件由另一侧沿 +X 贴靠。'],
  [12, '紧固', '维持两点接触，原孔组从下方紧固。'],
  [13, '卸载', '紧固后先卸去安装件侧推与压靠力，夹指继续保持。'],
  [21, '退出', '夹指带着整个工装沿 +X 同步退出 8 mm。'],
  [24, '松指', '确认外部承托接管后，左右各松开 3 mm。后续搬离待核。'],
] as const
export function frame(t: number) {
  const x = Math.min(8, Math.max(0, 11 - t, t - 13))
  const opening = Math.max(0, 3 - t, t - 21)
  return { x, opening, stage: stops.find(([v]) => t <= v) ?? stops[6] }
}

export function blockers(p: Spec) {
  const items: Record<string, string> = {
    authority: '请填写上抓试算的空间与工艺依据。',
    wing: '扣除 0.1 mm 横向偏差后，单侧剩 ' + p.edge + ' mm。托翼总宽至少 ' + p.minWidth + ' mm。',
    stem: '中间抓柄与定位块的余量不足 0.5 mm。原间距保留，需换结构。',
    side: '两侧临时空间需要到 Y ±' + p.side + ' mm。',
    top: '定高块需要到 Z ' + p.top + ' mm。',
    seat: '落座已超过原 X 上界，需要换薄托架。',
    travel: '落座能放下，退出超过许可 ' + Math.abs(p.reserve) + ' mm。请减小厚度。',
  }
  return p.issues.map((k) => items[k] ?? '试算条件待核查')
}

// Preview geometry is never used for interference or delivery. Wind the YZ ends in opposite directions.
function prism(x: number, length: number, yz: number[][], caps: number[][]): MeshData {
  const points = [x, x + length].flatMap((u) => yz.map(([y, z]) => [u, y, z]))
  const n = yz.length,
    triangles: number[] = [],
    edges: number[][][] = []
  for (const [i, j, k] of caps) triangles.push(i, k, j, i + n, j + n, k + n)
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n
    triangles.push(i, j, j + n, i, j + n, i + n)
    edges.push([points[i], points[j]], [points[i + n], points[j + n]], [points[i], points[i + n]])
  }
  return {
    faces: [
      {
        id: 1,
        role: 'surface',
        positions: triangles.flatMap((i) => points[i]),
        indices: triangles.map((_, i) => i),
      },
    ],
    edges,
  }
}
export function crossbar(p: Spec, width = p.width, depth = p.depth) {
  const y = width / 2
  return prism(
    p.origin[0],
    depth,
    [
      [-y, 18],
      [y, 18],
      [y, 22],
      [3, 22],
      [3, 50],
      [-3, 50],
      [-3, 22],
      [-y, 22],
    ],
    [
      [0, 1, 2],
      [0, 2, 3],
      [0, 3, 6],
      [0, 6, 7],
      [6, 3, 4],
      [6, 4, 5],
    ]
  )
}
export function jaw([x, y, z, u, v, w]: number[]) {
  return prism(
    x,
    u - x,
    [
      [y, z],
      [v, z],
      [v, w],
      [y, w],
    ],
    [
      [0, 1, 2],
      [0, 2, 3],
    ]
  )
}
