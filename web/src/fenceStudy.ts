import type { End, Land, LocationRequest, Study, Output } from './shaftStudy'
import type { MeshData } from './model'

export const terms = {
  part: ['端面至各台阶', 400, 1000],
  mount: ['安装残差', 100, 500],
  cut: ['外伸尺寸', 100, 500],
  repeat: ['离挡间隙', 100, 500],
  beam: ['测点投影', 50, 200],
  common: ['全站共移', 200, 1000],
} as const
export type Group = keyof typeof terms
export const groups = Object.keys(terms) as Group[]
export type Budget = Record<Group, number>
export type Request = {
  trial: LocationRequest
  checksum: string
  budget: Budget
  end: string | null
  access: 'both' | 'left' | 'right' | 'none'
  reach: number | null
}
type Span = [number, number]
type Bound = { name: string; low: number; high: number }
export type Side = {
  end: End
  sign: -1 | 1
  installed: boolean
  reason: string
  conditions: Bound[]
  lower: Bound
  upper: Bound
  window: Span | null
  limits: Span | null
  current: number
  suggested: number | null
}
export type Point = {
  direction: number
  loading: boolean
  errors: { mount: number; cut: number; gap: number; part: number; beam: number; commonEffect: number }
  clipY: number
  faceY: number
  midY: number
  outer: Span
  support: Study['support']
  rays: Study['rays']
  z: number
}
export type Report = {
  format: string
  request: Request
  provisional: true
  options: Side[]
  selected: number
  preferred: number | null
  reach: number | null
  position: number | null
  slack: number | null
  issues: string[]
  poses: Point[]
  target: Land
  approach: number
  nominal: Span | null
}
export type Design = {
  report: Report
  fingerprint: string
  meshes: { clip: MeshData; shaft: MeshData }[]
}
export type Proof = {
  manifest: { format: string; mm: number; provisional: boolean; sha256: Record<string, string> }
  checks: { topArea: number; edgeArea: number; endArea: number; fixed: { seat: { gap: number } } }
  archive: string
  sha256: string
}

export function initial(out: Output): Request {
  return {
    trial: out.study.request,
    checksum: out.checksum,
    budget: Object.fromEntries(groups.map((k) => [k, terms[k][1]])) as Budget,
    end: null,
    access: 'both',
    reach: null,
  }
}
export const fmt = (n: number) => Number(n.toFixed(6))
export const interval = (s: number[]) => s.map(fmt).join(' 至 ')
export function label(name: string) {
  if (name.startsWith('shoulder-')) return name.slice(9) + ' 台肩退让'
  return (
    ({ clip: '止挡外伸上限或下限', stroke: '中点行程', entry: '装入行程' } as Record<string, string>)[
      name
    ] ?? name + ' 测量边距'
  )
}
export const reasons: Record<string, string> = {
  access: '这一端没有安装条件',
  order: '端面变动可能越过相邻台阶',
  diameter: '目标段直径与支承不符',
  short: '目标段放不下两束测线',
  support: '台肩与支承没有避让余地',
  edge: '只有临界位置',
  travel: '工件超出演练行程',
  screen: 'P02 被挡片遮住',
  range: '当前量程不能覆盖距离极限',
  height: '支承轴高超限',
  grid: '没有可取的外伸值',
  budget: '计入误差后没有共同区间',
  outside: '外伸量在可保证区间外',
}
export function conclusion(t: Report) {
  const cause = t.issues[0]
  if (!cause) return '可重建止挡候选'
  if (cause === 'outside' && t.poses.length) {
    const [nominal, lo, hi, load] = t.poses
    if (nominal.support.state === 'interference') return '公称位置已干涉'
    if ([lo, hi].some((p) => p.support.state === 'interference')) return '极限位置台肩干涉'
    if (load.support.state === 'interference') return '装入时台肩干涉'
    if (
      nominal.rays.every((r) => r.hit === 'target') &&
      [lo, hi].some((p) => p.rays.some((r) => r.hit === 'other'))
    )
      return '公称命中，极限测错段'
  }
  return reasons[cause] ?? '需核对当前条件'
}
export function belongs(d: Design, q: Request) {
  const t = d.report,
    r = t.request
  return (
    t.format === 'cad-design/M12-fence-1' &&
    t.provisional === true &&
    /^[a-f0-9]{64}$/.test(d.fingerprint) &&
    r.checksum === q.checksum &&
    r.access === q.access &&
    r.end === q.end &&
    r.reach === q.reach &&
    groups.every((k) => r.budget[k] === q.budget[k]) &&
    (Object.keys(q.trial) as (keyof LocationRequest)[]).every((k) => q.trial[k] === r.trial[k]) &&
    t.target.key === q.trial.target &&
    t.options.length === 2 &&
    (!(q.end || q.trial.datumKey) || t.options[t.selected].end.key === (q.end || q.trial.datumKey)) &&
    d.meshes.length === t.poses.length &&
    (t.poses.length === 4 || (!t.poses.length && !!t.issues.length))
  )
}

export function instruction(value: string, t: Report): Partial<Request> | undefined {
  const q = value
    .trim()
    .replace(/\s+/g, '')
    .replace(/[。？?]$/, '')
    .replace(',', '，')
  const m = q.match(
    /^(?:(?:按|从)?(左|右|正Y|负Y|\+Y|-Y)端(?:面)?定位，)?(?:把)?外伸(?:量)?(?:改为|改到|设为|调到)(\d+(?:\.\d{1,6})?)(?:毫米|mm)$/i
  )
  if (m && +m[2] >= 4 && +m[2] <= 20)
    return {
      reach: +m[2],
      ...(m[1] ? { end: t.options[/^(左|负Y|-Y)$/i.test(m[1]) ? 0 : 1].end.key } : {}),
    }
  const side = q.match(/^(?:按|从|改用|用)?(左|右|正Y|负Y|\+Y|-Y)端(?:面)?定位$/i)
  if (side) return { end: t.options[/^(左|负Y|-Y)$/i.test(side[1]) ? 0 : 1].end.key, reach: null }
  const band = q.match(
    /^(?:把)?(安装残差|外伸偏差|测点投影|离挡间隙|台阶偏差)(?:改到|改为|设为)(\d+)(?:微米|μm|um)$/i
  )
  if (band) {
    const k = (
      {
        安装残差: 'mount',
        外伸偏差: 'cut',
        测点投影: 'beam',
        离挡间隙: 'repeat',
        台阶偏差: 'part',
      } as Record<string, Group>
    )[band[1]]
    if (+band[2] <= terms[k][2])
      return { budget: { ...t.request.budget, [k]: +band[2] }, reach: t.reach }
  }
}
export async function verifiedFile(d: Design, proof: Proof) {
  const m = proof.manifest
  if (
    d.report.issues.length ||
    m.format !== 'cad-design/M12-fence-candidate-1' ||
    !m.provisional ||
    m.mm !== d.report.reach ||
    m.sha256['study.json'] !== d.fingerprint
  )
    throw Error('出件与试算不一致，请重新核对。')
  const bytes = Uint8Array.from(atob(proof.archive), (c) => c.charCodeAt(0))
  const hash = await crypto.subtle.digest('SHA-256', bytes)
  if (Array.from(new Uint8Array(hash), (k) => k.toString(16).padStart(2, '0')).join('') !== proof.sha256)
    throw Error('文件摘要不符，已中止下载。')
  return new Blob([bytes], { type: 'application/zip' })
}
