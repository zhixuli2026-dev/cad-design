import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Tool, Compass } from './Viewport'
import type { Exercise } from './practiceData'
import type { Result } from './windowStudy'
import type { MeshData } from './model'
import { fmt, type Design as Parent } from './fenceStudy'
import { label, type Design } from './retainerStudy'

export const objects = {
  A: '螺钉 A',
  B: '螺钉 B',
  toolA: '套筒 A',
  toolB: '套筒 B',
  table: '工作台',
  floor: '下方边界',
  base: '基座',
  jaw: '止挡副本',
  shaft: '被测轴',
}
export type Part = keyof typeof objects
function reset(v: CADScene, d: number, m: number) {
  v.aim('front')
  v.rotate(-d * [69, 55, 87][m], [-22, 17, -63][m])
  v.zoom([1.45, 1.44, 1.45][m])
}
export default function RetainerScene({
  data,
  result,
  parent,
  design,
  mode,
  change,
  index,
  reverse,
  jump,
  picked,
  pick,
  identity,
}: {
  identity?: string
  data: Exercise
  result: Result
  parent: { report: Parent['report']; meshes: { shaft: MeshData }[] }
  design: Pick<Design, 'report' | 'meshes'>
  mode: number
  change: (mode: number) => void
  index: number
  reverse: boolean
  jump: (i: number) => void
  picked?: Part
  pick: (p: Part) => void
}) {
  const [pose, setPose] = useState<Pose>()
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null),
    onPick = useRef(pick)
  const { report: t, meshes: m } = design,
    p = t.path[index],
    s = t.request.setup,
    d = t.sign,
    last = t.path.length - 1
  const blocked = !!t.issues.length
  const geo = useMemo(() => {
    const world = { ...data.meshes, ...data.shapes[parent.report.request.trial.pitch], ...result.meshes }
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [], probe: [] }
    function add(mesh: MeshData, color: number, instance?: Part, shift?: [number, number, number]) {
      layers.chunks.push({
        mesh,
        color: instance && instance === picked ? 0x548fea : color,
        selectable: !!instance,
        instance,
        shift,
      })
    }
    add(world.base, 0x9cb1cc, 'base')
    add(m.table, 0x768ba9, 'table')
    if (mode === 1 || ((t.issues.includes('floor') || t.issues.includes('bodyFloor')) && mode === 0))
      add(m.floor, 0xb7c8d9, 'floor')
    if (mode === 1) {
      add(world.head, 0x338d84)
      add(world.carrier, 0x466cb3)
      add(world.neighbor, 0xb99b6d)
      add(world.seat, 0x7897bc)
      if (p.stage === 'work') add(parent.meshes[0].shaft, 0xb5c8dc, 'shaft')
    }
    add(m.jaw, identity ? 0xbf7129 : 0x198678, 'jaw', [0, p.slide, 0])
    for (let i = 0; i < 2; i++) {
      const [x, y] = t.axes[i],
        z = 17 + t.park + p.advance[i] - s.length
      const turn = p.advance[i] === 1.25
      const active = p.drivers.includes(i)
      const warn = t.issues.some((q) => ['adjacent', 'wall', 'floor'].includes(q))
      add(turn ? m.screwTurn : m.screw, active ? 0xdb8b29 : 0x485f83, i ? 'B' : 'A', [x, y + p.slide, z])
      if (active)
        add(turn ? m.toolTurn : m.tool, warn ? 0xc34d34 : 0xd39b49, i ? 'toolB' : 'toolA', [
          x,
          y + p.toolSlide,
          z - p.withdraw,
        ])
      layers.probe?.push([x, y + p.slide, z - 2])
    }
    if (identity && mode === 1 && p.stage === 'work' && picked === 'shaft') {
      layers.probe = parent.report.poses[0].rays.flatMap((b) => [b.origin, b.point ?? b.origin])
    }
    const center = d * (19.5 + Math.abs(p.slide))
    const b =
      mode === 1
        ? [-38, -52, -32, 46, 52, 94]
        : mode === 2
          ? [-20, center - 17, -12, 20, center + 17, 24]
          : [-23, center - 16, -15, 23, center + 16, 28]
    return { layers, mesh: world.base, blocked: false, bounds: b }
  }, [data, result, parent, m, t, p, picked, d, mode, s, identity])
  useLayoutEffect(() => {
    onPick.current = pick
  }, [pick])
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      setPose,
      (hit) => {
        if (hit.instance && Object.hasOwn(objects, hit.instance)) onPick.current(hit.instance as Part)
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
    view.current!.loadSupport(geo.mesh, [0, 0, 0], [], 'installed', geo)
  }, [geo])
  useLayoutEffect(() => reset(view.current!, d, mode), [d, mode])
  const cursor = reverse ? last - index : index
  function go(i: number) {
    jump(reverse ? last - i : i)
  }
  return (
    <section className="pr-dock" aria-label="止挡装卸研究">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          tabIndex={0}
          role="region"
          aria-label="选择螺钉、止挡、工具或工作台，方向键旋转，0 复位"
          onKeyDown={(e) => {
            const keys: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (e.key === '0' && view.current) reset(view.current, d, mode)
            if (keys[e.key]) {
              e.preventDefault()
              view.current?.rotate(...keys[e.key])
            }
          }}
        />
        {mode !== 1 && pose?.probe?.length === 2 && (
          <svg aria-hidden className="pr-probe">
            {pose.probe.map(([x, y], i) => (
              <g key={i} transform={'translate(' + x + ' ' + y + ')'}>
                <path
                  d={'M0 0l' + (i ? 1 : -1) * -d * 46 + ' -41'}
                  stroke="#375574"
                  strokeDasharray="4 3"
                />
                <circle r="3" fill="#153f73" stroke="white" />
                <circle cx={(i ? 1 : -1) * -d * 46} cy={-41} r="12" fill="white" stroke="#99afca" />
                <text
                  x={(i ? 1 : -1) * -d * 46}
                  y={-37}
                  textAnchor="middle"
                  fontSize="12"
                  fill="#1d456e"
                >
                  {'AB'[i]}
                </text>
              </g>
            ))}
          </svg>
        )}
        {mode === 1 &&
          identity &&
          p.stage === 'work' &&
          picked === 'shaft' &&
          pose?.probe?.length === 4 && (
            <svg className="pr-probe" role="img" aria-label="名义测线与两处首点">
              {[0, 1].map((k) => {
                const [x, y] = pose.probe![2 * k],
                  [u, w] = pose.probe![2 * k + 1]
                const left = u + (k ? 1 : -1) * 47,
                  top = w - 42
                return (
                  <g key={k}>
                    <path d={'M' + x + ' ' + y + ' L' + u + ' ' + w} stroke="white" strokeWidth={5} />
                    <path
                      d={'M' + x + ' ' + y + ' L' + u + ' ' + w + ' L' + left + ' ' + top}
                      stroke="#104a9a"
                      strokeWidth={1.6}
                    />
                    <circle cx={u} cy={w} r={4} fill="#104a9a" stroke="white" strokeWidth={1.5} />
                    <rect x={left - 21} y={top - 12} width={42} height={24} rx={5} fill="#104a9a" />
                    <text x={left} y={top + 4} fontSize={12} textAnchor="middle" fill="white">
                      P0{k + 1}
                    </text>
                  </g>
                )
              })}
            </svg>
          )}
        <div className="pr-tabs">
          {['下方接口', '总装', '仰视'].map((name, i) => (
            <button key={name} aria-pressed={mode === i} onClick={() => change(i)}>
              {name}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, d, mode)}>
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
              : mode === 1
                ? (identity ?? '合成工位 · 含边界')
                : mode === 2
                  ? '仰视 · 隐藏下界'
                  : '固定接口 · 局部'}
          </b>
        </div>
      </div>
      <div className="pr-strip rt-path">
        <div className="pr-row">
          <b>{label(p, reverse)}</b>
          <span>
            {blocked ? '假设动作 · 受阻' : reverse ? '拆卸' : '装入'} · {cursor + 1} / {last + 1}
          </span>
        </div>
        <div className="rt-slider">
          <button aria-label="上一步" disabled={!cursor} onClick={() => go(cursor - 1)}>
            <ChevronLeft size={18} />
          </button>
          <input
            type="range"
            step={1}
            min={0}
            max={last}
            value={cursor}
            aria-label="装卸步骤"
            aria-valuetext={label(p, reverse)}
            onChange={(e) => go(+e.target.value)}
          />
          <button aria-label="下一步" disabled={cursor === last} onClick={() => go(cursor + 1)}>
            <ChevronRight size={18} />
          </button>
        </div>
        <div className="pr-row">
          <span>A 旋进 {fmt(p.advance[0])} mm</span>
          <span>B 旋进 {fmt(p.advance[1])} mm</span>
          <span>外移 {Math.abs(p.slide)} mm</span>
        </div>
      </div>
    </section>
  )
}
