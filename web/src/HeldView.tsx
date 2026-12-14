import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Plus, Minus, RotateCcw } from 'lucide-react'
import { flushSync } from 'react-dom'
import { CADScene, type Pose, type ComparisonLayers } from './scene'
import { Compass, Tool } from './Viewport'

import { moveMesh, down, signed, name, type Study, type Estimate, type Shapes } from './attitudeData'
const colors: Record<string, number> = {
  head: 0x21978c,
  carrier: 0x356cca,
  base: 0x92a8bf,
  shaft: 0xb2bfcc,
  seat: 0x7492bc,
  neighbor: 0xbc9663,
  guide: 0x859ab4,
  pin: 0xcb984e,
}

export default function Sight({
  whole,
  show,
  initial,
  result,
  index,
  step,
  frame,
  point,
}: {
  whole: boolean
  show: (v: boolean) => void
  initial: Shapes
  result?: Study | Estimate
  index: number
  step: number
  frame: (n: number) => void
  point: (n: number) => void
}) {
  const host = useRef<HTMLDivElement>(null)
  const ref = useRef<CADScene | null>(null)
  const [pose, update] = useState<Pose>()
  const current = result?.proof.frames[step]
  const p = result?.proof.points[index]
  const ray = current?.rays[index]
  const local = !!result && !whole
  const reset = () => {
    const s = ref.current!
    s.aim('front')
    s.rotate(local ? 83 : 65, local ? 34 : 24)
    s.zoom(local ? 1.18 : 1.42)
  }
  const layers = useMemo(() => {
    const chunks: ComparisonLayers['chunks'] = []
    for (const [key, mesh] of Object.entries(result?.meshes ?? initial)) {
      const moving = ['head', 'carrier'].includes(key)
      if ((local && !moving && key !== 'shaft') || ['driver', 'floor', 'fastener'].includes(key))
        continue
      chunks.push({
        mesh: moving && current ? moveMesh(mesh, current.matrix) : mesh,
        color: colors[key] ?? 0x9caac3,
      })
    }
    const layers: ComparisonLayers = {
      local: true,
      chunks,
      outlines: [],
      probe: ray ? [ray.start, ray.end] : undefined,
    }
    const [, y, z] = p?.origin ?? [0, 0, 60]
    return {
      layers,
      bounds: local ? [10, y - 12, z - 11, 35, y + 12, z + 11] : [-36, -40, 18, 51, 40, 101],
    }
  }, [result, initial, local, current, p, ray])
  useLayoutEffect(() => {
    const s = new CADScene(
      host.current!,
      // CADScene publishes only from requestAnimationFrame. Commit the SVG
      // in the very same frame as the canvas, even during a busy resize.
      (next) => flushSync(() => update(next)),
      () => {},
      () => {}
    )
    ref.current = s
    return () => {
      s.dispose()
      ref.current = null
    }
  }, [])
  useLayoutEffect(() => {
    update(undefined)
    const mesh = initial.base
    ref.current?.loadSupport(mesh, [0, 0, 0], [], 'installed', { mesh, ...layers, blocked: false })
  }, [layers, initial])
  useLayoutEffect(reset, [local])
  const probe = pose?.probe
  const tint = result?.state === 'review' ? '#76530b' : ray && ray.margin < 0 ? '#b33d0d' : '#1559ad'
  const blocked = ray?.channels?.filter((c) => c.status !== 'clear').map((c) => name(c.id))
  return (
    <section className="pr-dock" aria-label="姿态视图">
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          role="region"
          aria-label="三维测量姿态，方向键旋转，0 复位"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === '0') reset()
            const delta: Record<string, [number, number]> = {
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
            }
            if (delta[e.key]) {
              e.preventDefault()
              ref.current?.rotate(...delta[e.key])
            }
          }}
        />
        {probe?.length === 2 && ray && (
          <svg
            className="pr-probe"
            viewBox={'0 0 ' + pose!.viewport.join(' ')}
            preserveAspectRatio="none"
            aria-label={ray.code + ' 测距 ' + ray.distance.toFixed(6) + ' mm'}
          >
            {['white', tint].map((color, i) => (
              <line
                key={i}
                x1={probe[0][0]}
                x2={probe[1][0]}
                y1={probe[0][1]}
                y2={probe[1][1]}
                stroke={color}
                strokeWidth={i ? 2 : 5}
              />
            ))}
            {probe.map(([x, y], i) => (
              <circle key={i} cx={x} cy={y} r="4" stroke={tint} strokeWidth="2" fill="white" />
            ))}
            <g transform={'translate(' + probe[0][0] + ',' + probe[0][1] + ')'}>
              <path d="M0,0 L-20,-60 H-48" stroke={tint} strokeWidth="1.5" fill="none" />
              <rect x="-120" y="-76" width="146" height="32" rx="6" fill="white" stroke={tint} />
              <text x="-47" y="-56" textAnchor="middle" fill={tint} fontSize="12" fontWeight="600">
                {ray.code} · {ray.distance.toFixed(5)} mm
              </text>
            </g>
          </svg>
        )}
        {result && (
          <div className="pr-tabs">
            <button aria-pressed={whole} onClick={() => show(true)}>
              总装
            </button>
            {result.proof.points.map((r, i) => (
              <button
                key={r.code}
                aria-pressed={local && index === i}
                onClick={() => {
                  show(false)
                  point(i)
                }}
              >
                {r.code}
              </button>
            ))}
          </div>
        )}
        <div className="pr-tools">
          <Tool title="复位视图" onClick={reset}>
            <RotateCcw />
          </Tool>
          <Tool title="放大" onClick={() => ref.current?.zoom(1.2)}>
            <Plus />
          </Tool>
          <Tool title="缩小" onClick={() => ref.current?.zoom(0.84)}>
            <Minus />
          </Tool>
        </div>
        {pose && <Compass pose={pose} aim={(v) => ref.current?.aim(v)} />}
        <div className="pr-key">{pose?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          <span>安装件</span>
          <span>检测头</span>
          {!local && initial.neighbor && <span>固定邻件</span>}
        </div>
      </div>
      <div className="pr-strip">
        {result && p && ray && current ? (
          <>
            <div className="pr-row at-wrap">
              <div className="pr-options">
                <button aria-pressed={!step} onClick={() => frame(0)}>
                  公称
                </button>
                <button aria-pressed={step === p.worst} onClick={() => frame(p.worst)}>
                  {p.code} 最小余量
                </button>
              </div>
              <select aria-label="同一姿态" value={step} onChange={(e) => frame(+e.target.value)}>
                {result.proof.frames.map((f, i) => (
                  <option key={i} value={i}>
                    X {signed(f.u)} mm　Z {signed(f.angle)}°
                  </option>
                ))}
              </select>
            </div>
            <div className="pr-detail" aria-live="polite">
              <div className="at-readout">
                <strong>
                  {ray.code} · {step ? '偏移' : '公称'}　
                  {ray.solidDistance == null ? '解析预估' : '实体测距'}{' '}
                  {(ray.solidDistance ?? ray.distance).toFixed(6)} mm
                </strong>
                <span>命中 Y {ray.end[1].toFixed(5)}</span>
                <span>
                  {!blocked
                    ? '遮挡待核'
                    : blocked.length
                      ? '遮挡待查 ' + blocked.join('、')
                      : '该姿态视线畅通'}
                </span>
              </div>
              <div className="at-readout">
                <span>原量程余量 {down(ray.rangeLeft)}</span>
                <span>工作带余量 {down(ray.bandLeft)}</span>
                <b style={{ color: tint }}>计入附加要求后最小余量 {down(ray.margin)} mm</b>
              </div>
            </div>
          </>
        ) : (
          <div className="pr-detail">
            <strong>公称装配 · 定位保持条件未知</strong>
            <br />
            绿色检测头和蓝色安装件一起移动。
            {initial.shaft ? '轴、支承座和邻件固定。' : '当前仅显示连接局部，复核时载入原工位。'}
            几何模型按原比例显示。
          </div>
        )}
      </div>
    </section>
  )
}
