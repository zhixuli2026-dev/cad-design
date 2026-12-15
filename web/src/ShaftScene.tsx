import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Tool, Compass } from './Viewport'
import type { MeshData } from './model'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'
import type { Shaft, Study } from './shaftStudy'

function reset(v: CADScene, whole: boolean, comparison = false) {
  v.aim('front')
  v.rotate(whole ? (comparison ? 26 : 75) : 21, whole ? 29 : 41)
  v.zoom(whole ? (comparison ? 1.49 : 1.32) : 1.43)
}

export default function ShaftScene({
  data,
  result,
  shaft,
  study,
  index,
  select,
  choose,
  compare,
}: {
  data: Exercise
  result: Result
  shaft: Shaft
  study: Study
  index: number
  select: (face: number) => void
  choose: (i: number) => void
  compare?: {
    stop: MeshData | null
    first?: boolean
    focus?: string
    focusEvent?: number
    old: boolean
    label: string
    changes?: { y: [number, number]; old: number; new: number }[]
  }
}) {
  const [whole, show] = useState(!!compare)
  const [pose, update] = useState<Pose>()
  const host = useRef<HTMLDivElement>(null)
  const view = useRef<CADScene | null>(null)
  const pick = useRef(select)
  const { lands, planes, length } = shaft.part
  const { offset, pitch } = study.request
  const geometry = useMemo(() => {
    const world = { ...data.meshes, ...data.shapes[pitch], ...result.meshes }
    const layers: ComparisonLayers = {
      local: true,
      chunks: [],
      outlines: [],
      probe: study.rays.flatMap((r) => [
        r.origin,
        r.point ?? ([0, r.origin[1], r.origin[2]] as typeof r.origin),
      ]),
    }
    if (whole) {
      layers.chunks.push(
        { mesh: world.seat, color: compare?.focus === 'seat' ? 0xec6340 : 0x7696bc },
        { mesh: world.head, color: compare?.focus === 'head' ? 0xec6340 : 0x21978c },
        { mesh: world.base, color: compare?.focus === 'base' ? 0xec6340 : 0x92a8bf },
        { mesh: world.neighbor, color: 0xbc9663 },
        { mesh: world.carrier, color: compare?.focus === 'carrier' ? 0xec6340 : 0x356cca }
      )
    }
    if (whole && compare?.stop)
      layers.chunks.push({ mesh: compare.stop, color: compare?.focus === 'stop' ? 0xec6340 : 0xd29045 })
    if (study.request.screen && world.screen)
      layers.chunks.push({
        mesh: world.screen,
        color: compare?.focus === 'screen' ? 0xec6340 : 0xbc5926,
      })
    for (const [i, face] of shaft.mesh.faces.entries()) {
      const land = lands.find((s) => s.face === face.id)
      const plane = planes.find((s) => s.face === face.id)
      const color =
        study.target?.face === face.id
          ? 0x356cca
          : study.datum?.face === face.id
            ? 0x21978c
            : land
              ? land.diameter === shaft.diameter
                ? 0xb4c6d9
                : 0x7f9ab7
              : plane?.side === 'shoulder'
                ? 0x9aafc9
                : 0x88bcb9
      layers.chunks.push({
        mesh: { faces: [face], edges: i === 0 ? shaft.mesh.edges : [] },
        color,
        shift: study.placement.center,
        selectable: !compare?.old,
        instance: 'workpiece',
      })
    }
    const half = Math.max(19, length / 2 + 5)
    const b = whole ? Math.max(40, half) : half
    return {
      mesh: world.seat,
      blocked: false,
      layers,
      bounds: whole ? [-36, -b, 20, 46, b, 94] : [-17, -b, 43, 22, b, 77],
    }
  }, [
    whole,
    study,
    shaft,
    lands,
    planes,
    length,
    data,
    pitch,
    result.meshes,
    compare?.stop,
    compare?.old,
    compare?.focus,
  ])
  useLayoutEffect(() => {
    pick.current = select
  }, [select])
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      update,
      (s) => {
        if (s.instance === 'workpiece' && s.index !== undefined) pick.current(s.index)
      },
      () => {}
    )
    view.current = v
    return () => {
      v.dispose()
      view.current = null
    }
  }, [])
  useLayoutEffect(() => {
    view.current!.loadSupport(geometry.mesh, [0, 0, 0], [], 'installed', geometry)
  }, [geometry])
  // A replacement must stay in the original camera, even when face identities change.
  const cameraKey = compare ? 'workpiece-change' : shaft.basis
  useLayoutEffect(() => reset(view.current!, whole, !!compare), [whole, cameraKey])
  useLayoutEffect(() => {
    if (compare?.focusEvent) show(true)
  }, [compare?.focusEvent])
  const probe = pose?.probe
  const pos = (y: number) => 50 + (100 * y) / (length + 16) + '%'
  return (
    <section className="pr-dock" aria-label="轴段定位视图">
      <div className="workspace">
        <div
          className="model-view"
          tabIndex={0}
          ref={host}
          role="region"
          aria-label={
            compare
              ? compare.old
                ? '原件只读，方向键旋转，0 复位'
                : compare.first
                  ? '选择测量外圆或定位端，方向键旋转，0 复位'
                  : '点新版外圆选目标，方向键旋转，0 复位'
              : '点外圆选目标，点端面选基准，方向键旋转，0 复位'
          }
          onKeyDown={(e) => {
            if (e.key === '0') reset(view.current!, whole, !!compare)
            const d: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (d[e.key]) {
              e.preventDefault()
              view.current?.rotate(...d[e.key])
            }
          }}
        />
        {probe?.length === 4 &&
          study.rays.map((r, i) => {
            const [x, y] = probe[2 * i],
              [a, b] = probe[2 * i + 1]
            const dx = i ? 50 : -50,
              dy = whole ? (i ? -75 : 65) : i ? -104 : -68
            const ink = index === i ? '#154dc6' : '#34526f'
            return (
              <div className="co-ray" key={r.code}>
                <svg aria-hidden className="pr-probe">
                  <line x1={x} y1={y} x2={a} y2={b} stroke="white" strokeWidth={5} />
                  <line
                    x1={x}
                    y1={y}
                    x2={a}
                    y2={b}
                    stroke={ink}
                    strokeWidth={2}
                    strokeDasharray={r.point ? undefined : '4 3'}
                  />
                  <circle cx={x} cy={y} r={3} stroke={ink} strokeWidth={1.5} fill="white" />
                  <line x1={a} y1={b} x2={a + dx} y2={b + dy} stroke={ink} strokeDasharray="4 3" />
                  {r.point && (
                    <circle
                      cx={a}
                      cy={b}
                      r={index === i ? 5 : 3}
                      fill={ink}
                      stroke="white"
                      strokeWidth={1.5}
                    />
                  )}
                </svg>
                <button
                  style={{ left: a + dx, top: b + dy }}
                  aria-pressed={index === i}
                  aria-label={'核对 ' + r.code}
                  onClick={() => choose(i)}
                >
                  {r.code}
                </button>
              </div>
            )
          })}
        <div className="pr-tabs">
          <button aria-pressed={!whole} onClick={() => show(false)}>
            工件
          </button>
          <button aria-pressed={whole} onClick={() => show(true)}>
            总装
          </button>
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, whole, !!compare)}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => view.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => view.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(v) => view.current?.aim(v)} />}
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          <b>
            {compare
              ? compare.label
              : study.target
                ? '已选 ' + study.target.name + ' · Ø' + study.target.diameter
                : '点选目标外圆'}{' '}
            · {study.datum ? '基准 ' + study.datum.name : 'Y 向自由'}
          </b>
        </div>
      </div>
      <div className="pr-strip sh-strip">
        <div className="pr-row">
          <b>轴向投影 · 总装 +Y →</b>
          <span>工件中点 Y {offset}</span>
        </div>
        <div className="sh-profile" aria-label="沿 Y 选择外圆">
          {lands.map((s) => {
            const w = (100 * (s.high - s.low)) / (length + 16)
            return (
              <button
                key={s.key}
                title={s.name + ' · Ø' + s.diameter}
                aria-pressed={study.target?.key === s.key}
                aria-label={'选择外圆 ' + s.name}
                style={{ left: pos(s.low + offset), width: w + '%' }}
                disabled={compare?.old}
                onClick={() => select(s.face)}
              >
                {w > 9 ? s.name : ''}
              </button>
            )
          })}
          {compare?.changes?.map((d) => (
            <span
              aria-hidden
              key={d.y[0]}
              className={d.new < d.old ? 'wc-cut' : 'wc-add'}
              style={{ left: pos(d.y[0]), width: ((d.y[1] - d.y[0]) * 100) / (length + 16) + '%' }}
            />
          ))}
          {study.rays.map((r, i) => (
            <i
              key={r.code}
              className={i === index ? 'selected' : ''}
              style={{ left: pos(r.origin[1]) }}
            />
          ))}
        </div>
        <div className="pr-row">
          <span>左端 Y {+(offset - length / 2).toFixed(5)}</span>
          {compare?.changes?.length ? (
            <span className="wc-scale">
              原位变化　<b>减径</b>　<b>增径</b>
            </span>
          ) : (
            <span>两线固定在 0、2</span>
          )}
          <span>右端 Y {+(offset + length / 2).toFixed(5)}</span>
        </div>
      </div>
    </section>
  )
}
