import type { ComparisonLayers } from './scene'
import type { XYZ } from './model'
import type { SessionView } from './changeData'
import { preview } from './locatorData'
import { frame, crossbar, jaw, type Spec, type Trial } from './saddleData'
export function assembly(
  session: SessionView,
  p: Spec,
  r: Trial | undefined,
  t: number,
  compare: boolean
): ComparisonLayers {
  const layers: ComparisonLayers = { local: true, chunks: [], outlines: [] }
  const { x: dx, opening } = frame(t)
  const shift: XYZ = [dx, 0, 0]
  const b = session.report
  for (const key of ['setting0', 'setting1']) {
    layers.chunks.push({ mesh: b.meshes[key], color: 0xd69b40, shift })
  }
  layers.chunks.push({
    mesh: r?.meshes.saddle ?? crossbar(p),
    color: p.issues.some((k) => k !== 'authority') ? 0xc96139 : 0x16877b,
    shift,
  })
  for (const [key, box] of Object.entries(p.tools)) {
    const y = key === 'stop' ? 0 : key === 'jaw0' ? -opening : opening
    layers.chunks.push({ mesh: r?.meshes[key] ?? jaw(box), color: 0x525e78, shift: [dx, y, 0] })
  }
  const front = p.origin[0] + dx
  layers.probe = [
    [front + Math.min(p.depth, 4.5), -p.spacing / 2, 22],
    [front + 2.75, -3 - opening, 46],
  ]
  if (compare) {
    const first = p.initial
    layers.outlines.push(crossbar(p, first.nominalWidth, 4.5))
    for (const sign of [-1, 1]) {
      layers.outlines.push(
        preview({ ...b.plan, land: first.land }, [b.plan.basis.base, (sign * first.spacing) / 2 + 2, 22])
      )
    }
    layers.outlineShift = shift
  }
  return layers
}
