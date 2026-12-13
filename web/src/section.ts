// RULE-0006. All distances in mm. The support is symmetric about vertical.
export const angles = [90, 100, 110, 120] as const
export const diameters = [20, 32] as const
export type Diameter = (typeof diameters)[number]
export type Angle = (typeof angles)[number]
export const chosenHeight = { 20: 47.79, 32: 40.47 }
export const baselineAngle = 110
export const processLimits = { min: 0, max: 0.1 }
const rad = Math.PI / 180
const minZ = 59.9
const maxZ = 60.1

export function checkSection(d: Diameter, angle: Angle, dev: number, h?: number) {
  if (
    !diameters.includes(d) ||
    !angles.includes(angle) ||
    !Number.isFinite(dev) ||
    dev < processLimits.min ||
    dev > processLimits.max ||
    (h !== undefined && !Number.isFinite(h))
  )
    throw RangeError('超出工位算例的输入范围。')

  const rMin = (d - 0.1) / 2,
    rMax = (d + 0.1) / 2
  const lo = (angle / 2 - 0.02) * rad,
    hi = (angle / 2 + 0.02) * rad
  const xMin = rMin * Math.cos(hi),
    xMax = rMax * Math.cos(lo)
  const liftMin = rMin / Math.sin(hi),
    liftMax = rMax / Math.sin(lo)
  const low = minZ + dev - liftMin,
    high = maxZ - dev - liftMax
  const first = Math.ceil(low * 100),
    last = Math.floor(high * 100)
  const height = h ?? Math.round((low + high) * 50) / 100
  const zMin = height - dev + liftMin,
    zMax = height + dev + liftMax
  const contact = xMin >= 5.5 && xMax <= 12
  const margin = Math.min(zMin - minZ, maxZ - zMax)
  const onGrid = Number.isInteger(Number((height * 100).toPrecision(14)))
  // Exact boundary cases require interval arithmetic outside this demonstrator.
  // Retain a separate status at round-off distance. Never add slack to the limits.
  const uncertain = [
    xMin - 5.5,
    xMax - 12,
    margin,
    low - high,
    low - Math.round(low * 100) / 100,
    high - Math.round(high * 100) / 100,
  ].some((delta) => Math.abs(delta) < 1e-11)
  const grid = first <= last
  const ok = contact && grid && onGrid && margin >= 0 && !uncertain
  const reason = uncertain
    ? '临界待复核'
    : !contact
      ? '接触越界'
      : low > high
        ? '无可行高度'
        : !grid
          ? '无可用步距'
          : !onGrid
            ? '非网格值'
            : margin < 0
              ? '轴高超限'
              : '截面满足'
  return {
    d,
    angle,
    height,
    xMin,
    xMax,
    zMin,
    zMax,
    margin,
    low,
    high,
    first,
    last,
    grid,
    contact,
    ok,
    reason,
    uncertain,
  }
}

export function compareStation(dev: number, locked: boolean) {
  const current = diameters.map((d) => checkSection(d, baselineAngle, dev, chosenHeight[d]))
  const choices = angles.map((angle) => ({
    angle,
    pair: diameters.map((d) => checkSection(d, angle, dev)),
  }))
  const common = choices.filter((option) => option.pair.every((s) => s.ok))
  const same = common.find((option) => option.angle === baselineAngle) ?? common[0]
  // Preserve installed hardware if it still fits. A locked angle cannot be split.
  const alternative =
    same?.pair ??
    (locked
      ? undefined
      : diameters.map((_, i) =>
          current[i].ok ? current[i] : choices.map((option) => option.pair[i]).find((s) => s.ok)
        ))
  const fits = alternative?.every((s) => s?.ok)
  return { current, choices, common, alternative: fits ? alternative : undefined }
}
