import type { Study, Setup, Prediction, Shapes } from './attitudeData'

export const titles = { keep: '保持现状', x: '只收紧 X', yaw: '只收紧转角', pair: '共同调整' }
export type Key = keyof typeof titles
export type Vote = Exclude<Key, 'keep'>
export const modes = {
  why: '只解释原因',
  keep: '仅核现状',
  x: '转角锁定',
  yaw: 'X 锁定',
  both: '允许比较两项',
}
export const reasons = { capability: '工艺做不到', coordination: '跨组待确认', defer: '暂不采用' }
export type Reason = keyof typeof reasons
export const fields = {
  owner: '目标来源',
  process: '工艺依据',
  travel: '当前 X ± mm',
  yaw: '当前转角 ± °',
  bestX: '可收紧至 ± mm',
  bestYaw: '可收紧至 ± °',
  guard: '另留评审量 mm',
}
export type Brief = Record<keyof typeof fields, string> & {
  instruction: string
  kind: 'trial' | 'declared'
  point: string
  rejected: Vote[]
  objections: Partial<Record<Vote, Reason>>
}
export type Row = {
  key: Key
  travel: number
  yaw: number
  reason: null | 'declined' | 'guard' | 'limit'
  proof: Prediction
  gap: number
  spare: number
  control: string
  effort: number
}
export type Limit = {
  targetOnly: number | null
  guarded: number | null
  floor: number | null
  reason?: 'capacity' | 'unknown' | 'noRange'
}
export type Plan = {
  params: { target: number; guard: number; mode: keyof typeof modes; point: string; needs: string[] }
  brief: Brief
  preview: string
  rows: Row[]
  limits: Partial<Record<'x' | 'yaw', Limit>> & { pair?: { reason: string } }
  suggested: Key | null
  reference: string
  axis: number
  pitch: number
  driver: number
  meshes?: Shapes
  study?: Study
  record?: string
  sha256?: string
}
export const example = '保留两个测点，量程至少留 0.24 mm，比较方案'
export function start(point = '', text = '', setup?: Setup): Brief {
  return {
    kind: setup?.kind ?? 'trial',
    point,
    owner: setup?.budget ?? '',
    process: setup?.source ?? '',
    travel: setup?.travel ?? '',
    yaw: setup?.yaw ?? '',
    bestX: '',
    bestYaw: '',
    guard: '',
    instruction: text || (setup?.reserve ? '量程至少留 ' + setup.reserve + ' mm，保持原工艺' : ''),
    rejected: [],
    objections: {},
  }
}
export function sample(b: Brief): Brief {
  return {
    ...start(b.point),
    instruction: b.instruction || example,
    owner: '检测组 M01',
    process: '工装组 L01',
    travel: '0.04',
    yaw: '0.24',
    bestX: '0.03',
    bestYaw: '0.05',
    guard: '0.001',
    objections: b.objections,
    rejected: b.rejected,
  }
}
export function reject(b: Brief, k: Vote, reason?: Reason): Brief {
  const objections = { ...b.objections }
  const rejected = b.rejected.filter((v) => v !== k)
  if (reason) {
    objections[k] = reason
    rejected.push(k)
  } else delete objections[k]
  return { ...b, rejected, objections }
}
export const unit = (n: number | null) => (n === null ? '无解' : String(n / 10000))
export const ticks = (n: number) => (n / 10000).toFixed(4)
export type Bookmark = { brief: Brief; preview: string; choice: Key; expected: string }
export function extract(raw: string, expected: string): Bookmark {
  const doc = JSON.parse(raw)
  const b = doc?.brief
  const hash = /^[a-f0-9]{64}$/
  if (
    doc?.format !== 'cad-design/performance-1' ||
    !Object.hasOwn(titles, doc.choice) ||
    typeof doc.preview !== 'string' ||
    !hash.test(doc.preview) ||
    !hash.test(expected) ||
    !b ||
    !['declared', 'trial'].includes(b.kind) ||
    !Array.isArray(b.rejected) ||
    b.rejected.length > 3 ||
    !b.rejected.every(
      (k: unknown) => typeof k === 'string' && k !== 'keep' && Object.hasOwn(titles, k)
    ) ||
    Object.keys(start()).some(
      (k) => !['rejected', 'objections'].includes(k) && (typeof b[k] !== 'string' || b[k].length > 150)
    ) ||
    !b.objections ||
    Object.keys(b.objections).some(
      (k) =>
        !b.rejected.includes(k) ||
        typeof b.objections[k] !== 'string' ||
        !Object.hasOwn(reasons, b.objections[k])
    )
  )
    throw Error('请选择完整的性能决策记录')
  const brief = Object.fromEntries(Object.keys(start()).map((k) => [k, b[k]])) as Brief
  return { brief, choice: doc.choice, preview: doc.preview, expected }
}
// Sequential distance changes at the same witness. Rotation includes its coupling with X.
export function changes(proof: Prediction, i: number) {
  const point = proof.points[i]
  const witness = proof.frames[point.worst]
  const nominal = proof.frames[0].rays[i].distance
  const end = witness.rays[i].distance
  return { code: point.code, nominal, translation: witness.u, rotation: end - nominal - witness.u, end }
}

export function save(p: Plan) {
  if (!p.record || !p.sha256 || !p.study) return
  const url = URL.createObjectURL(new Blob([p.record], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'decision-' + p.sha256.slice(0, 12) + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30000)
}
