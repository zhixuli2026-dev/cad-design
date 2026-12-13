import type { Sight, Reading } from './Sight'

export type Duty = {
  code: string
  revision: string
  owner: 'A' | 'B' | 'either' | 'pending'
  sight: Sight
}
export type Inspection = { tasks: Duty[]; source: string; mode: 'same' | 'split'; confirmed: boolean }
export type Result = Reading & { code: string }
export type Position = { offset: number; mechanical?: boolean; eligible: boolean; readings?: Result[] }
export type Coverage = {
  state: 'ready' | 'pending' | 'conflict' | 'uncovered' | 'review' | 'disjoint' | 'capacity'
  tasks: { code: string; passed: number[]; review: number[] }[]
  layouts: { station: 'A' | 'B'; index: number; codes: string[] }[]
  common: number[]
  uncovered: string[]
  pending: string[]
}
export type Stored = {
  coverage: Coverage
  positions: { offset: number; pose: { x: number; y: number; z: number }; readings: Result[] }[]
}
export function resetGroup(g: Inspection): Inspection {
  return {
    ...g,
    confirmed: false,
    tasks: g.tasks.map((t) => ({ ...t, sight: { ...t.sight, confirmed: false } })),
  }
}

export function groupReady(g: Inspection) {
  const codes = g.tasks.map((t) => t.code.trim())
  return (
    !!g.source.trim() &&
    new Set(codes).size === codes.length &&
    g.tasks.every(
      (t) => /^[A-Z0-9][A-Z0-9._-]{0,19}$/.test(t.code.trim()) && t.revision.trim() && t.sight.confirmed
    )
  )
}
export function midpoint(state: Coverage['state'], rows: Position[], manual: string | null) {
  if (state !== 'disjoint' || manual !== null) return
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1],
      b = rows[i]
    if (!a.mechanical || !b.mechanical || !a.readings || !b.readings) continue
    const feasible = a.readings.every((r, j) => {
      const q = b.readings![j]
      return (
        (r.status === 'pass' && q.status === 'pass') ||
        (r.status === 'pass' && q.reason === 'long') ||
        (q.status === 'pass' && r.reason === 'short') ||
        (r.status === 'pass' && q.reason === 'short') ||
        (q.status === 'pass' && r.reason === 'long')
      )
    })
    const mid = Number(((a.offset + b.offset) / 2).toFixed(7))
    if (feasible && a.offset < mid && mid < b.offset) return mid
  }
}

function sameInput(a: unknown, b: unknown): boolean {
  if (typeof a === 'string') return a.trim() === b
  if (a && typeof a === 'object' && b && typeof b === 'object')
    return (
      Object.keys(a).length === Object.keys(b).length &&
      Object.entries(a).every(([key, v]) => sameInput(v, (b as Record<string, unknown>)[key]))
    )
  return a === b
}

export function matches(
  g: Inspection,
  request: Inspection | undefined,
  result: Coverage | undefined,
  rows: Position[],
  recommended: number | null
) {
  if (!result || !sameInput(g, request) || result.tasks.length !== g.tasks.length || !rows.length)
    return false
  const tasks = g.tasks
  if (
    !rows.every(
      (r) =>
        r.readings?.length === tasks.length &&
        r.readings.every((v, i) => v.code === tasks[i].code.trim() && v.samples[v.selected])
    )
  )
    return false
  for (const [i, t] of tasks.entries()) {
    const c = result.tasks[i]
    if (
      t.code.trim() !== c.code ||
      !sameInput(
        rows.flatMap((r, j) => (r.mechanical && r.readings![i].status === 'pass' ? [j] : [])),
        c.passed
      )
    )
      return false
  }
  const ready = result.state === 'ready'
  if (
    ready &&
    (tasks.some((t) => t.owner === 'pending') || result.pending.length || result.uncovered.length)
  )
    return false
  if (ready || result.state === 'pending') {
    const codes = result.layouts.flatMap((l) => l.codes)
    if (
      codes.length !== tasks.length ||
      new Set(codes).size !== tasks.length ||
      new Set(result.layouts.map((l) => l.station)).size !== result.layouts.length ||
      result.layouts.length > (g.mode === 'same' ? 1 : 2)
    )
      return false
    for (const l of result.layouts) {
      if (!l.codes.length || !['A', 'B'].includes(l.station) || !rows[l.index]?.mechanical) return false
      for (const code of l.codes) {
        const i = tasks.findIndex((t) => t.code.trim() === code)
        if (
          i < 0 ||
          !['pending', 'either', l.station].includes(tasks[i].owner) ||
          !result.tasks[i].passed.includes(l.index)
        )
          return false
      }
    }
  } else if (result.layouts.length) return false
  const selected = rows.findIndex((r) => r.eligible)
  return (
    recommended === (selected < 0 ? null : selected) &&
    rows.every((r, i) => r.eligible === (ready && result.layouts.some((l) => l.index === i)))
  )
}
