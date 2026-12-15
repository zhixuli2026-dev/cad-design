import type { XYZ, MeshData } from './model'
import type { Exercise } from './practiceData'
import type { Study, Shaft, Land, End } from './shaftStudy'
import type { Report, Setup } from './retainerStudy'
import type { Result } from './windowStudy'

export type Side = 'left' | 'right'
type Limits = {
  diameter?: number
  land?: string
  side?: Side
  access?: Side | 'none'
  reach?: number
  tool?: number
  drive?: Setup['drive']
}
export type Locks = {
  basis: string
  target: string | null
  side: Side | null
  drive: Setup['drive'] | null
  reach: number | null
  tool: number | null
}
export type Inquiry = { sha256: string; size: number; brief: string; locks: Locks | null }
export type Proposal = {
  end: End
  window: [number, number] | null
  available: [number, number] | null
  reach: number | null
  y: number | null
  slack: number | null
  issues: string[]
  geometry: {
    ok: boolean
    area: number
    contacts: Record<string, { gap: number; volume: number; status: string }>
  } | null
  axes: number[][] | null
  fixed: string | null
  parent: string | null
  extremes: { y: number; entry: boolean; support: string; edges: number[]; hits: string[] }[]
  checks: Report['checks']
}
export type FirstReport = {
  format: string
  provisional: true
  query: Inquiry
  basis: string
  source: string
  station: string
  length: number
  diameter: number
  center: XYZ
  rotation: XYZ[]
  axis: string
  interpreted: Limits
  requirements: Limits
  target: Land | null
  choices: Land[]
  setup: Setup
  budget: Record<string, number>
  limits: Report['limits']
  toolChecks: Report['checks']
  alternatives: Proposal[]
  chosen: Proposal | null
  outcome: 'choose' | 'ready' | 'blocked'
}
export type FirstReceipt = { report: FirstReport; fingerprint: string }
export type ProposalView = FirstReceipt & {
  data: Exercise
  result: Result
  workpiece: Shaft
  centered: Study
  placed: Study | null
  stop: MeshData | null
}
export type Approval = {
  operation: string
  query: Inquiry
  expected: string
  decision: 'create'
  axis: string
  confirm: { basis: string; target: string; end: string }
  title: string
  reason: string
  todo: string
}
export function startCommand(x: FirstReceipt, title: string, reason: string, todo: string): Approval {
  const r = x.report
  if (
    r.outcome !== 'ready' ||
    !r.chosen ||
    !r.target ||
    r.chosen.issues.length ||
    !r.chosen.geometry?.ok
  )
    throw Error('请先确认可行方案。')
  return {
    operation: crypto.randomUUID(),
    decision: 'create',
    query: r.query,
    expected: x.fingerprint,
    axis: r.axis,
    confirm: { basis: r.basis, target: r.target.key, end: r.chosen.end.key },
    title: title.trim(),
    reason: reason.trim(),
    todo: todo.trim(),
  }
}

export type Controls = {
  brief: string
  target: string
  side: Side | ''
  drive: Setup['drive'] | ''
  reach: string
  tool: string
}
export const initial: Controls = { brief: '', target: '', side: '', drive: '', reach: '', tool: '' }
function dimension(raw: string, lo: number, hi: number, label: string) {
  if (!raw.trim()) return null
  const val = Number(raw)
  if (!/^\d+(?:\.\d{1,3})?$/.test(raw.trim()) || val < lo || val > hi)
    throw Error(label + '应为 ' + lo + ' 至 ' + hi + ' mm，最多三位小数。')
  return val
}
export function inquiry(
  file: { sha256: string; raw: Blob },
  controls: Controls,
  basis?: string
): Inquiry {
  const { brief, target, side, drive, reach, tool } = controls
  if (!basis && (target || side || drive || reach || tool)) throw Error('请重新读取这份工件。')
  return {
    sha256: file.sha256,
    size: file.raw.size,
    brief: brief.trim(),
    locks:
      basis && (target || side || drive || reach || tool)
        ? {
            basis,
            target: target || null,
            side: side || null,
            drive: drive || null,
            reach: dimension(reach, 4, 20, '外伸'),
            tool: dimension(tool, 11, 18, '套筒外径'),
          }
        : null,
  }
}
