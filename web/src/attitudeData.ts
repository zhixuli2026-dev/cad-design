import type { MeshData, XYZ } from './model'

export type Setup = {
  compare?: boolean
  kind: 'trial' | 'declared'
  source: string
  travel: string
  yaw: string
  reserve: string
  budget: string
}
export const sample: Setup = {
  kind: 'trial',
  source: '定位试算 L01',
  travel: '0.04',
  yaw: '0.24',
  reserve: '0.24',
  budget: '量程试算 M01',
}
export function ready(s: Setup, max: number) {
  const numeric = (v: string, m: number) => /^[0-9]{1,2}(?:\.[0-9]{1,4})?$/.test(v) && Number(v) <= m
  return (
    !!s.source.trim() &&
    numeric(s.travel, Math.min(1, max)) &&
    numeric(s.yaw, 3) &&
    numeric(s.reserve, 2) &&
    (!Number(s.reserve) || !!s.budget.trim())
  )
}
type Channel = { safe: boolean; lower: number }
type Point = {
  code: string
  source: string
  origin: XYZ
  window: number[]
  band: number[]
  distances: number[]
  ys: number[]
  margin: number
  control: string
  worst: number
  channels: Record<string, Channel>
}
type Ray = {
  code: string
  start: XYZ
  end: XYZ
  distance: number
  solidDistance: number
  rangeLeft: number
  bandLeft: number
  margin: number
  channels: { id: string; status: string }[]
}
type Frame = { u: number; angle: number; matrix: number[]; offsets: number[]; rays: Ray[] }
export type Shapes = Record<string, MeshData>
export type Study = {
  record: string
  parent: string
  pitch: number
  axis: number
  receipt: string
  revision: number
  state: 'pass' | 'fail' | 'review'
  reasons: string[]
  meshes: Shapes
  control: Setup
  options: {
    pitch: number
    fit: number
    play: number
    cap: number | null
    issues: string[]
    reason: string[]
  }[]
  proof: {
    bounds: { fit: number; xUse: number; xLimit: number; axisShift: number }
    critical: number
    points: Point[]
    frames: Frame[]
    clearances: Record<string, Channel & { required: number }>
  }
}

export type Prediction = Pick<Study['proof'], 'bounds' | 'critical'> & {
  issues: string[]
  points: Omit<Point, 'channels'>[]
  frames: (Omit<Frame, 'rays'> & {
    rays: (Omit<Ray, 'channels' | 'solidDistance'> & { channels?: never; solidDistance?: never })[]
  })[]
}
export type Estimate = { state: 'preview'; meshes: Shapes; proof: Prediction }

export function moveMesh(mesh: MeshData, m: number[]): MeshData {
  function point(x: number, y: number, z: number): XYZ {
    return [
      m[0] * x + m[1] * y + m[2] * z + m[3],
      m[4] * x + m[5] * y + m[6] * z + m[7],
      m[8] * x + m[9] * y + m[10] * z + m[11],
    ]
  }
  return {
    faces: mesh.faces.map((f) => {
      const p = f.positions,
        positions: number[] = []
      for (let i = 0; i < p.length; i += 3) positions.push(...point(p[i], p[i + 1], p[i + 2]))
      return { ...f, positions }
    }),
    edges: mesh.edges.map((path) => path.map(([x, y, z]) => point(x, y, z))),
  }
}

export const issue: Record<string, string> = {
  turn: '原转角上限未证',
  fit: '肩部余隙不足',
  stack: '超出原 X 尺寸链',
  incompatible: '超出间隙转角上界',
  boundary: '实体净距下界不足',
  channel: '全程通道待证',
  sight: '存在受阻视线',
  edge: '接近数值边界',
  measurement: '测量余量不足',
  play: '间隙约束',
  target: '超出轴身',
  span: '超出允许宽度',
  band: '侵入支承带',
  permission: '无改型许可',
}
export function headline(r: Pick<Study, 'state' | 'reasons'>) {
  if (r.state === 'review') return '证据不足，需复核'
  if (r.state === 'pass') return '给定条件下几何可测'
  return r.reasons.includes('reserve') ? '附加余量不足' : '超出原测量窗口'
}
export const down = (x: number) => (Math.floor(x * 1e6) / 1e6).toFixed(6)
export const interval = (vs: number[]) =>
  [Math.floor(vs[0] * 1e5) / 1e5, Math.ceil(vs[1] * 1e5) / 1e5].join(' 至 ')
export const signed = (n: number) => (n > 0 ? '+' : '') + Number(n.toFixed(6))
export const name = (key: string) =>
  key
    .split('-')
    .map(
      (k) =>
        (
          ({
            head: '检测头',
            carrier: '安装件',
            neighbor: '邻件',
            base: '基座',
            shaft: '轴',
            leg: '取轴段',
            seat: '支承座',
            guide: '导向',
            stopPin: '定位销',
            pin: '定位销',
            retracted: '退回销',
          }) as Record<string, string>
        )[k] ?? k
    )
    .join(' / ')
export const controls: Record<string, string> = {
  near: '量程近端',
  far: '量程远端',
  low: '工作带下限',
  high: '工作带上限',
  end: '轴端',
}
