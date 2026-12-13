type Row = {
  offset: number
  deviation?: { status: string; reserve: number; deficit?: number; witness?: { status: string } }
}
type Study = {
  recommended: number | null
  request: { deviation?: { scope: string }; manual: string | null }
  options: Row[]
}

// This helper can suggest a trial only. The API computes a fresh complete study.
// A fixed counterexample needs at least its distance deficit in translation.
// When the next point violates the actual upper limit, try the residual middle.
export function trialBetween(study?: Study) {
  if (
    !study ||
    study.recommended !== null ||
    study.request.manual !== null ||
    study.request.deviation?.scope !== 'actual'
  )
    return
  for (let i = 1; i < study.options.length; i++) {
    const a = study.options[i - 1],
      b = study.options[i]
    const miss = a.deviation,
      edge = b.deviation
    if (
      miss?.status !== 'fail' ||
      miss.witness?.status !== 'separate' ||
      !miss.deficit ||
      edge?.status !== 'outside' ||
      !edge.deficit
    )
      continue
    const low = a.offset + miss.deficit
    const high = b.offset - edge.deficit
    const offset = Number(((low + high) / 2).toFixed(7))
    if (low + miss.reserve < offset && offset < high && a.offset < offset && offset < b.offset)
      return { from: a.offset, short: miss.deficit, ceiling: high, offset }
  }
}
