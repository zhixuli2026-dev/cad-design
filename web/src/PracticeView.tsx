import { useLayoutEffect, useRef, useState, useMemo } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene } from './scene'
import { components, identify } from './stationReview'
import type { Component, Pitch } from './stationReview'
import type { ComparisonLayers, Pose } from './scene'
import { Compass, Tool } from './Viewport'
import { angularBound, marginBound } from './practiceData'
import { insertion, summarize } from './jointView'
import type { Choice, Exercise, Report } from './practiceData'

const views = ['总装', '装入过程', '孔组', 'P01', 'P02'] as const
export type Focus = (typeof views)[number]

function compose(
  data: Exercise,
  option: Choice | undefined,
  result: Report | undefined,
  focus: Focus,
  feed: number,
  picking: boolean,
  selected?: Component
) {
  const { meshes: station } = data
  const source = option ?? { ...data.original.layout, driver: 16 }
  const m = result?.meshes ?? {
    ...station,
    ...data.shapes[source.pitch],
    driver: source.driver === 13 ? data.short : station.driver,
  }
  const layers: ComparisonLayers = { local: true, chunks: [], outlines: [] }
  const pieces = layers.chunks
  const half = source.pitch / 2
  const gap = source.room + feed
  let bounds = [-36, -40, -11, 51, 40, 101]
  const base = { mesh: m.base, color: 0x92a8bf }
  const plate = { mesh: m.carrier, color: 0x356cca }
  const floor = { mesh: m.floor, color: gap < 0 ? 0xdf7952 : 0x8296af }
  const ray = data.rays.find((t) => t.code === focus)
  if (focus === '孔组') {
    pieces.push(base)
    layers.probe = [
      [34, -half, 30],
      [34, half, 30],
    ]
    bounds = [21, -21, 19, 39, 21, 31]
  } else if (ray) {
    pieces.push({ mesh: station.shaft, color: 0xafbed0 }, { mesh: station.head, color: 0x26968d }, plate)
    const [x, y, z] = ray.origin
    layers.probe = [ray.origin, [x - ray.distance, y, z]]
    bounds = [10, -12, 52, 35, 12, 74]
  } else {
    pieces.push(floor)
    if (focus === '装入过程') {
      layers.outlines = [m.base]
      bounds = [23, -18, -15, 43, 18, 34]
      layers.probe = [
        [34, -half, -10],
        [34, -half, -10 + gap],
      ]
    } else {
      pieces.push(
        base,
        plate,
        { mesh: station.seat, color: 0x7492bc },
        { mesh: station.shaft, color: 0xb2bfcc },
        { mesh: station.head, color: 0x21978c },
        { mesh: station.neighbor, color: 0xbc9663 }
      )
    }
    for (const y of [-half, half]) {
      const shift = insertion([34, y, 20], feed)
      pieces.push(
        { mesh: m.fastener, shift, color: 0xba842a },
        { mesh: m.driver, shift, color: gap < 0 ? 0xd54323 : 0x00817b }
      )
    }
  }
  if (picking) {
    const byMesh = new Map([
      [m.base, 'base'],
      [m.carrier, 'carrier'],
      [m.floor, 'floor'],
      [station.shaft, 'shaft'],
      [station.seat, 'seat'],
      [station.head, 'head'],
      [station.neighbor, 'neighbor'],
    ])
    for (const part of pieces) {
      const side = part.shift && part.shift[1] > 0 ? '1' : '0'
      const id = identify(
        part.mesh === m.driver
          ? 'driver' + side
          : part.mesh === m.fastener
            ? 'fastener' + side
            : byMesh.get(part.mesh)
      )
      if (!id) continue
      part.instance = id
      part.selectable = true
      if (selected === id) part.color = 0xec782a
    }
  }
  return { layers, bounds, ray, gap, source }
}

function reset(scene: CADScene, focus: Focus) {
  scene.aim('front')
  if (focus === '总装') {
    scene.rotate(65, 24)
    scene.zoom(1.42)
  } else if (focus === '装入过程') {
    scene.rotate(22, 10)
    scene.zoom(1.28)
  } else if (focus === '孔组') {
    scene.aim('top')
    scene.zoom(1.22)
  } else {
    scene.rotate(83, 34)
    scene.zoom(1.12)
  }
}

export default function PracticeView({
  data,
  choice,
  report,
  focus,
  showOld,
  setOld,
  look,
  review,
}: {
  data: Exercise
  choice?: Choice
  report?: Report
  focus: Focus
  showOld: boolean
  setOld: (old: boolean) => void
  look: (v: Focus) => void
  review?: {
    selected?: Component
    pick: (id: Component) => void
    pitch: Pitch
    change: (pitch: Pitch) => void
  }
}) {
  const host = useRef<HTMLDivElement>(null)
  const scene = useRef<CADScene | null>(null)
  const [pose, setPose] = useState<Pose>()
  const [feed, setFeed] = useState(0)
  const picking = !!review
  const selected = review?.selected
  const onPick = useRef(review?.pick)
  useLayoutEffect(() => {
    onPick.current = review?.pick
  }, [review])
  const option = showOld ? undefined : choice
  const result = showOld ? undefined : report
  const { source, ray, gap, layers, bounds } = useMemo(
    () => compose(data, option, result, focus, feed, picking, selected),
    [data, option, result, focus, feed, picking, selected]
  )
  useLayoutEffect(() => {
    const view = new CADScene(
      host.current!,
      setPose,
      (s) => {
        const id = identify(s.instance)
        if (id) onPick.current?.(id)
      },
      () => {}
    )
    scene.current = view
    return () => {
      view.dispose()
      scene.current = null
    }
  }, [])
  useLayoutEffect(() => {
    const mesh = data.meshes.seat
    scene.current?.loadSupport(mesh, [0, 0, 0], [], 'installed', {
      mesh,
      bounds,
      layers,
      blocked: false,
    })
  }, [data, layers, bounds])
  useLayoutEffect(() => {
    reset(scene.current!, focus)
    setFeed(0)
  }, [focus])
  const probe = pose?.probe
  const leftRoom = probe && probe[0][0] > 181
  const dx = ray ? 20 : leftRoom ? -108 : 88
  const dy = ray || !leftRoom ? -58 : -16
  const measured = result?.chain.cases.flatMap((c) => c.rays).filter((r) => r.code === focus)
  const tint = ray || focus === '孔组' ? '#1654b3' : gap < 0 ? '#ad3915' : '#026d59'
  const label = ray
    ? focus + ' · ' + ray.distance.toFixed(3) + ' mm'
    : focus === '孔组'
      ? '孔距 ' + source.pitch + ' mm'
      : summarize(gap)
  return (
    <section className="pr-dock" aria-label="工位视图">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          aria-label="三维工位，拖动旋转，滚轮缩放，方向键调整视角"
          tabIndex={0}
          role="region"
          onKeyDown={(e) => {
            if (e.key === '0') reset(scene.current!, focus)
            const delta: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (delta[e.key]) {
              e.preventDefault()
              scene.current?.rotate(...delta[e.key])
            }
          }}
        />
        {focus === '装入过程' && pose?.reveal && (
          <svg className="pr-probe" aria-label="基座透视轮廓" fill="none" strokeLinejoin="round">
            <path d={pose.reveal} stroke="white" strokeWidth={3} />
            <path d={pose.reveal} stroke="#526987" strokeWidth={1.3} strokeDasharray="5 3" />
          </svg>
        )}
        {probe?.length === 2 && (
          <svg className="pr-probe" aria-label={label}>
            <line
              x1={probe[0][0]}
              x2={probe[1][0]}
              y1={probe[0][1]}
              y2={probe[1][1]}
              stroke="white"
              strokeWidth="5"
            />
            <line
              x1={probe[0][0]}
              x2={probe[1][0]}
              y1={probe[0][1]}
              y2={probe[1][1]}
              stroke={tint}
              strokeWidth="2"
            />
            {probe.map(([x, y], i) => (
              <circle key={i} cx={x} cy={y} r="4" stroke={tint} strokeWidth="2" fill="white" />
            ))}
            <g transform={'translate(' + probe[0][0] + ',' + probe[0][1] + ')'}>
              <path
                d={'M0,0 L' + dx / 3 + ',' + dy + ' H' + dx}
                stroke={tint}
                strokeWidth="1.5"
                fill="none"
              />
              <rect x={dx - 64} y={dy - 15} width="128" height="30" rx="6" fill="white" stroke={tint} />
              <text x={dx} y={dy + 4} textAnchor="middle" fill={tint} fontSize="12" fontWeight="600">
                {label}
              </text>
            </g>
          </svg>
        )}
        <div className="pr-tabs">
          {views.map((v) => (
            <button key={v} aria-pressed={focus === v} onClick={() => look(v)}>
              {v}
            </button>
          ))}
        </div>
        <div className="pr-tools">
          <Tool title="复位视图" onClick={() => reset(scene.current!, focus)}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => scene.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => scene.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(v) => scene.current?.aim(v)} />}
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          {review ? (
            <b>{selected ? '已选 · ' + components[selected] : '点选零件查看设计依据'}</b>
          ) : focus === '总装' ? (
            <>
              <span>安装件</span>
              <span>检测头</span>
              <span>邻件 H</span>
            </>
          ) : focus === '装入过程' ? (
            '虚线为基座轮廓 · 工具沿 +Z 装入'
          ) : ray ? (
            '公称视线 · 总装 −X'
          ) : (
            '基座上表面 · X 34'
          )}
        </div>
      </div>
      <div className="pr-strip">
        <div className="pr-row">
          {review ? (
            <div className="pr-options" aria-label="对照孔距">
              {([22, 21] as const).map((p) => (
                <button key={p} aria-pressed={review.pitch === p} onClick={() => review.change(p)}>
                  孔距 {p}
                </button>
              ))}
            </div>
          ) : choice ? (
            <div className="pr-options">
              <button aria-pressed={showOld} onClick={() => setOld(true)}>
                原案
              </button>
              <button aria-pressed={!showOld} onClick={() => setOld(false)}>
                {report ? '实算模型' : '改型预览'}
              </button>
            </div>
          ) : (
            <strong>原案 · 历史模型</strong>
          )}
          <span>
            {review
              ? 'Ø32 · ' + (result ? '本次重建' : '几何预览')
              : (!option ? '历史' : result ? '本次重建' : '预估') + ' · 孔距 ' + source.pitch}{' '}
            · 工具 {source.driver} mm
          </span>
        </div>
        {ray ? (
          <div className="pr-detail">
            <b>{ray.source.source}</b> 量程 {ray.source.near}–{ray.source.far} mm，Y 带 {ray.source.yLow}{' '}
            至 {ray.source.yHigh}。
            {measured
              ? '四个工况的量程余量 ≥ ' + marginBound(measured) + ' mm。'
              : '图示公称距离，需核查极限工况。'}
          </div>
        ) : focus === '孔组' ? (
          <div className="pr-detail">
            两孔关于 Y 0 对称，Y ±{source.pitch / 2}。板宽 {source.span}，转角上界{' '}
            {angularBound(source.play)}°，单边余隙 {source.fit} mm。
          </div>
        ) : (
          <>
            <div className="pr-row pr-feed">
              <button onClick={() => setFeed(0)}>起点</button>
              <input
                aria-label="沿 Z 装入量"
                type="range"
                min="0"
                max="14"
                step="0.5"
                value={feed}
                onChange={(e) => setFeed(+e.target.value)}
              />
              <button onClick={() => setFeed(14)}>到位</button>
              <strong style={{ color: tint }}>{label}</strong>
            </div>
            <div className="pr-row pr-limit">
              <span>装入 {feed} / 14 mm</span>
              <span>
                {source.room < 0
                  ? '起点侵入 ' + -source.room + ' mm，到位仍不能放行'
                  : '全程最小净距 ' + source.room + ' mm，要求 ≥ 0.5 mm'}
              </span>
            </div>
          </>
        )}
      </div>
    </section>
  )
}
