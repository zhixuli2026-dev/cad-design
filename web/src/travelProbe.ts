type Travel = {
  status: string
  where?: string
  start?: number
  required?: number
  reserve?: number
  distance: number
  at?: number
}

// The controlling body's gap can close by at most the distance travelled.
// Stay inside half the available gap budget. All bodies still need a new study.
export function travelProbe(
  rows: { offset: number; terminal?: boolean; travel?: Travel }[],
  manual: string | null,
  recommended: number | null
) {
  if (manual !== null || recommended !== null) return
  const trip = rows.find(
    (row) => row.terminal && row.travel?.where === 'inside' && row.travel.status === 'fail'
  )?.travel
  if (!trip?.start || !trip.required || !trip.at || !trip.reserve) return
  const spare = trip.start - trip.required
  const distance = Number((Math.min(spare, trip.at) / 2).toFixed(7))
  if (
    distance > 0 &&
    distance < trip.distance &&
    distance < trip.at &&
    distance + trip.reserve < spare &&
    !rows.some((v) => v.offset === distance)
  )
    return { distance, spare, at: trip.at, target: trip.distance }
}
