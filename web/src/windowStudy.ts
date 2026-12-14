import type { MeshData, XYZ } from './model'
import type { Diameter, Selection } from './stationReview'

export type Conditions = Selection & {
  source: string
  diameter: Diameter
  screen: boolean
  axial: 'proxy72' | 'unknown'
  mode: 'extend' | 'shift'
  delta: number
}
type Span = [number, number]
type Check = { state: 'edge' | 'outside' | 'inside'; side: 'near' | 'far'; margin: number }
type Ray = {
  code: 'P01' | 'P02'
  origin: XYZ
  band: Span
  window: Span
  trial: Span
  distance: Span
  shiftBounds: Span
  coverage: Check
  fixed: Check
}
export type Trace = Ray & {
  hit: 'shaft' | 'screen' | 'unknown'
  point: XYZ | null
  length: number | null
  nominal: Check | null
  seatGap: number
}
type Sizing = {
  cut: {
    d: Diameter
    angle: number
    height: number
    margin: number
    ok: boolean
    zMin: number
    zMax: number
  }
  lower: number
  upper: number
  inWindow: boolean
}
export type Trial = Sizing & {
  conditions: Conditions
  format: string
  step: string
  geometry: string
  rays: Trace[]
  centerZ: number
  lipMax: number
  mount: number
  radialBound: number
  smallestExtension: number
  shiftIntersection: Span
  provisional: true
  other: Sizing & { rays: Ray[] }
}
export type Result = {
  meshes: Partial<Record<'shaft' | 'seat' | 'screen', MeshData>>
  trial: Trial
  checksum: string
}

export function asksChangeover(raw: string) {
  const q = raw
    .trim()
    .replace(/\s+/g, '')
    .replace(/^请问/, '')
    .replace(/[?？。]$/, '')
    .toUpperCase()
  return /^(?:支承截面合格[，,])?(?:为什么(?:小轴|Ø20)还?不能测|(?:小轴|(?:Ø|Φ)?20)(?:为什么不能测|能换型吗|换型|量程够吗)|检查(?:Ø|Φ)?20换型)(?:[?？,，]保留检测头和基座[，,]能先做什么)?$/.test(
    q
  )
}

export function matches(result: Result, c: Conditions) {
  const t = result.trial
  return (
    t?.format === 'cad-design/M12-window-study-1' &&
    t.provisional === true &&
    t.cut.d === c.diameter &&
    t.other.cut.d !== c.diameter &&
    (Object.keys(c) as (keyof Conditions)[]).every((k) => t.conditions[k] === c[k]) &&
    t.rays.length === 2 &&
    t.rays.every(
      (r, i) =>
        r.code === (i ? 'P02' : 'P01') &&
        r.hit === (i && c.screen ? 'screen' : c.axial === 'proxy72' ? 'shaft' : 'unknown')
    ) &&
    !!result.meshes.screen === c.screen &&
    !!result.meshes.seat === (c.diameter === 20) &&
    !!result.meshes.shaft === (c.diameter === 20 && c.axial === 'proxy72')
  )
}

export function distance(n: number) {
  return Number(n.toFixed(6)).toString()
}
export function outcome(c: Check) {
  if (c.state === 'edge') return '临界待核'
  return (
    (c.state === 'inside' ? '余 ' : c.side === 'near' ? '过近 ' : '超出 ') +
    Math.abs(c.margin).toFixed(Math.abs(c.margin) < 0.00001 ? 6 : 5)
  )
}
export function summary(t: Trial) {
  if (t.rays.some((r) => r.hit === 'screen')) return 'P02 被挡片遮住'
  if (t.rays.some((r) => r.hit === 'unknown'))
    return t.cut.d === 20 && !t.conditions.delta ? '缺轴长，仍能排除原量程' : '缺轴向依据，首点未定'
  if (!t.inWindow)
    return t.rays.some((r) => r.coverage.state === 'outside') ? '测线到达，量程不足' : '量程贴边，需复核'
  if (!t.cut.ok) return '量程覆盖，轴高仍超限'
  return t.conditions.delta ? '试算覆盖，仍待量测组确认' : '当前截面与距离均满足'
}
export function saveStudy({ trial, checksum }: Result) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify({ trial, checksum }, null, 2)], { type: 'application/json' })
  )
  link.download = 'M12-D' + trial.cut.d + '-window.json'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
}
