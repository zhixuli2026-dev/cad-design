import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { RotateCcw, Plus, Minus } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import type { XYZ } from './model'
import type { Shapes } from './attitudeData'
import { Compass, Tool } from './Viewport'
import { preview, contactVolume, type Plan, type Result } from './locatorData'

const colors: Record<string, number> = {
  base: 0xa2b5ca,
  carrier: 0x3b72cc,
  seat: 0x8499b2,
  head: 0x21978c,
  shaft: 0xb8c7d6,
  neighbor: 0xac8e61,
}
type Props = {
  rig?: {
    boundary?: boolean
    blocked: boolean
    layers: ComparisonLayers
    draw: (pose: Pose) => ReactNode
    strip: ReactNode
  }
  initial: Shapes
  plan?: Plan
  result?: Result
  compare?: Result
  dimension?: 'gap' | 'spacing'
  selectDimension?: (value: 'gap' | 'spacing') => void
}
function Gap({ pose, height, pick }: { pose: Pose; height: number; pick?: () => void }) {
  const [[x, y], [u, v]] = pose.probe!
  const [width, heightPx] = pose.viewport
  const left = Math.max(62, Math.min(width - 70, x - 95))
  const top = Math.max(76, Math.min(heightPx - 58, (y + v) / 2))
  const d = ['M', x, y, 'H', x - 22, 'V', v, 'H', u, 'M', x - 22, (y + v) / 2, 'L', left, top].join(' ')
  return (
    <>
      <svg className="pr-probe" viewBox={'0 0 ' + pose.viewport.join(' ')} aria-hidden="true">
        {pose.reveal && (
          <path
            d={pose.reveal}
            stroke="#254779"
            strokeDasharray="5 4"
            strokeWidth="1.3"
            opacity=".72"
            fill="none"
          />
        )}
        <path d={d} stroke="white" fill="none" strokeWidth="4" />
        <path d={d} stroke="#174ea5" fill="none" strokeWidth="1.6" />
        {[
          [x, y],
          [u, v],
        ].map(([a, b], i) => (
          <circle key={i} cx={a} cy={b} r="3.4" stroke="#174ea5" strokeWidth="1.5" fill="white" />
        ))}
      </svg>
      <button
        className="rv-dim"
        style={{ left: (left / width) * 100 + '%', top: (top / heightPx) * 100 + '%' }}
        onClick={pick}
        title="选择下台肩的让位要求"
      >
        净距 {(8 - height).toFixed(1)} mm
      </button>
    </>
  )
}

export default function LocatorView({
  initial,
  plan: p,
  result: r,
  compare,
  dimension,
  selectDimension,
  rig,
}: Props) {
  const host = useRef<HTMLDivElement>(null)
  const ref = useRef<CADScene | null>(null)
  const [pose, paint] = useState<Pose>()
  const [whole, show] = useState(false)
  const [hidden, hide] = useState(false)
  const [slide, move] = useState(0)
  const [peek, cut] = useState(false)
  const clash = r?.state === 'fail'
  const blocks = useMemo(
    () =>
      p && !p.blocks.length
        ? p.origins.map((origin, i) => r?.meshes['setting' + i] ?? preview(p, origin))
        : [],
    [p, r]
  )
  const x = p?.basis.skin ?? 39.75
  const lift = slide / 10
  const gap = dimension === 'gap' && lift === 0 && !whole
  const rigLayers = rig?.layers
  const view = useMemo(() => {
    const layers: ComparisonLayers = { local: true, chunks: [], outlines: [] }
    for (const [key, mesh] of Object.entries(initial)) {
      if (!whole && key !== 'base' && key !== 'carrier') continue
      if (key === 'carrier' && peek && clash && !hidden) layers.outlines.push(mesh)
      else layers.chunks.push({ mesh, color: colors[key] ?? 0x869ab7 })
    }
    if (rigLayers) {
      layers.chunks.push(...rigLayers.chunks)
      layers.probe = rigLayers.probe
      layers.outlines = rigLayers.outlines
      layers.outlineShift = rigLayers.outlineShift
    } else if (p && !hidden && blocks.length) {
      const shift: XYZ = [lift, 0, 0]
      blocks.forEach((mesh) => layers.chunks.push({ mesh, shift, color: clash ? 0xc56336 : 0xd59b43 }))
      if (compare && !lift && !whole)
        layers.outlines.push(compare.meshes.setting0, compare.meshes.setting1)
      const zone = r?.proof.placements[0].contacts.carrier.seat.zone
      if (peek && clash && zone && lift === 0) {
        const [x1, y1, z1, x2, y2, z2] = zone
        layers.probe = [
          [x1, y1, z1],
          [x2, y2, z2],
        ]
      } else if (gap) {
        const [, y] = p.origins[0]
        layers.probe = [
          [x - 0.35, y - 4, 22 + p.land],
          [x - 0.35, y - 4, 30],
        ]
      } else if (!whole) {
        layers.probe = p.origins.map(([, y]) => [x + 6 + lift, y - 2, 42] as XYZ)
      }
    }
    const bounds = whole
      ? [-36, -40, 16, rigLayers ? 56 : 54, 40, 98]
      : rigLayers
        ? [x - 13, -21, 12, x + 21, 21, 58]
        : [x - 14, -18, 15, x + 17, 18, 49]
    return { layers, bounds }
  }, [initial, p, blocks, lift, whole, peek, hidden, x, clash, r, compare, gap, rigLayers])
  function reset() {
    const s = ref.current!
    s.aim('front')
    s.rotate(whole ? 37 : rigLayers ? 62 : peek ? 64 : 43, whole ? 26 : peek ? 14 : 24)
    s.zoom(whole ? 1.37 : rigLayers ? 1.52 : 1.68)
  }
  useLayoutEffect(() => {
    const s = new CADScene(
      host.current!,
      (v) => flushSync(() => paint(v)),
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
    paint(undefined)
    ref.current?.loadSupport(initial.base, [0, 0, 0], [], 'installed', {
      mesh: initial.base,
      ...view,
      blocked: false,
    })
  }, [view, initial])
  useLayoutEffect(reset, [whole, peek])
  useLayoutEffect(() => {
    hide(false)
    cut(false)
    move(0)
  }, [p, r])
  const probe = pose?.probe
  const detail = clash && peek && lift === 0
  const label = detail
    ? '单处交叠 ' + r.proof.placements[0].contacts.carrier.seat.volume.toFixed(2) + ' mm³'
    : '间距 ' + p?.spacing + ' mm'
  return (
    <section className="pr-dock" aria-label={rig ? '托持与退出' : '定位与撤离'}>
      <div className="workspace">
        <div
          ref={host}
          className="model-view"
          tabIndex={0}
          role="region"
          aria-label={rig ? '三维托架，方向键旋转，0 复位' : '三维侧向定位，方向键旋转，0 复位'}
          onKeyDown={(e) => {
            if (e.key === '0') reset()
            const step: Record<string, [number, number]> = {
              ArrowUp: [0, 10],
              ArrowDown: [0, -10],
              ArrowLeft: [-10, 0],
              ArrowRight: [10, 0],
            }
            if (step[e.key]) {
              e.preventDefault()
              ref.current?.rotate(...step[e.key])
            }
          }}
        />
        {pose && rig?.draw(pose)}
        {!rig && pose && probe?.length === 2 && p && !hidden && gap && (
          <Gap pose={pose} height={p.land} pick={() => selectDimension?.('gap')} />
        )}
        {!rig && pose && probe?.length === 2 && p && !hidden && !gap && (
          <svg
            className="pr-probe"
            viewBox={'0 0 ' + pose.viewport.join(' ')}
            preserveAspectRatio="none"
            aria-label={label}
          >
            {pose.reveal && (
              <path
                d={pose.reveal}
                stroke="#36577b"
                strokeDasharray={compare ? '5 4' : undefined}
                strokeWidth="1"
                opacity=".65"
                fill="none"
              />
            )}
            <path
              d={[
                'M',
                probe[0][0],
                probe[0][1],
                'v',
                -38,
                'L',
                probe[1][0],
                probe[1][1] - 38,
                'v',
                38,
              ].join(' ')}
              stroke="white"
              strokeWidth="4"
              fill="none"
            />
            <g stroke={detail ? '#a23212' : '#23528b'} strokeWidth="1.6" fill="white">
              {probe.map(([x1, y1], i) => (
                <g key={i}>
                  <line x1={x1} y1={y1} x2={x1} y2={y1 - 38} />
                  <circle cx={x1} cy={y1} r="3.4" />
                </g>
              ))}
              <line x1={probe[0][0]} y1={probe[0][1] - 38} x2={probe[1][0]} y2={probe[1][1] - 38} />
              <g
                transform={
                  'translate(' +
                  (probe[0][0] + probe[1][0]) / 2 +
                  ',' +
                  ((probe[0][1] + probe[1][1]) / 2 - 38) +
                  ')'
                }
              >
                <rect x={detail ? -75 : -47} y="-14" width={detail ? 150 : 94} height="28" rx="6" />
                <text
                  stroke="none"
                  x="0"
                  y="4"
                  textAnchor="middle"
                  fontSize="12"
                  fontWeight="600"
                  fill={detail ? '#a23212' : '#23528b'}
                >
                  {label}
                </text>
              </g>
            </g>
          </svg>
        )}
        <div className="pr-tabs">
          <button
            aria-pressed={whole}
            onClick={() => {
              cut(false)
              show(true)
            }}
          >
            总装
          </button>
          <button
            aria-pressed={!whole && !peek}
            onClick={() => {
              cut(false)
              show(false)
            }}
          >
            {rig ? '托架局部' : '定位局部'}
          </button>
          {selectDimension && !whole && (
            <button
              onClick={() => {
                hide(false)
                move(0)
                selectDimension(gap ? 'spacing' : 'gap')
              }}
            >
              {gap ? '显示间距' : '显示净距'}
            </button>
          )}
          {clash && (
            <button
              aria-pressed={peek}
              onClick={() => {
                move(0)
                hide(false)
                show(false)
                cut(true)
              }}
            >
              透视干涉
            </button>
          )}
        </div>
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
          <span>基座</span>
          {!!blocks.length && !hidden && <span className={clash ? 'lc-red' : ''}>定位块</span>}
          {rig && (
            <>
              <span className={rig.blocked ? 'sd-bad-part' : 'sd-green'}>
                {rig.blocked ? '托架受限' : '托架'}
              </span>
              <span className="sd-slate">夹持面</span>
              {rig.boundary && <span className="ps-bound">现场边界</span>}
            </>
          )}
          {compare && !hidden && !whole && !lift && <span className="rv-ghost">原版</span>}
        </div>
      </div>
      <div className="pr-strip">
        {rig ? (
          rig.strip
        ) : p && blocks.length ? (
          <>
            <div className="pr-row at-wrap">
              <div className="pr-options">
                <button
                  aria-pressed={hidden}
                  onClick={() => {
                    hide(true)
                    cut(false)
                  }}
                >
                  原装配
                </button>
                <button
                  aria-pressed={!hidden && !slide}
                  onClick={() => {
                    hide(false)
                    move(0)
                  }}
                >
                  贴合
                </button>
                <button
                  aria-pressed={!hidden && slide === 80}
                  onClick={() => {
                    hide(false)
                    move(80)
                    cut(false)
                  }}
                >
                  抽出
                </button>
              </div>
              <div className="pr-feed lc-slide">
                <input
                  aria-label="向外抽出距离"
                  type="range"
                  min="0"
                  step="1"
                  max="80"
                  value={slide}
                  disabled={hidden}
                  onChange={(e) => {
                    move(+e.target.value)
                    cut(false)
                  }}
                />
                <strong>+X　{hidden ? '—' : lift.toFixed(1)} mm</strong>
              </div>
            </div>
            <div className="pr-detail" aria-live="polite">
              <b>
                {hidden
                  ? '原孔组与原工位'
                  : r
                    ? '实体复验 · ' + (lift ? '撤离位置' : '落座位置')
                    : '名义轮廓预览 · 待实体核查'}
              </b>
              <div>
                {clash ? (
                  '落座时两处共交叠 ' + contactVolume(r).toFixed(2) + ' mm³，抽出终点分离也不能采用。'
                ) : (
                  <>
                    下部靠基座 X {p.basis.base}，上部靠安装件 X {p.basis.skin}。
                    {r ? '已核查 +X 全段抽出空间。' : '向外抽出 ' + p.release + ' mm，需额外临时空间。'}
                  </>
                )}
              </div>
            </div>
          </>
        ) : (
          <div className="pr-detail">
            <b>定位基准 · 总装坐标</b>
            <div>蓝色安装件与基座的右端面可供找正。原孔组继续承担紧固。</div>
          </div>
        )}
      </div>
    </section>
  )
}
