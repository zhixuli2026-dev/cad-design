import type { Result, Task } from './guideData'
import type { MeshData } from './model'

export const axes = ['+X', '-X', '+Y', '-Y'] as const
export type Axis = (typeof axes)[number]
export const scope = { fixed: '方向固定', ask: '换向需协商', open: '方向可选' }
export type Policy = keyof typeof scope
export const statement = (policy: Policy, cut: boolean) =>
  '沿用原孔，优先不改料，' + scope[policy] + '，' + (cut ? '必要时只许缩短手柄' : '仅保留原件')
export function intent(text: string) {
  const words = text.replace(/[\s，,、。；;]+/g, '')
  const m = words.match(
    /^(?:沿用|保留)原孔(?:优先不改料|尽量保留原件)?(方向固定|换向需协商|方向可选)(仅保留原件|不许改料|必要时只许缩短手柄)$/
  )
  if (!m) return null
  const policy = (Object.keys(scope) as Policy[]).find((k) => scope[k] === m[1])!
  return { policy, cut: m[2] === '必要时只许缩短手柄' }
}

type Axial = {
  drawing: string
  stroke: string
  pinMin: number
  pinMax: number
  plateMin: number
  plateMax: number
  travelMin: number
  travelMax: number
  recess: number
}
type Grip = {
  owner: string
  bite: number
  width: number
  drop: number
  overhang: number
  window: number[]
}
export type Study = Task & { axial: Axial | null; grip: Grip | null; directions: Axis[] }
type Evidence = { lower: number; safe: boolean; status: string }
type Gaps = { handle: number; tool: number; window: number }
export type Variant = {
  axis: Axis
  state: 'ready' | 'ask' | 'blocked'
  issues: string[]
  review: Result['review']
  margin: number | null
  removed: number
  witness: string
  axial: { length: number; release: number; recess: number; margins: number[] } | null
  grip: {
    base: Evidence
    beam: Evidence | null
    window: number
    bounds: number[]
    sweep: number[]
  } | null
  sweep: Evidence | null
  beforeGaps: Gaps | null
  adjacent: { reach: number; gaps: Gaps } | null
}
export type Board = {
  comparison: {
    request: Study
    preview: string
    rules: { reference: Axis; policy: Policy; cut: boolean }
    recommended: Axis | null
    order: Axis[]
    discuss: Axis | null
    rows: Variant[]
  }
  models: Record<Axis, { original: MeshData; candidate: MeshData; grip?: MeshData }>
  beam?: MeshData
}

export const trial = {
  drawing: '轴向 T1',
  stroke: '行程 S3',
  pinMin: '7.9',
  pinMax: '8.1',
  plateMin: '9.8',
  plateMax: '10.2',
  travelMin: '11.5',
  travelMax: '12.5',
  recess: '1.5',
  owner: '工具 G1',
  bite: '2',
  width: '4',
  drop: '1.5',
  overhang: '0.4',
  left: '23',
  right: '45',
  bottom: '-16',
  top: '-6',
}
export type Details = typeof trial
type Key = keyof Details
export const axialFields: Key[] = [
  'drawing',
  'stroke',
  'pinMin',
  'pinMax',
  'plateMin',
  'plateMax',
  'travelMin',
  'travelMax',
  'recess',
]
export const gripFields: Key[] = [
  'owner',
  'bite',
  'width',
  'drop',
  'overhang',
  'left',
  'right',
  'bottom',
  'top',
]
export type Draft = { text: string; axes: Axis[]; values: Details }

export function resetFields(keys: Key[]) {
  return Object.fromEntries(keys.map((k) => [k, ''])) as Partial<Details>
}
export function begin(saved?: Study): Draft {
  const values = { ...trial }
  const g = saved?.grip
  const input = {
    ...saved?.axial,
    ...g,
    left: g?.window[0],
    bottom: g?.window[1],
    right: g?.window[2],
    top: g?.window[3],
  }
  for (const k of Object.keys(values) as Key[]) values[k] = String(input[k] ?? '')
  return {
    text: saved?.instruction ?? statement('ask', false),
    axes: saved?.directions ?? [...axes],
    values,
  }
}

export function taskFor(task: Task, draft: Draft, reference: Axis): Study {
  const parsed = intent(draft.text)
  if (!parsed) throw Error('请用下方选项明确朝向与缩短权限。')
  const values = draft.values
  function number(key: Key) {
    const v = values[key].trim()
    if (!/^[-+]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(v) || Math.abs(+v) > 1000)
      throw Error('请补齐轴向和工具尺寸，未知时清空该组。')
    return +v
  }
  const any = (fields: Key[]) => fields.some((k) => values[k].trim())
  const { drawing, stroke, owner } = values
  if (any(axialFields) && (!drawing.trim() || !stroke.trim())) throw Error('请注明轴向图样与行程来源。')
  if (any(gripFields) && !owner.trim()) throw Error('请填写工具及操作窗口来源。')
  const axial = any(axialFields)
    ? {
        drawing,
        stroke,
        pinMin: number('pinMin'),
        pinMax: number('pinMax'),
        plateMin: number('plateMin'),
        plateMax: number('plateMax'),
        travelMin: number('travelMin'),
        travelMax: number('travelMax'),
        recess: number('recess'),
      }
    : null
  const grip = any(gripFields)
    ? {
        owner,
        bite: number('bite'),
        width: number('width'),
        overhang: number('overhang'),
        drop: number('drop'),
        window: [number('left'), number('bottom'), number('right'), number('top')],
      }
    : null
  const directions =
    parsed.policy === 'fixed'
      ? [reference]
      : axes.filter((n) => n === reference || draft.axes.includes(n))
  return { ...task, instruction: draft.text, directions, axial, grip, manual: null }
}

export function eligible(row: Variant | undefined, denied: Axis[]) {
  return !!row && row.state === 'ready' && !denied.includes(row.axis) && row.issues.length === 0
}

export function choose(board: Board, row: Variant, denied: Axis[]) {
  if (!eligible(row, denied) || !board.comparison.order.includes(row.axis))
    throw Error('当前选择需要重新核对。')
  return {
    pick: row.axis,
    preview: board.comparison.preview,
    witness: row.witness,
    veto: denied,
    confirmed: true,
    remove: true,
    trial: true,
  }
}

// Midpoint of the closest interval on the tool's vertical path, clipped to the available travel.
export function closest(bounds: number[], beam: { lo: number[]; hi: number[] }, limit: number) {
  const clamp = (x: number) => Math.min(limit, Math.max(0, x))
  return +(0.5 * (clamp(bounds[2] - beam.hi[2]) + clamp(bounds[5] - beam.lo[2]))).toFixed(6)
}
export function view(board: Board, row: Variant): Result {
  const { models, comparison, beam } = board
  const { original, candidate, grip } = models[row.axis]
  const { review } = row
  const reference = comparison.rules.reference
  return {
    review,
    original,
    candidate,
    beam,
    grip,
    ghost: reference !== row.axis ? models[reference].original : undefined,
    toolStation:
      row.grip && comparison.request.beam
        ? closest(
            row.grip.bounds,
            comparison.request.beam,
            comparison.request.axial?.travelMax ?? comparison.request.travel
          )
        : undefined,
    maxTravel: comparison.request.axial?.travelMax,
  }
}

export const reasons: Record<string, string> = {
  shortGuide: '极限导向长度不足，核对最短轴伸或最薄板。',
  shortStroke: '最短行程不能让最长销完全退出并留足净空。',
  tip: '顶端余量不足，请核对最薄板和最长轴伸。',
  noAxial: '缺轴伸、板厚或行程极限。',
  noGrip: '缺工具包络和操作窗口。',
  bite: '工具搭接长度超过手柄端距。',
  sweepBase: '最大扫掠与基座的关系异常。',
  toolBase: '工具距基座不足。',
  window: '工具伸出可用窗口或边距不足。',
  toolBeam: '工具经过横梁时没有足够空间。',
  longRail: '最大行程或最长销经过横梁时空间不足。',
}
