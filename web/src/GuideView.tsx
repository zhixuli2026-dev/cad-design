import { useMemo, useState } from 'react'
import type { MeshData } from './model'
import type { ComparisonLayers } from './scene'
import { direction, display, fmt } from './datumData'
import { View } from './DatumView'
import {
  linkKey,
  selected,
  type Read,
  type Links,
  type Key,
  type Result,
  type Placement,
} from './guideData'
import './datum.css'

type Props = {
  base: MeshData
  data: Read
  links: Links
  place?: Placement
  result?: Result
  active: boolean
  change: (d: Partial<Links>) => void
  warn: (s: string) => void
  after: boolean
  travel: number
  move: (v: number) => void
}
const keyName: Record<Key, string> = {
  pin: '销轴',
  shoulder: '销肩',
  bore: '通孔',
  seat: '底面',
  clock: '方向',
  side: '手柄端',
}
function Picker({
  base,
  data,
  links,
  change,
  warn,
  part,
}: { part?: boolean } & Pick<Props, 'base' | 'data' | 'links' | 'change' | 'warn'>) {
  const [choice, focus] = useState<Key>()
  const { tool, fixed } = data
  const items = part
    ? [
        [tool.pin, '销轴　Ø' + tool.diameter],
        [tool.shoulder, '销肩'],
        ...tool.sides.map((f) => [f.id, '手柄端 ' + direction(f.n) + ' · ' + f.span[0] + ' mm']),
      ]
    : [
        ...fixed.bores.map((b) => [b.id, '通孔　Ø' + b.diameter + ' · Y ' + b.y]),
        [fixed.seat, '底面'],
        ...fixed.directions.map((d) => [d.id, '方向 ' + direction(d.n)]),
      ]
  const scene = useMemo<ComparisonLayers>(
    () => ({
      local: true,
      chunks: [{ mesh: part ? data.mesh : base, color: part ? 0x138179 : 0x93aacc, selectable: true }],
      outlines: [],
    }),
    [part, data, base]
  )
  function choose(id: number) {
    const name = linkKey(data, !!part, id)
    if (!name) {
      warn('此面不能用于本次定位。请选择圆柱面、止肩或侧面。')
      return
    }
    focus(name)
    change({ [name]: id })
  }
  const id = choice ? (links[choice] ?? undefined) : undefined
  const prefix = part ? 'P' : 'B'
  return (
    <section className="dt-pick">
      <View
        kind={part ? 'part' : 'base'}
        title={part ? '导向销 · 局部系' : '基座 · 总装系'}
        geometry={scene}
        bounds={part ? tool.bounds : fixed.bounds}
        onPick={choose}
        id={id}
        planes={part ? tool.planes : undefined}
      />
      <div>
        <select
          aria-label={part ? '选择销上基准' : '选择基座基准'}
          value={id ?? ''}
          onChange={(e) => choose(+e.target.value)}
        >
          <option value="" disabled>
            {choice ? keyName[choice] + ' · 重新选择' : '点选或展开选择基准'}
          </option>
          {items.map(([n, title]) => (
            <option key={n} value={n}>
              {prefix}
              {n}　{title}
            </option>
          ))}
        </select>
      </div>
    </section>
  )
}
export default function GuideView(props: Props) {
  const { base, data, place, result, active, after, travel, move } = props
  const p = place?.center ?? data.fixed.bounds
  const bore = place?.bore ?? data.fixed.bores[0]
  const limit = result?.maxTravel ?? result?.review.request.travel ?? 0
  const row = result && selected(result, after)
  const layers = useMemo<ComparisonLayers>(() => {
    const scene: ComparisonLayers = {
      local: true,
      chunks: [{ mesh: base, color: 0xa2bad4 }],
      outlines: [],
    }
    if (result) {
      if (result.beam) scene.chunks.push({ mesh: result.beam, color: 0xc08757 })
      scene.chunks.push({
        mesh: after ? result.candidate : result.original,
        color: after ? 0x088876 : 0xa44b5b,
        shift: [0, 0, -travel],
      })
      if (result.grip) scene.chunks.push({ mesh: result.grip, color: 0x7752ac, shift: [0, 0, -travel] })
      if (result.ghost) {
        scene.outlines.push(result.ghost)
        scene.outlineShift = [0, 0, -travel]
      } else if (after && result.review.before.reach !== result.review.after.reach) {
        scene.outlines.push(result.original)
        scene.outlineShift = [0, 0, -travel]
      }
    } else if (place) {
      scene.chunks.push({
        mesh: display(data.mesh, place.matrix),
        color: place.state === 'conflict' ? 0xaa4257 : 0x168b7e,
      })
    }
    return scene
  }, [base, result, after, travel, place, data])
  const bounds = useMemo(() => {
    const z = data.fixed.bottom
    const size = Math.max(12, data.tool.depth + 2, ...data.tool.sides.map((s) => s.span[0] + 1))
    return [bore.x - size, bore.y - size, z - size - limit, bore.x + size, bore.y + size, z + size]
  }, [bore, data, limit])
  const event = result?.review.before.rail?.intervals[0]
  return (
    <main className={'dt-stage gd-stage' + (active ? '' : ' gd-large')}>
      {active && (
        <div className="dt-models">
          <Picker {...props} part />
          <Picker {...props} />
        </div>
      )}
      <section className="dt-compare">
        <View kind="assembly" underside geometry={layers} bounds={bounds} title="总装 · 基座下方" />
        {result ? (
          <div className="gd-motion">
            <div className="pr-row">
              <b>向下抽出 {fmt(travel)} mm</b>
              <small>
                {row?.rail?.intervals.some((hit) => hit.exit[0] <= travel && travel <= hit.exit[1])
                  ? '接触区段'
                  : (result.maxTravel ? '最大行程 ' : '行程 ') + limit + ' mm'}
              </small>
            </div>
            <input
              type="range"
              min={0}
              max={limit}
              step=".01"
              aria-label="抽出行程"
              value={travel}
              onChange={(e) => move(+e.target.value)}
            />
            <div className="pr-options gd-stops">
              <button onClick={() => move(0)}>就位</button>
              {event && (
                <button onClick={() => move((event.exit[0] + event.exit[1]) / 2)}>原件受阻段</button>
              )}
              {result.toolStation != null && (
                <button onClick={() => move(result.toolStation!)}>工具最近处</button>
              )}
              <button onClick={() => move(limit)}>完全抽出</button>
            </div>
          </div>
        ) : (
          <div className="dt-coord">
            {place && (
              <>
                销肩中心　{p.map(fmt).join(' / ')} mm
                <span>
                  孔轴　X {bore.x}　Y {bore.y}
                </span>
              </>
            )}
          </div>
        )}
      </section>
      <div className="dt-caption">
        {result
          ? result.grip
            ? '紫色为工具 · 铜色为横梁 · 虚线对照起始原件'
            : '铜色为横梁 · 虚线为原手柄 · 反向拖动查看装入'
          : '拖动旋转 · Shift 平移 · 滚轮缩放 · 按 0 复位'}
        　仅显示接口附近的几何
      </div>
    </main>
  )
}
