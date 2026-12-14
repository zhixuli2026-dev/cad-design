import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Tool, Compass } from './Viewport'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'
import type { MeshData } from './model'
import { fmt, interval, type Design, type Report } from './fenceStudy'

const views = ['定位区', '总装', '止挡单件']
export const objects = { fence: '止挡', shaft: '工件', seat: '支承座', base: '基座' }
export type ObjectId = keyof typeof objects

function reset(v: CADScene, mode: number, d: number) {
  v.aim('front')
  v.rotate(d * (mode === 1 ? -60 : mode === 2 ? 34 : -30), mode === 2 ? -19 : 26)
  v.zoom([1.52, 1.4, 1.18][mode])
}

function Ruler({ t }: { t: Report }) {
  const opt = t.options[t.selected]
  const range = opt.limits
  const pos = (n: number) => (100 * (n - 4)) / 16 + '%'
  return (
    <div className="pr-strip fe-ruler">
      <div className="pr-row">
        <b>外伸量 · 沿 {opt.sign === 1 ? '+' : '−'}Y</b>
        <span>{range ? '允许 ' + interval(range) + ' mm' : '无可用区间'}</span>
      </div>
      <div className="fe-axis">
        {range && <span style={{ left: pos(range[0]), right: pos(24 - range[1]) }} />}
        {t.reach !== null && <b style={{ left: pos(t.reach) }} />}
      </div>
      <div className="pr-row">
        <span>4 mm</span>
        <strong>{t.reach === null ? '待定' : '试值 ' + fmt(t.reach) + ' mm'}</strong>
        <span>20 mm</span>
      </div>
    </div>
  )
}

export default function FenceScene({
  data,
  result,
  design,
  index,
  picked,
  pick,
}: {
  data: Exercise
  result: Result
  design: Design
  index: number
  picked?: ObjectId
  pick: (id: ObjectId) => void
}) {
  const [mode, change] = useState(0)
  const [pose, update] = useState<Pose>()
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null),
    callback = useRef(pick)
  const t = design.report,
    o = t.options[t.selected],
    p = t.poses[index],
    shape = design.meshes[index]
  const d = o.sign
  const m = shape ? mode : 1
  const geo = useMemo(() => {
    const world = { ...data.meshes, ...data.shapes[t.request.trial.pitch], ...result.meshes }
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [], probe: [] }
    function add(mesh: MeshData, color: number, instance?: ObjectId) {
      layers.chunks.push({
        mesh,
        color: instance && instance === picked ? 0x609aec : color,
        instance,
        selectable: !!instance,
      })
    }
    if (m !== 2) {
      add(world.base, 0x96abc5, 'base')
      add(world.seat, 0x7897bc, 'seat')
      if (m === 1) {
        add(world.head, 0x338d84)
        add(world.carrier, 0x466cb3)
        add(world.neighbor, 0xb99b6d)
      }
      if (world.screen && t.request.trial.screen) add(world.screen, 0xc7752f)
      if (shape) {
        add(shape.shaft, 0xb5c8dc, 'shaft')
        layers.probe = p.rays.flatMap((r) => [r.origin, r.point ?? r.origin])
        layers.probe.push([0, p.clipY, p.z])
      }
    }
    if (shape) add(shape.clip, 0x198678, 'fence')
    const y = p?.clipY ?? 0
    const lo = Math.min(15, Math.abs(y)),
      hi = Math.abs(y) + 6
    const b =
      m === 2
        ? [-12, d < 0 ? -hi : lo, 11, 12, d < 0 ? -lo : hi, 62]
        : m === 1
          ? [-36, -53, 11, 46, 53, 94]
          : [-36, -51, 11, 37, 51, 77]
    return { layers, mesh: world.seat, bounds: b, blocked: false }
  }, [data, result, t, m, p, d, shape, picked])
  useLayoutEffect(() => {
    callback.current = pick
  }, [pick])
  useLayoutEffect(() => {
    const instance = new CADScene(
      host.current!,
      update,
      (hit) => {
        if (hit.instance && Object.hasOwn(objects, hit.instance))
          callback.current(hit.instance as ObjectId)
      },
      () => {}
    )
    view.current = instance
    return () => {
      instance.dispose()
      view.current = null
    }
  }, [])
  useLayoutEffect(() => {
    view.current!.loadSupport(geo.mesh, [0, 0, 0], [], 'installed', geo)
  }, [geo])
  useLayoutEffect(() => reset(view.current!, m, d), [m, d])
  return (
    <section className="pr-dock" aria-label="止挡设计视图">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          tabIndex={0}
          role="region"
          aria-label="选择止挡、工件、基座或支承，方向键旋转，0 复位"
          onKeyDown={(e) => {
            if (e.key === '0') reset(view.current!, m, d)
            const keys: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (keys[e.key]) {
              e.preventDefault()
              view.current?.rotate(...keys[e.key])
            }
          }}
        />
        {pose?.probe?.length === 5 && m !== 2 && p && (
          <svg className="pr-probe" aria-hidden>
            <g transform={'translate(' + pose.probe[4].join(' ') + ')'}>
              <path
                d={'M 0 0 l ' + d * 57 + ' -72'}
                fill="none"
                stroke="#35526e"
                strokeDasharray="4 3"
              />
              <circle r="4" stroke="white" fill="#076960" strokeWidth="1.5" />
              <rect
                x={d * 57 - 39}
                y="-98"
                width="78"
                height="26"
                rx="5"
                fill="white"
                stroke="#9cb2c7"
              />
              <text x={d * 57} y="-81" fontSize="12" fill="#17455e" textAnchor="middle">
                {o.end.name + ' · ' + (fmt(Math.abs(p.clipY - p.faceY)) > 0 ? '离挡' : '接触')}
              </text>
            </g>
            {p.rays.map((r, i) => {
              const [x, y] = pose.probe![i * 2],
                [a, b] = pose.probe![i * 2 + 1],
                ink = r.hit === 'target' ? '#2155ad' : '#ab390d'
              return (
                <g key={r.code}>
                  <line x1={x} y1={y} x2={a} y2={b} stroke="white" strokeWidth={5} />
                  <line x1={x} y1={y} x2={a} y2={b} stroke={ink} strokeWidth={2} />
                  {r.point && <circle cx={a} cy={b} r={4} fill={ink} stroke="white" strokeWidth={1.5} />}
                </g>
              )
            })}
          </svg>
        )}
        <div className="pr-tabs">
          {views.map((v, i) => (
            <button
              key={v}
              disabled={!shape && i !== 1}
              aria-pressed={m === i}
              onClick={() => {
                change(i)
                if (i === 2) pick('fence')
              }}
            >
              {v}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, m, d)}>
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
            {picked
              ? '已选' + objects[picked]
              : shape
                ? o.end.name + ' · 止挡面 Y ' + fmt(p.clipY)
                : '未布置止挡'}
          </b>
        </div>
      </div>
      <Ruler t={t} />
    </section>
  )
}
