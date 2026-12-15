import { useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw } from 'lucide-react'
import { CADScene, type ComparisonLayers, type Pose } from './scene'
import { Compass, Tool } from './Viewport'
import type { Result } from './holdingStudy'
import { mm } from './batchStudy'
import {
  ends,
  labels,
  type End,
  type Sample,
  type Beam,
  type Batch,
  type Code,
  state,
} from './metrologyStudy'

type Mode = 'local' | 'installed' | 'section'
const modes = { local: '测线', installed: '总装', section: '截面' }
const colors: Record<string, number> = {
  seat: 0x567ca3,
  head: 0x27847d,
  shaft: 0xc4d1e0,
  bridge: 0x456da0,
  pad: 0xca7d38,
  end: 0xca7d38,
}
const names: Record<string, string> = {
  base: '基座',
  frame: '端架',
  carrier: '安装架',
  jaw: '止挡',
  seat: '支承座',
  head: '固定测头',
  shaft: '工件',
  bridge: '桥板',
  pad: '上压杆',
  end: '端杆',
}
const blue = '#135eca',
  red = '#bc451c',
  teal = '#057a72'
const signed = (n: number) => (n > 0 ? '+' : '') + mm(n, 6)
function reset(v: CADScene, m: Mode) {
  v.aim('front')
  v.rotate(m === 'installed' ? -42 : -70, m === 'installed' ? 25 : 28)
  v.zoom(m === 'installed' ? 1.37 : 1.32)
}
// V flanks are construction lines in the measuring plane, not a second physical support.
function Section({ t, b, tone }: { t: Sample; b: Beam; tone: string }) {
  const u = 8,
    x = (n: number) => 185 + u * n,
    z = (n: number) => 192 + (60 - n) * u
  const axis = z(t.z),
    tip = x(t.hitX),
    beam = z(63),
    head = x(22),
    mid = x(0)
  const y = (p: number) => z(t.root + Math.abs(p) / Math.tan((t.beta * Math.PI) / 180))
  return (
    <svg
      className="mr-cut"
      role="img"
      aria-label={b.code + ' 所在 XZ 截面，沿负 X 取近交点'}
      viewBox="0 0 456 404"
    >
      <defs>
        <pattern
          id="mr-cut-grid"
          width="6"
          height="6"
          patternTransform="rotate(34)"
          patternUnits="userSpaceOnUse"
        >
          <line y2="6" stroke="#cbd8e9" strokeWidth="2" />
        </pattern>
      </defs>
      <path
        d={
          'M' +
          x(-20) +
          ' ' +
          y(20) +
          ' L' +
          mid +
          ' ' +
          z(t.root) +
          ' L' +
          x(20) +
          ' ' +
          y(20) +
          'v12L' +
          mid +
          ' ' +
          (z(t.root) + 12) +
          ' L' +
          x(-20) +
          ' ' +
          (y(20) + 12) +
          'Z'
        }
        fill="url(#mr-cut-grid)"
        stroke="#7b94b1"
      />
      <circle cx={mid} cy={axis} r={(t.d * u) / 2} fill="#e1ebf6" stroke="#3e668e" strokeWidth="1.7" />
      <path
        d={'M24 ' + axis + 'H332 M' + mid + ' 36 V' + (z(t.root) + 20)}
        stroke="#7d98b8"
        strokeDasharray="12 4 2 4"
      />
      {[-1, 1].map((k) => (
        <circle key={k} cx={x(k * t.x)} cy={y(t.x)} r={3.8} fill={teal} stroke="white" />
      ))}
      <circle cx={mid} cy={axis} r="3" fill="#314968" />
      <path d={'M' + head + ' ' + (beam - 19) + 'h55v38h-55z'} fill="#dfefeb" stroke={teal} />
      <path d={'M' + head + ' ' + beam + 'H' + tip} stroke={tone} strokeWidth="3" />
      <path
        d={'M' + tip + ' ' + beam + 'V48 M' + head + ' ' + beam + 'V48 M' + tip + ' 54 H' + head}
        fill="none"
        stroke={tone}
      />
      <circle cx={tip} cy={beam} r="4" fill={tone} stroke="white" />
      <text x={mid} y={axis + 27} textAnchor="middle">
        Z {mm(t.z, 5)}
      </text>
      <text x={mid} y={axis - 35} textAnchor="middle">
        Ø{mm(t.d, 2)}
      </text>
      <text x={head + 27} y={beam + 5} textAnchor="middle" fill={teal}>
        {b.code}
      </text>
      <text x={(tip + head) / 2} y="37" textAnchor="middle" fill={tone}>
        几何 {mm(t.physical, 6)}
      </text>
      <text x="22" y="26">
        Y = {b.origin[1]} mm
      </text>
      <text x="22" y="49">
        安装 {signed(t.offset)}
      </text>
      <text x={x(12)} y={y(12) + 37}>
        β {mm(t.beta, 2)}°
      </text>
      <text x={mid} y={z(t.root) + 33} textAnchor="middle">
        H {mm(t.root, 3)}
      </text>
    </svg>
  )
}
export default function MetrologyScene({
  assembly,
  b,
  line,
  pose,
  choose,
  station,
  reserve,
}: {
  station?: {
    trial: boolean
    mode: Mode
    selected: string
    setMode: (v: Mode) => void
    highlight: (name: string) => void
  }
  assembly: Result
  b: Batch
  line: Beam
  pose: End
  choose: (code: Code, k: End) => void
  reserve: number
}) {
  const host = useRef<HTMLDivElement>(null),
    view = useRef<CADScene | null>(null)
  const [projection, project] = useState<Pose>(),
    [simple, change] = useState<Mode>('local'),
    [localPick, pick] = useState('')
  const mode = station?.mode ?? simple
  const picked = station?.selected ?? localPick
  const active = useRef(station)
  useLayoutEffect(() => {
    active.current = station
  }, [station])
  const t = b.chain.poses[pose],
    y = line.origin[1],
    local = mode === 'local',
    section = mode === 'section'
  const [lo, hi] = line.test,
    [a, c] = b.chain.interval
  const margin = Math.min(t.reading - lo, hi - t.reading) - reserve
  const tone = state(margin) === 'inside' ? blue : red
  const geometry = useMemo(() => {
    const v = assembly.views[String(b.diameter)]
    const layers: ComparisonLayers = {
      local: true,
      chunks: [],
      outlines: [],
      probe: [line.origin, [t.hitX, y, 63]],
    }
    for (let i = 0; i <= 72; i++) {
      const angle = (i * Math.PI) / 36
      layers.probe!.push([(t.d / 2) * Math.cos(angle), y, t.z + (t.d / 2) * Math.sin(angle)])
    }
    for (const [key, mesh] of Object.entries(v)) {
      if (key.includes('Tool') || (local && !['shaft', 'head', 'seat'].includes(key))) continue
      layers.chunks.push({
        mesh,
        color: key === picked ? 0x3987ee : (colors[key] ?? 0x819bb8),
        instance: key,
        selectable: key in names && (!!station || !['base', 'frame', 'carrier', 'jaw'].includes(key)),
      })
    }
    const bounds = local ? [-22, -32, 36, 36, 32, 85] : [-40, -68, 6, 46, 68, 112]
    return { mesh: v.base, layers, bounds, blocked: false }
  }, [assembly, b, line, t, y, local, picked, !!station])
  useLayoutEffect(() => {
    if (section) return
    const v = new CADScene(
      host.current!,
      project,
      (h) => {
        const target = h.instance && h.instance in names ? h.instance : ''
        if (active.current) {
          if (target) active.current.highlight(target)
        } else pick(target)
      },
      () => {}
    )
    view.current = v
    return () => {
      v.dispose()
      view.current = null
    }
  }, [section])
  useLayoutEffect(() => {
    view.current?.loadSupport(geometry.mesh, [0, 0, 0], [], 'installed', geometry)
  }, [geometry, section])
  useLayoutEffect(() => {
    if (view.current) reset(view.current, mode)
    pick('')
  }, [mode, b.diameter])
  const pts = projection?.probe
  const max = Math.max(hi, c) + 0.4,
    min = Math.max(0, Math.min(lo, a) - 0.4)
  const pct = (n: number) => (100 * n) / (max - min) + '%'
  return (
    <section className="pr-dock" aria-label="测线工作位">
      <div className="workspace">
        {section ? (
          <Section t={t} b={line} tone={tone} />
        ) : (
          <>
            <div
              className="model-view"
              ref={host}
              tabIndex={0}
              role="region"
              aria-label="测线三维装配，方向键旋转，按 0 复位"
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
                if (e.key === '0' && view.current) reset(view.current, mode)
              }}
            />
            {pts && pts.length === 75 && (
              <svg className="pr-probe" aria-hidden>
                <polyline
                  points={pts
                    .slice(2)
                    .map((p) => p.join(','))
                    .join(' ')}
                  stroke="white"
                  strokeWidth={3}
                  fill="none"
                />
                <polyline
                  points={pts
                    .slice(2)
                    .map((p) => p.join(','))
                    .join(' ')}
                  stroke={blue}
                  strokeWidth={1.4}
                  fill="none"
                  strokeDasharray="6 3"
                />
                <path
                  d={'M' + pts[0].join(' ') + 'L' + pts[1].join(' ')}
                  strokeWidth={6}
                  stroke="white"
                />
                <path
                  d={'M' + pts[0].join(' ') + 'L' + pts[1].join(' ') + 'l-28 -38h-14'}
                  stroke={tone}
                  strokeWidth={2.5}
                  fill="none"
                />
                <g transform={'translate(' + pts[1].join(' ') + ')'}>
                  <circle r={4} fill={tone} stroke="white" />
                  <rect x={-84} y={-50} width="44" height="24" rx="5" fill={tone} />
                  <text x={-62} y={-34} fill="white" fontSize={13} textAnchor="middle">
                    {line.code}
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
            {projection && <Compass pose={projection} aim={(v) => view.current?.aim(v)} />}
          </>
        )}
        <div className="pr-tabs">
          {(Object.keys(modes) as Mode[]).map((k) => (
            <button
              key={k}
              aria-pressed={mode === k}
              onClick={() => (station ? station.setMode(k) : change(k))}
            >
              {modes[k]}
            </button>
          ))}
        </div>
        <div className="pr-key">{section ? 'X–Z' : projection?.cpu ? 'CPU' : 'WebGL'} · mm</div>
        <div className="pr-legend">
          <b>
            {section
              ? 'Ø' + b.diameter + ' · V 面投影 · 固定测头'
              : picked
                ? names[picked] + (station ? ' · ' + labels[pose] + '截线' : '')
                : (local ? '局部' : '总装') + ' · 名义实体与' + labels[pose] + '截线'}
          </b>
        </div>
      </div>
      <div className="pr-strip mr-strip">
        <div className="mr-select">
          <div>
            {b.lines.map((l) => (
              <button
                key={l.code}
                aria-pressed={line.code === l.code}
                onClick={() => choose(l.code, pose)}
              >
                {l.code}
              </button>
            ))}
          </div>
          <div>
            {ends.map((k) => (
              <button key={k} aria-pressed={pose === k} onClick={() => choose(line.code, k)}>
                {labels[k]}
              </button>
            ))}
          </div>
        </div>
        <div
          className="mr-scale"
          role="img"
          aria-label={
            (station ? (station.trial ? '试算范围 ' : '已存范围 ') : '试案范围 ') +
            lo +
            ' 至 ' +
            hi +
            '，需求 ' +
            mm(a, 6) +
            ' 至 ' +
            mm(c, 6)
          }
        >
          <i style={{ left: pct(lo - min), width: pct(hi - lo) }} />
          <b style={{ left: pct(a - min), width: pct(c - a) }} />
          <em style={{ left: pct(t.reading - min), background: tone }} />
        </div>
        <div className="mr-values">
          <span>
            {station ? (station.trial ? '试算' : '已存') : '试案'} {lo} – {hi}
          </span>
          <span>
            读数 <strong>{mm(t.reading, 6)}</strong>
          </span>
          <span style={{ color: tone }}>净余 {signed(margin)} mm</span>
        </div>
      </div>
    </section>
  )
}
