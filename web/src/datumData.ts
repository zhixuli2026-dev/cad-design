import type { MeshData, XYZ } from './model'
import type { Intent } from './passageData'

export type Position = Intent['pose']
export type PoseFields = Omit<Position, 'sha256' | 'base'>
export type Plane = { id: number; n: XYZ; center: XYZ; area: number }
export type Catalog = {
  planes: Plane[]
  sha256: string
  volume: number
  bounds: number[]
  count: number
}
export type Rule = { base: number; part: number; rule: string }
export type Selection = { seed: Position; pairs: Rule[] }
export type Binding = Selection & { basis: string; solution: string; confirmed: boolean }
export type Restore = { reference: string; selection: Binding }
type History = {
  state: 'same' | 'frame' | 'equivalent' | 'ambiguous' | 'changed' | 'unknown'
  previous: string
  deltaVolume: number
  options: { matrix: number[]; pairs: Rule[] }[]
  affected: { part: number; sameArea: number[] }[]
}
export type Scan = {
  basis: string
  part: Catalog
  fixed: Catalog
  mesh: MeshData
  history: History | null
}
export type Proposal = {
  basis: string
  solution: string
  selection: Selection
  pose: PoseFields
  matrix: number[]
  rank: number
  free: number
  state: 'partial' | 'located' | 'conflict'
  dof: { axis: XYZ | null; translation: number; rotation: number }
  issues: { index: number; reason: 'orientation' | 'offset' | 'residual' | 'range' }[]
  rows: {
    base: number
    part: number
    role: string
    offset: number
    residual: number
    normalError: number
  }[]
}
export type Comparison = false | 'initial' | 'old'
export type Adoption = { binding: Binding; target: PoseFields; reference?: string; matrix: number[] }

export function toMatrix(p: PoseFields) {
  const [a, b, c] = [p.rx, p.ry, p.rz].map((n) => (n * Math.PI) / 180)
  const [x, y, z] = [a, b, c].map(Math.cos)
  const [i, j, k] = [a, b, c].map(Math.sin)
  return [
    z * y,
    z * j * i - k * x,
    z * j * x + k * i,
    p.x,
    k * y,
    k * j * i + z * x,
    k * j * x - z * i,
    p.y,
    -j,
    y * i,
    y * x,
    p.z,
  ]
}
export function apply(m: number[], a: number[], i = 0): XYZ {
  return [0, 4, 8].map((k) => m[k] * a[i] + m[k + 1] * a[i + 1] + m[k + 2] * a[i + 2] + m[k + 3]) as XYZ
}
export function display(body: MeshData, m: number[]): MeshData {
  return {
    faces: body.faces.map((f) => {
      const positions: number[] = []
      for (let i = 0; i < f.positions.length; i += 3) positions.push(...apply(m, f.positions, i))
      return { ...f, positions }
    }),
    edges: body.edges.map((edge) => edge.map((v) => apply(m, v))),
  }
}

export function direction(n: number[]) {
  const i = n.findIndex((v) => Math.abs(v) > 0.999999)
  return i < 0 ? '(' + n.map(fmt).join(', ') + ')' : (n[i] > 0 ? '+' : '−') + 'XYZ'[i]
}
export const fmt = (n: number) => +n.toFixed(4)
export function name(tag: string, p: Plane) {
  return tag + p.id + '  ' + direction(p.n) + '  ·  ' + fmt(p.area) + ' mm²'
}
export function flip(value: string) {
  if (value.trim().startsWith('同向')) return value.trim().replace(/^同向/, '反向')
  return value.trim().replace(/^反向/, '同向')
}
export function rule(sign: '同向' | '反向', offset: string) {
  return sign + (offset.trim() === '0' ? '贴合' : '偏置 ' + offset.trim() + ' mm')
}
export function changed(s: Proposal, seed: Position) {
  return (['x', 'y', 'z', 'rx', 'ry', 'rz'] as (keyof PoseFields)[])
    .map((k) => s.pose[k] - seed[k])
    .map(fmt)
}
export const impact = {
  same: '原件摘要一致',
  frame: '坐标系改变，轮廓可重合',
  equivalent: '文件有变，量测轮廓一致',
  ambiguous: '存在多个装配方向',
  changed: '未能重合，检查改形',
  unknown: '无法可靠重认几何',
}
export const errors = {
  orientation: '方向不相容，请检查面法向、夹角和反向选项。',
  offset: '同一方向已有不同的位置要求，请核对偏置。',
  residual: '回代误差超限，换用方向差异更大的面。',
  range: '候选超出工位坐标范围。',
}

// Scene face indices are zero-based. The selection reference is one-based in the inspected STEP.
export function selectable(mesh: MeshData, g: Catalog) {
  if (mesh.faces.length !== g.count) return false
  return g.planes.every((plane) => {
    const f = mesh.faces.find((v) => v.id + 1 === plane.id)
    if (!f?.positions.length) return false
    for (let i = 0; i < f.positions.length; i += 3) {
      const distance = plane.n.reduce((sum, x, k) => sum + x * (f.positions[i + k] - plane.center[k]), 0)
      if (Math.abs(distance) > 0.001) return false
    }
    return true
  })
}

// The re-identification frame maps old local points to new local points.
// Reconstruct the last confirmed placement via T_old * inverse(F), for display only.
export function lastMatrix(previous: PoseFields, frame: number[]) {
  const old = toMatrix(previous)
  const out: number[] = []
  for (const row of [0, 4, 8]) {
    const coeff = [0, 4, 8].map(
      (i) => old[row] * frame[i] + old[row + 1] * frame[i + 1] + old[row + 2] * frame[i + 2]
    )
    out.push(...coeff, old[row + 3] - coeff[0] * frame[3] - coeff[1] * frame[7] - coeff[2] * frame[11])
  }
  return out
}
export function vertexShift(a: MeshData, b: MeshData) {
  let max = 0
  a.faces.forEach((face, k) => {
    const u = face.positions,
      v = b.faces[k].positions
    for (let i = 0; i < u.length; i += 3)
      max = Math.max(max, Math.hypot(u[i] - v[i], u[i + 1] - v[i + 1], u[i + 2] - v[i + 2]))
  })
  return max
}
