import type { MeshData, XYZ } from './model'
import type { SessionView } from './changeData'
import type { Plane } from './datumData'

export const instruction = '沿原孔导向，能抽出，只许缩短手柄'
export const inspectOnly = '只检查导向和抽出'
export const ids = ['pin', 'bore', 'shoulder', 'seat', 'side', 'clock'] as const
export type Key = (typeof ids)[number]
export type Links = Record<Key, number | null> & {
  dx: number
  dy: number
  slide: number
  spin: number
  flip: boolean
}
export const blank: Links = {
  pin: null,
  bore: null,
  side: null,
  clock: null,
  shoulder: null,
  seat: null,
  dx: 0,
  dy: 0,
  slide: 3,
  spin: 0,
  flip: false,
}
type Side = { id: number; n: XYZ; span: number[] }
type Bore = { id: number; diameter: number; x: number; y: number }
export type Read = {
  mesh: MeshData
  tool: {
    count: number
    sha256: string
    pin: number
    shoulder: number
    axis: XYZ
    diameter: number
    depth: number
    planes: Plane[]
    bounds: number[]
    sides: Side[]
  }
  fixed: {
    sha256: string
    seat: number
    bottom: number
    bounds: number[]
    directions: { id: number; n: XYZ }[]
    bores: Bore[]
  }
  history: {
    state: 'same' | 'matched' | 'ambiguous' | 'changed'
    sides: number[]
    links: Links | null
  } | null
}
export type Placement = {
  matrix: number[]
  free: number
  axis: boolean
  slideFree: boolean
  spinFree: boolean
  center: XYZ
  state: 'conflict' | 'partial' | 'located'
  issue: string | null
  side: Side
  bore: Bore
}
export type Task = {
  source: string
  sha256: string
  edition: string
  authority: string
  phase: 'temporary' | 'unconfirmed' | 'occupied'
  instruction: string
  links: Links
  manual: number | null
  travel: number
  length: number
  area: number
  radial: number
  play: number
  clearance: number
  retain: number
  limits: { drawing: string; boreMin: number; boreMax: number; pinMin: number; pinMax: number } | null
  beam: { owner: string; lo: XYZ; hi: XYZ } | null
}
type Evidence = { gap: number; lower: number; safe: boolean; status: string }
export type Stage = {
  reach: number
  issues: string[]
  length: number
  volume: number
  pad: number
  seat: string
  rail: null | {
    start: Evidence
    end: Evidence
    path: Evidence
    intervals: { feature: string; exit: number[]; entry: number[] }[]
  }
}
type Review = {
  neighbor: { reach: number; gap: number } | null
  preview: string
  request: Task
  plan: {
    fit: {
      nominal: number
      min?: number
      max?: number
      radial?: number
      offset: number
      nominalRadial: number
    }
    minimum: number
  }
  state: 'trim' | 'review' | 'manual' | 'keep' | 'check'
  before: Stage
  after: Stage
}
export type Result = {
  review: Review
  original: MeshData
  candidate: MeshData
  beam?: MeshData
  grip?: MeshData
  ghost?: MeshData
  toolStation?: number
  maxTravel?: number
}
export type Delivery = {
  archive: string
  sha256: string
  report: {
    setting: string
    state: 'conditional'
    receipt: string
    review: Review
    proof: {
      step: string
      choice?: string
      checks: {
        grip?: Record<string, Evidence>
        sweep: Record<string, Evidence>
        beam: Record<string, Evidence>
      }
      channels: Record<string, unknown>
    }
  }
}
export type Restore = {
  session: SessionView
  request: Task
  last?: import('./guideOptions').Axis
  reference: string
  previous: string
}
export const errors: Record<string, string> = {
  phase: '借孔阶段未确认或孔已占用。先取得工艺许可。',
  limits: '极限配合不满足径向净空或最大游隙要求，请核对配合。',
  unknown: '缺少孔销极限，无法给出最坏间隙。',
  diameter: '有实体重叠、轴壁接触或公称余隙不足。',
  guide: '有效导向长度不足，需协商销长或有效孔深。',
  area: '实际止靠面积不足，不能只看平面重合。',
  retain: '手柄保留长度不足。',
  stroke: '抽出行程不足，末端仍未退出或净空过小。',
  boundary: '缺少下方通道边界。',
  rail: '经过横梁时的净空不足。',
  survey: '横梁与基座间隙不足，请核对现场坐标。',
}
export const sample = {
  edition: 'T01',
  authority: '工装 T21',
  instruction,
  travel: '12',
  length: '7.5',
  area: '24',
  radial: '0.05',
  play: '0.25',
  clearance: '0.2',
  retain: '4',
  manual: '',
  drawing: '孔销 T1',
  boreMin: '2.78',
  boreMax: '2.82',
  pinMin: '2.58',
  pinMax: '2.62',
  owner: '现场 R1',
  xmin: '39',
  ymin: '-20',
  zmin: '14',
  xmax: '43',
  ymax: '20',
  zmax: '15',
}
export type Fields = typeof sample
export function fields(saved?: Task): Fields {
  const f = { ...sample }
  for (const k of Object.keys(f) as (keyof Fields)[]) f[k] = ''
  f.instruction = instruction
  if (saved) {
    const data = { ...saved, ...saved.limits }
    for (const k of Object.keys(f) as (keyof Fields)[])
      if (k in data) f[k] = String(data[k as keyof typeof data] ?? '')
    if (saved.beam) {
      const { lo, hi, owner } = saved.beam
      Object.assign(f, {
        owner,
        xmin: String(lo[0]),
        ymin: String(lo[1]),
        zmin: String(lo[2]),
        xmax: String(hi[0]),
        ymax: String(hi[1]),
        zmax: String(hi[2]),
      })
    }
  }
  return f
}
export function makeTask(source: string, sha256: string, links: Links, f: Fields, free: boolean): Task {
  function value(k: keyof Fields) {
    const v = f[k].trim()
    if (!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(v) || Math.abs(+v) > 1000)
      throw Error('请补齐数值并核对单位。图样或横梁未知时整组留空。')
    return +v
  }
  const { edition, authority, drawing, owner, instruction } = f
  if (!edition.trim() || !authority.trim()) throw Error('请填写来件版次和任务来源')
  const tolerances = [f.boreMin, f.boreMax, f.pinMin, f.pinMax, drawing].some((s) => s.trim())
  const bar = [f.xmin, f.xmax, f.ymin, f.ymax, f.zmin, f.zmax, owner].some((s) => s.trim())
  if ((tolerances && !drawing.trim()) || (bar && !owner.trim())) throw Error('请补充图样或现场边界来源')
  return {
    source,
    sha256,
    links,
    edition,
    authority,
    instruction,
    phase: free ? 'temporary' : 'unconfirmed',
    manual: f.manual.trim() ? value('manual') : null,
    length: value('length'),
    area: value('area'),
    travel: value('travel'),
    play: value('play'),
    radial: value('radial'),
    retain: value('retain'),
    clearance: value('clearance'),
    beam: bar
      ? {
          owner,
          lo: [value('xmin'), value('ymin'), value('zmin')],
          hi: [value('xmax'), value('ymax'), value('zmax')],
        }
      : null,
    limits: tolerances
      ? {
          drawing,
          pinMin: value('pinMin'),
          pinMax: value('pinMax'),
          boreMin: value('boreMin'),
          boreMax: value('boreMax'),
        }
      : null,
  }
}
export function linkKey(scan: Read, part: boolean, id: number): Key | undefined {
  const { tool, fixed } = scan
  if (part) {
    if (id === tool.pin) return 'pin'
    if (id === tool.shoulder) return 'shoulder'
    if (tool.sides.some((s) => s.id === id)) return 'side'
  } else {
    if (id === fixed.seat) return 'seat'
    if (fixed.bores.some((s) => s.id === id)) return 'bore'
    if (fixed.directions.some((s) => s.id === id)) return 'clock'
  }
}
export function longest(scan: Read) {
  const list = [...scan.tool.sides].sort((a, b) => b.span[0] - a.span[0])
  return list[0].span[0] > list[1].span[0] ? list[0].id : null
}
export const reasons = {
  same: '同一份原件，仍需重核',
  matched: '识别到一组相同轮廓的基准',
  ambiguous: '手柄方向有多解，请重新定向',
  changed: '尺寸或轮廓已变，请重选基准',
}
export function selected(r: Result, after: boolean) {
  return after ? r.review.after : r.review.before
}
