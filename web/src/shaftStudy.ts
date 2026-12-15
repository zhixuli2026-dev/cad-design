import type { MeshData, XYZ } from './model'
import type { Conditions } from './windowStudy'

export type Sample = 'groove' | 'revision' | 'shoulder' | 'narrow'
export const samples: Record<Sample, string> = {
  groove: '退刀槽轴',
  revision: '换版轴',
  shoulder: '带肩轴',
  narrow: '窄测量段',
}
type Face = { face: number; key: string; name: string }
export type Land = Face & { diameter: number; low: number; high: number }
export type End = Face & { at: number; side: 'left' | 'shoulder' | 'right' }
export type Shaft = {
  source: string
  diameter: 20 | 32
  sha256: string
  basis: string
  mesh: MeshData
  part: {
    length: number
    volume: number
    center: XYZ
    axis: string
    rotation: XYZ[]
    unit: 'mm'
    lands: Land[]
    planes: End[]
  }
}
type Span = [number, number]
export type LocationRequest = Omit<Conditions, 'axial'> & {
  sha256: string
  basis: string
  target: string | null
  datumKey: string | null
  offset: number
}
export type Reading = {
  code: 'P01' | 'P02'
  hit: 'screen' | 'miss' | 'other' | 'edge' | 'reserve' | 'target' | 'unassigned'
  length: number | null
  point: XYZ | null
  origin: XYZ
  edgeMargin: number | null
  name: string | null
  face: number | null
  diameter?: number
  trial: Span
  range: { state: 'inside' | 'edge' | 'outside'; margin: number } | null
}
export type Study = {
  geometry: string
  request: LocationRequest
  format: string
  provisional: true
  target: Land | null
  datum: End | null
  inside: boolean
  suggested: number | null
  rays: Reading[]
  support: {
    state: 'seated' | 'floating' | 'unsupported' | 'edge' | 'interference'
    contacts: { name: string; span: Span }[]
    intersections: { name: string; span: Span }[]
  }
  placement: {
    localCenter: XYZ
    rotation: XYZ[]
    unit: 'mm'
    center: XYZ
    freeY: boolean
    datumY: number | null
    freeSpin: true
  }
  window: {
    interval: Span | null
    reason: 'select' | 'diameter' | 'short' | 'travel' | 'support' | 'edge' | 'possible'
    datumRange: Span | null
    beam?: Span
  }
  travel: Span
  reserve: number
  blockers: ('height' | 'range' | 'screen')[]
  conditionalEnvelope: { height: number; limits: Span[] }
}
export type Output = { study: Study; checksum: string }
export function shaftQuestion(s: string) {
  return /^(?:检查阶梯轴|(?:两束|测线)(?:都打在目标段吗|是不是测错段了)|轴径一样[，,]测到的是同一段吗|阶梯轴怎么定位|接手STEP轴)$/.test(
    s
      .trim()
      .replace(/\s+/g, '')
      .replace(/[?？。]$/, '')
      .toUpperCase()
  )
}
export function initialRequest(s: Shaft, c: Conditions): LocationRequest {
  return {
    source: s.source,
    diameter: s.diameter,
    sha256: s.sha256,
    basis: s.basis,
    pitch: c.pitch,
    microns: c.microns,
    mode: c.mode,
    delta: c.delta,
    screen: c.screen,
    target: null,
    datumKey: null,
    offset: 0,
  }
}
export function matchesLand(out: Output, q: LocationRequest) {
  const s = out.study
  return (
    s?.format === 'cad-design/M12-lands-1' &&
    s.provisional === true &&
    (Object.keys(q) as (keyof LocationRequest)[]).every((k) => q[k] === s.request[k]) &&
    (s.target?.key ?? null) === q.target &&
    (s.datum?.key ?? null) === q.datumKey &&
    s.placement.center[1] === q.offset &&
    s.placement.unit === 'mm' &&
    s.placement.freeY === (q.datumKey === null) &&
    s.placement.freeSpin === true &&
    s.rays.length === 2 &&
    s.rays[0].code === 'P01' &&
    s.rays[1].code === 'P02'
  )
}
export function headline(t: Study) {
  if (t.blockers.includes('screen')) return 'P02 先碰到挡片'
  if (t.support.state === 'interference') return '台肩侵入支承'
  if (t.support.state === 'edge') return '台肩贴着支承边缘'
  if (t.support.state === 'floating') return '工件没有落到支承上'
  if (!t.target) return '先选图样要求的外圆'
  if (t.window.reason === 'diameter') return '目标直径与支承规格不符'
  if (t.window.reason === 'short') return '目标段太窄，两束放不下'
  if (t.rays.some((r) => r.hit === 'edge')) return '测线贴着台阶或端部'
  if (t.rays.some((r) => r.hit === 'miss')) return '测线超出工件端部'
  const wrong = t.rays.filter((r) => r.hit === 'other')
  if (wrong.length)
    return wrong.length === 2
      ? '两束都测错段'
      : (t.rays.every((r) => r.range?.state === 'inside') ? '量程内，' : '') + wrong[0].code + ' 测错段'
  if (t.rays.some((r) => r.hit === 'reserve')) return '测到目标，离边缘太近'
  if (!t.inside) return '未满足轴向定位条件'
  if (t.blockers.includes('range')) return '两束落对了，量程仍不足'
  if (t.blockers.includes('height')) return '两束落对了，轴高仍超限'
  return t.placement.freeY ? '两束落对了，Y 向仍自由' : '两束均落在目标段'
}
export function firstLabel(r: Reading) {
  if (r.hit === 'screen') return '挡片'
  if (r.hit === 'miss') return '无工件'
  if (r.hit === 'edge') return '交界处'
  return r.name + ' · Ø' + r.diameter
}

export async function readShaft(file: Blob, c: Conditions, signal: AbortSignal) {
  if (!file.size || file.size > 2 * 1024 * 1024) throw Error('请选单实体 STEP，最大 2 MiB。')
  if (!crypto.subtle) throw Error('请通过本机或 HTTPS 核对原件。')
  const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer())
  const sha256 = Array.from(new Uint8Array(bytes), (n) => n.toString(16).padStart(2, '0')).join('')
  const response = await fetch('/api/practice/shaft/read', {
    method: 'POST',
    signal,
    headers: {
      'X-Cad-Intent': 'local-workbench',
      'Content-Type': 'application/octet-stream',
      'X-Cad-Placement': JSON.stringify({ source: c.source, diameter: c.diameter, sha256 }),
    },
    body: file,
  })
  const data = await response.json()
  if (!response.ok) throw Error(data.detail || '来件无法读取。')
  if (
    data.sha256 !== sha256 ||
    data.source !== c.source ||
    data.diameter !== c.diameter ||
    data.part.unit !== 'mm'
  )
    throw Error('来件、规格或单位不符，请重新读取。')
  return data as Shaft
}

export function downloadReading(value: Output) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }))
  a.download = 'M12-' + value.study.request.sha256.slice(0, 10) + '-lands.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 30000)
}
