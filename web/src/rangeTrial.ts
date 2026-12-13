// A trial between a measuring position that cannot unload and a reachable
// position outside the working range. No inference of feasibility here.
type Sample = { status: string; reason: string; at: number; distance?: number }
type Row = {
  offset: number
  mechanical?: boolean
  sight?: { status: string; selected: number; samples: Sample[] }
}
export function rangeTrial(rows: Row[], manual: string | null, recommended: number | null) {
  if (manual !== null || recommended !== null) return
  for (let i = 1; i < rows.length; i++) {
    const a = rows[i - 1],
      b = rows[i]
    if (
      a.mechanical !== false ||
      a.sight?.status !== 'pass' ||
      !b.mechanical ||
      b.sight?.status !== 'fail'
    )
      continue
    const miss = b.sight.samples[b.sight.selected]
    if (!miss || !['long', 'short'].includes(miss.reason)) continue
    const offset = Number(((a.offset + b.offset) / 2).toFixed(7))
    if (a.offset < offset && offset < b.offset) return { offset, low: a.offset, high: b.offset }
  }
}
