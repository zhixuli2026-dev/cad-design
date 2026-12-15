import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw, ChevronLeft, ChevronRight } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Compass, Tool } from './Viewport'
import { type Mode, type Position, type Result, stationNames } from './mountingStudy'
import { mm } from './batchStudy'
import type { MeshData } from './model'

const labels: Record<string, string> = {
  base: '基座',
  yoke: '压架',
  seat: '支承座',
  shaft: '工件',
  jaw: '止挡',
  A: '止挡螺钉 A',
  B: '止挡螺钉 B',
  head: '检测头',
  carrier: '安装架',
  table: '台体',
  neighbor: '相邻件',
}
for (let i = 0; i < 4; i++) {
  for (const [prefix, name] of Object.entries({ bolt: '紧固螺钉', shoe: '下爪', driver: '工具' }))
    labels[prefix + i] = name + ' ' + (i + 1)
}
const tabs = { work: '工作位', datum: '定位面', path: '送入', tools: '工具' }
function reset(view: CADScene, m: Mode, side: number) {
  view.aim('front')
  const [x, y, z] = {
    work: [38, 25, 1.25],
    datum: [-22, -60, 1.29],
    path: [-side * 69, 13, 1.19],
    tools: [28, 23, 1.18],
  }[m]
  view.rotate(x, y)
  view.zoom(z)
}
export default function MountingScene({
  p,
  state,
  mode,
  travel,
  change,
  step,
  picked,
  pick,
}: {
  p: Result
  state: Position
  mode: Mode
  travel: number
  change: (mode: Mode) => void
  step: (x: number) => void
  picked: string
  pick: (x: string) => void
}) {
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null),
    [pose, setPose] = useState<Pose>()
  const report = p.report,
    t = state.path,
    side = t.sign,
    alt = t.first,
    selected = t.checks.find((c) => c.part === alt)
  const advancing = mode === 'path',
    underside = mode === 'datum',
    tool = mode === 'tools'
  const risk = !!selected && advancing && travel >= selected.span[0] && travel <= selected.span[1]
  const geometry = useMemo(() => {
    const v = p.views[String(state.diameter)],
      m = p.items
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [], probe: [] }
    const add = (
      key: string,
      mesh: MeshData,
      color: number,
      warn = false,
      shift?: [number, number, number]
    ) => {
      layers.chunks.push({
        mesh,
        color: warn ? 0xc5432a : picked === key ? 0x3274e2 : color,
        shift,
        selectable: true,
        instance: key,
      })
    }
    if (!underside) {
      for (const [key, color] of Object.entries({
        table: 0x8fa1b6,
        base: 0xb1c3d7,
        seat: 0x6b88b0,
        carrier: 0x57769d,
        head: 0x29837e,
        neighbor: 0xaa9387,
        jaw: 0x7285a0,
        A: 0x455d78,
        B: 0x455d78,
      })) {
        add(key, v[key], color, risk && key === alt)
      }
      if (mode === 'work')
        add(
          'shaft',
          v.shaft,
          0xb0c2d5,
          state.work.issues.some((row) => row[1] === 'shaft')
        )
    }
    add(
      'yoke',
      m[state.yoke],
      0xc47b31,
      risk || (mode === 'work' && !!state.work.issues.length),
      advancing ? [0, side * (74 - travel), t.lift] : undefined
    )
    if (underside) {
      layers.probe = [
        [-23, 0, 32],
        [23, 0, 32],
        [-36, side * 20, 26],
        [-23, side * 24, 26],
        [23, side * 24, 26],
      ]
    } else if (!advancing) {
      for (let i = 0; i < 4; i++) {
        add('shoe' + i, m['shoe' + i], 0x926341)
        add('bolt' + i, m['bolt' + i], 0x354e6b)
        const k = side === 1 ? 0 : 2
        if (tool && (i === k || (report.drivers.active && i === k + 1)))
          add('driver' + i, m['driver' + i], 0x239c92, report.drivers.blocked)
      }
    }
    if (risk && selected && travel === selected.witness.travel) {
      const zone = selected.witness.zone
      if (zone)
        layers.probe = [
          [
            alt === 'seat' ? -23 : (zone[0] + zone[3]) / 2,
            (zone[1] + zone[4]) / 2,
            (zone[2] + zone[5]) / 2,
          ],
        ]
    }
    const center = advancing ? side * (74 - travel) * 0.5 : 0
    const bounds = underside
      ? [-41, -38, 22, 32, 38, 45]
      : tool
        ? [-52, -54, 10, 52, 54, 115]
        : advancing
          ? [-41, center - 61, 16, 41, center + 61, 85]
          : [-40, -46, 6, 46, 46, 93]
    return { layers, bounds, blocked: false, mesh: v.base }
  }, [p, state, report, advancing, tool, travel, mode, side, picked, risk, selected, alt, underside, t])
  useLayoutEffect(() => {
    const v = new CADScene(
      host.current!,
      setPose,
      (hit) => {
        if (hit.instance && Object.hasOwn(labels, hit.instance)) pick(hit.instance)
      },
      () => {}
    )
    view.current = v
    return () => {
      v.dispose()
      view.current = null
    }
  }, [pick])
  useLayoutEffect(() => {
    view.current!.loadSupport(geometry.mesh, [0, 0, 0], [], 'installed', geometry)
  }, [geometry])
  useLayoutEffect(() => reset(view.current!, mode, side), [mode, side])
  const pins = [
    '圆销',
    report.spec.locators === 'single' ? '缺定向' : report.spec.locators === 'rounds' ? '圆销' : '削边销',
    'X',
    'Y₁',
    'Y₂',
  ]
  const viewLabel = advancing
    ? '仅送入段 · 未装工件'
    : underside
      ? '仰视压架 · 隐去其他件'
      : tool
        ? '上方操作 · 未装工件'
        : 'Ø' + state.diameter + ' · ' + state.land + ' · ' + state.datum
  return (
    <section className="pr-dock" aria-label="支承安装研究">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          role="region"
          tabIndex={0}
          aria-label="支承装配，拖动旋转，滚轮缩放，按 0 复位"
          onKeyDown={(e) => {
            const delta: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (delta[e.key]) {
              e.preventDefault()
              view.current?.rotate(...delta[e.key])
            }
            if (e.key === '0' && view.current) reset(view.current, mode, side)
          }}
        />
        {(underside || risk) && pose?.probe?.length === (underside ? 5 : 1) && (
          <svg className="pr-probe" aria-hidden>
            {pose.probe.map(([x, y], i) => {
              const code = underside ? pins[i] : '检查区'
              const dx = underside ? [0, 0, -17, 5, 12][i] : 0,
                dy = underside ? (i < 2 ? side * 38 : -side * 32) : -43
              return (
                <g key={i} transform={'translate(' + x + ' ' + y + ')'}>
                  <path d={'M0 0 L' + dx + ' ' + dy} fill="none" stroke="white" strokeWidth={3} />
                  <path d={'M0 0 L' + dx + ' ' + dy} stroke="#294d79" />
                  <circle r={3} fill="#194d8b" stroke="white" />
                  <rect
                    x={dx - 25}
                    y={dy - 12}
                    width="50"
                    height="24"
                    rx="5"
                    fill="white"
                    stroke="#9ab2cd"
                  />
                  <text x={dx} y={dy + 4} fontSize={12} textAnchor="middle" fill="#153864">
                    {code}
                  </text>
                </g>
              )
            })}
          </svg>
        )}
        <div className="pr-tabs">
          {(Object.keys(tabs) as Mode[]).map((k) => (
            <button key={k} aria-pressed={mode === k} onClick={() => change(k)}>
              {tabs[k]}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(view.current!, mode, side)}>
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
          <b>{picked ? '已选' + labels[picked] : viewLabel}</b>
        </div>
      </div>
      <div className="pr-strip rt-path mt-strip">
        {advancing ? (
          <>
            <div className="pr-row">
              <b>
                {travel === t.contact
                  ? '首次接触'
                  : risk && alt
                    ? '检查' + stationNames[alt]
                    : travel === 74
                      ? '水平到位，尚未下落'
                      : '压架水平送入'}
              </b>
              <span>{travel} / 74 mm</span>
            </div>
            <div className="rt-slider">
              <button aria-label="后退 1 mm" disabled={!travel} onClick={() => step(travel - 1)}>
                <ChevronLeft size={18} />
              </button>
              <input
                aria-label="压架水平行程"
                type="range"
                min={0}
                max={74}
                step={1}
                value={travel}
                onChange={(e) => step(+e.target.value)}
              />
              <button aria-label="前进 1 mm" disabled={travel === 74} onClick={() => step(travel + 1)}>
                <ChevronRight size={18} />
              </button>
            </div>
            <div className="pr-row">
              <button className="ba-link" onClick={() => step(0)}>
                起点
              </button>
              <span>
                抬高 {t.lift} · Y 偏移 {side * (74 - travel)}
              </span>
              <button className="ba-link" onClick={() => step(74)}>
                水平终点
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="pr-row">
              <b>
                {underside
                  ? '一处靠 X，两处靠 Y'
                  : tool
                    ? report.drivers.active
                      ? '同侧双工具'
                      : '同侧逐枚操作'
                    : '工作位置 · 名义装配'}
              </b>
              <button className="ba-link" onClick={() => change('path')}>
                检查送入路径
              </button>
            </div>
            <div className="mt-caption">
              {underside
                ? '左销定平面位置，右销负责定向。底面支承与防离挡另查。'
                : tool
                  ? '手柄外径 ' +
                    report.spec.handle +
                    ' mm，双工具净距 ' +
                    mm(report.drivers.gap) +
                    ' mm。'
                  : '压架与工件间隙 ' +
                    mm(state.work.gaps.shaft, 4) +
                    ' mm，距止挡 ' +
                    mm(state.work.gaps.jaw, 4) +
                    ' mm。'}
            </div>
            <div className="pr-row mt-pick">
              {(underside ? ['yoke'] : ['seat', 'yoke', 'shoe0', 'bolt0']).map((k) => (
                <button key={k} onClick={() => pick(picked === k ? '' : k)} aria-pressed={picked === k}>
                  {labels[k]}
                </button>
              ))}
            </div>
          </>
        )}
      </div>
    </section>
  )
}
