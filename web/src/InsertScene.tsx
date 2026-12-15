import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Compass, Tool } from './Viewport'
import type { XYZ } from './model'
import { mm } from './batchStudy'
import type { Shape, Views } from './insertStudy'

const parts: Record<string, string> = {
  shaft: '工件',
  seat: '支承座',
  base: '基座',
  head: '测头',
  carrier: '安装架',
  jaw: '止挡',
  frame: '端架',
  bridge: '桥板',
  pad: '上压杆',
  end: '端杆',
  yoke: '压架',
  obstacle: '试验邻件',
}
const colors: Record<string, number> = {
  seat: 0x447dc0,
  shaft: 0xc3d1df,
  pad: 0xce8636,
  end: 0xce8636,
  obstacle: 0xd23b24,
  head: 0x248477,
  bridge: 0x496e99,
}
type Mode = 'assembly' | 'contact' | 'insert'
const modes = { assembly: '总装', contact: '落座', insert: '支承' }
export function InsertScene({ views, g, label }: { views: Views; g?: Shape; label: string }) {
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null)
  const [pose, project] = useState<Pose>(),
    [picked, pick] = useState('seat')
  const [mode, change] = useState<Mode>('assembly'),
    [at, slide] = useState(0)
  const steps = ['工作位', '解除保持', '退出起点', '首次接触', '中途', '退出终点']
  const { geometry, offset } = useMemo(() => {
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [] }
    const opened = g && at > 0
    const moveY = opened && at > 1 ? g.side * g.trail.draw : 0
    const up =
      g && at >= 2
        ? at === 2
          ? g.trail.raise
          : at === 5
            ? g.trail.out
            : (g.obstacle?.first ?? g.trail.out / 2) + Number(at === 4)
        : 0
    const offset: XYZ = [0, moveY, up]
    if (g?.obstacle && mode !== 'insert') {
      const box = g.obstacle.box
      layers.probe = [[(box[0] + box[3]) / 2, (box[1] + box[4]) / 2, box[2]]]
    }
    for (const [key, mesh] of Object.entries(views)) {
      if (
        mode === 'contact' &&
        !['seat', 'pad', 'shaft', 'obstacle', 'jaw', 'base', 'end'].includes(key)
      )
        continue
      if (mode === 'insert' && key !== 'seat') continue
      if (opened && ['cap0', 'cap1', 'bridge', 'pad'].includes(key)) continue
      const shift: XYZ =
        key === 'shaft' ? offset : opened && key === 'end' ? [0, g.side * g.trail.release, 0] : [0, 0, 0]
      layers.chunks.push({
        mesh,
        instance: key,
        selectable: !!parts[key],
        shift,
        color:
          key === 'obstacle'
            ? colors.obstacle
            : key === 'shaft' && at === 4 && g?.obstacle
              ? 0xc85823
              : key === picked
                ? 0x3073d3
                : (colors[key] ?? 0x91a7b8),
      })
    }
    const bounds =
      mode === 'insert'
        ? [-33, -17, 25, 33, 17, 60]
        : mode === 'contact' && at === 0
          ? [-36, -44, 22, 36, 44, 85]
          : [-44, -69, 8, 48, 69, 128]
    return { geometry: { mesh: views.seat, layers, bounds, blocked: false }, offset }
  }, [views, g, mode, picked, at])
  function reset(v: CADScene, kind: Mode) {
    v.aim('front')
    v.rotate(kind === 'contact' ? -8 : -39, kind === 'contact' ? 6 : 23)
    v.zoom(kind === 'assembly' ? 1.32 : kind === 'insert' ? 1.14 : 1.27)
  }
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      project,
      (h) => {
        if (h.instance && Object.hasOwn(parts, h.instance)) pick(h.instance)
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
    view.current?.loadSupport(geometry.mesh, [0, 0, 0], [], 'installed', geometry)
  }, [geometry])
  useLayoutEffect(() => {
    if (view.current) reset(view.current, mode)
  }, [mode])
  return (
    <section className="pr-dock ri-dock" aria-label="支承与工作位">
      <div className="workspace">
        <div
          className="model-view"
          ref={host}
          tabIndex={0}
          role="region"
          aria-label="支承三维装配，方向键旋转，按 0 复位"
          onKeyDown={(e) => {
            const deltas: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (deltas[e.key]) {
              e.preventDefault()
              view.current?.rotate(...deltas[e.key])
            }
            if (e.key === '0' && view.current) reset(view.current, mode)
          }}
        />
        {g?.obstacle && pose?.probe?.length === 1 && mode !== 'insert' && (
          <svg className="pr-probe" aria-label="邻件位置">
            <g transform={'translate(' + pose.probe[0].join(',') + ')'}>
              <circle r="10" fill="none" stroke="#ffffff" strokeWidth="4" />
              <circle r="10" fill="none" stroke="#ba3c12" strokeWidth="2" />
              <path d="M7 -7L37 -37H78" fill="none" stroke="#b03b15" strokeWidth="2" />
              <rect x="34" y="-53" width="68" height="24" rx="4" fill="#a03611" />
              <text x="68" y="-37" fontSize="12" fontWeight="600" fill="white" textAnchor="middle">
                {at === 4 ? '中途干涉' : at === 3 ? '首次接触' : '试验邻件'}
              </text>
            </g>
          </svg>
        )}
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, mode)}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => view.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => view.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(k) => view.current?.aim(k)} />}
        <div className="pr-tabs">
          {(Object.keys(modes) as Mode[]).map((m) => (
            <button
              key={m}
              aria-pressed={mode === m}
              onClick={() => {
                change(m)
                slide(0)
                pick('seat')
              }}
            >
              {modes[m]}
            </button>
          ))}
        </div>
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
      </div>
      <div className="ri-caption">
        <div className="ri-row">
          <b>{label}</b>
          <span>
            {parts[picked]}
            {g && !g.changed.includes(picked) && picked !== 'obstacle'
              ? ' · 保留'
              : g && picked === 'seat'
                ? ' · 已重建'
                : ''}
          </span>
        </div>
        {g && mode !== 'insert' ? (
          <>
            <div className="ri-steps" aria-label="退出路径">
              {steps.map((name, k) =>
                k === 3 && !g.obstacle ? null : (
                  <button
                    key={k}
                    aria-pressed={at === k}
                    onClick={() => {
                      slide(k)
                      pick(k === 0 ? 'seat' : 'shaft')
                    }}
                  >
                    {name}
                  </button>
                )
              )}
            </div>
            <p className={g.obstacle && (at === 3 || at === 4) ? 'ri-red' : ''} aria-live="polite">
              {at === 0
                ? '工作位 · 点实体核对所属零件'
                : at === 1
                  ? '桥板移走 · 端杆后退 ' + g.trail.release + ' mm'
                  : '工件 ΔY ' + mm(offset[1], 3) + ' · ΔZ ' + mm(offset[2], 6) + ' mm'}
              {at === 3 && ' · 接触试验邻件'}
              {g.obstacle && at === 4 && ' · 干涉 ' + mm(g.obstacle.mid.volume, 5) + ' mm³'}
            </p>
          </>
        ) : (
          <p>
            {mode === 'insert'
              ? '单独显示定位座。安装面 Z 30 mm，两孔中心距 46 mm。'
              : '原工作位保留。可选择支承、工件或上压杆核对。'}
          </p>
        )}
      </div>
    </section>
  )
}
