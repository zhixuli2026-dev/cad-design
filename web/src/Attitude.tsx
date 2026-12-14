import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  ArrowLeft,
  Download,
  RotateCcw,
  Plus,
  Minus,
  LoaderCircle,
  Square,
  ArrowRight,
} from 'lucide-react'
import { flushSync } from 'react-dom'
import { CADScene, type Pose, type ComparisonLayers } from './scene'
import { Compass, Tool } from './Viewport'
import { angularBound } from './practiceData'
import {
  sample,
  ready,
  moveMesh,
  issue,
  headline,
  down,
  interval,
  signed,
  name,
  controls,
  type Setup,
  type Study,
  type Shapes,
} from './attitudeData'
import './practice.css'
import './attitude.css'

type Props = {
  brand: ReactNode
  practice?: boolean
  compare: boolean
  initial: Shapes
  parent: object
  play: number
  pitch: number
  axis: number
  mount: number
  codes: string[]
  back: () => void
}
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
const labels = {
  source: '定位依据',
  travel: 'X 偏差 ± mm',
  yaw: '绕 Z ± °',
  reserve: '附加余量 mm',
  budget: '余量依据',
}
const empty: Setup = { kind: 'trial', source: '', travel: '', yaw: '', reserve: '', budget: '' }

function Sight({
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
  result?: Study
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
  const blocked = ray?.channels.filter((c) => c.status !== 'clear').map((c) => name(c.id))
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
                  {ray.code} · {step ? '偏移' : '公称'}　实体测距 {ray.solidDistance.toFixed(6)} mm
                </strong>
                <span>命中 Y {ray.end[1].toFixed(5)}</span>
                <span>{blocked?.length ? '遮挡待查 ' + blocked.join('、') : '该姿态视线畅通'}</span>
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

function save(study: Study) {
  const url = URL.createObjectURL(new Blob([study.record], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'held-sight-' + study.receipt.slice(0, 12) + '.json'
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30000)
}
function Results({
  r,
  index,
  point,
  tryCap,
}: {
  r: Study
  index: number
  point: (i: number) => void
  tryCap: (n: number) => void
}) {
  const { bounds: b, points, critical, frames, clearances } = r.proof
  const c = points[critical],
    p = points[index]
  const here = r.options.find((v) => v.pitch === r.pitch)!
  const cap = here.cap
  const possible = r.options.filter((v) => v.cap !== null)
  const same =
    possible.length > 1 && possible.every((v) => v.cap === cap) && here.reason.includes('measurement')
  const safe =
    Object.values(clearances).every((o) => o.safe) &&
    points.every((pt) => Object.values(pt.channels).every((o) => o.safe))
  const valid = r.state !== 'review'
  return (
    <>
      <h2 className={r.state === 'pass' ? 'pr-good' : 'pr-warn'} role="status">
        {headline(r)}
      </h2>
      <p>
        {r.control.kind === 'trial' ? '试算' : '声明条件'} · X ±{r.control.travel} mm，绕 Z ±
        {r.control.yaw}°，量程两端各留 {r.control.reserve} mm。
      </p>
      {!valid ? (
        <p className="pr-warn">
          {r.reasons.map((k) => issue[k] ?? k).join('、')}。以下只显示数学试算，未确认整个区间可达。
        </p>
      ) : (
        <p>
          {c.code} 受{controls[c.control]}限制。
          {r.reasons.includes('reserve')
            ? '该姿态仍在原窗口内，附加要求差 ' + (-c.margin).toFixed(6) + ' mm。'
            : r.state === 'fail'
              ? '该姿态不能满足给定窗口。'
              : '所给区间最小余量 ≥ ' + down(c.margin) + ' mm。'}
          {Math.abs(c.origin[1]) > 1e-6 && '发射点偏离孔组中线，绕 Z 转动会改变测距。'}
        </p>
      )}
      {r.state === 'pass' && cap === Number(r.control.yaw) && (
        <p className="pr-warn">
          当前在初筛临界值上。这里没有计入工装重复性和测量不确定度，请勿直接用作公差。
        </p>
      )}
      <div className="at-points" role="group" aria-label="按测点定位">
        {points.map((pt, i) => (
          <button key={pt.code} aria-pressed={index === i} onClick={() => point(i)}>
            <b>{pt.code}</b>
            <span>
              {i === critical ? '最敏感 · ' : ''}
              {controls[pt.control]}
            </span>
            <b className={pt.margin < 0 ? 'pr-warn' : ''}>{down(pt.margin)}</b>
            <ArrowRight size={14} />
          </button>
        ))}
      </div>
      <div className="at-band">
        <strong>
          {p.code} · {p.source}
        </strong>
        <div>
          距离 {interval(p.distances)}，要求 {p.window.join(' 至 ')}
        </div>
        <div>
          命中 Y {interval(p.ys)}，要求 {p.band.join(' 至 ')}
        </div>
        <div>
          {frames.length} 个姿态核对实体。{safe ? '连续通道与周边净距下界满足。' : '连续包络待复核。'}
        </div>
      </div>
      <div className="pr-change">
        <h3>{r.options.length > 1 ? '改孔距能改善吗' : '保留孔距，核对定位控制'}</h3>
        <p>
          {same
            ? '同一基准和姿态下，改孔距会影响装配余隙，测距保持不变。应先核对定位能力。'
            : '固定 X 偏差与余量，筛选可试的定位转角。'}
          {!r.control.compare && '委托未允许改孔距。'}
        </p>
        <table>
          <thead>
            <tr>
              <th>孔距</th>
              <th>肩部余隙</th>
              <th>可试 ± °</th>
              <th>当前条件</th>
            </tr>
          </thead>
          <tbody>
            {r.options.map((o) => (
              <tr key={o.pitch} className={o.pitch === r.pitch ? 'at-picked' : ''}>
                <td>
                  {o.pitch}
                  {o.pitch === r.pitch ? ' · 现' : ''}
                </td>
                <td>{down(o.fit)}</td>
                <td>{o.cap === null ? '—' : o.cap.toFixed(3)}</td>
                <td title={o.issues.map((k) => issue[k] ?? k).join('、')}>
                  {o.issues.length ? (issue[o.issues[0]] ?? '原方案受限') : '初筛满足'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <small>
          仅按孔组、尺寸链及量程初筛。换孔距需返回重建。可试值向下取至
          0.001°，仅作临界参考，需复验实体与实际工装能力。
        </small>
        {cap !== null && cap < Number(r.control.yaw) && (
          <button className="secondary" onClick={() => tryCap(cap)}>
            试用 ±{cap.toFixed(3)}° <ArrowRight size={15} />
          </button>
        )}
      </div>
      <details>
        <summary>定位、遮挡与计算依据</summary>
        <p>
          {r.control.source} · {r.control.budget || '未加量程余量'}。总装孔组中心 X {r.axis}，Y
          0。两孔最大偏心 {b.axisShift.toFixed(6)}，肩部余隙下界 {down(b.fit)}，要求 ≥ 0.02。安装件 X
          偏移上界 {Math.ceil(b.xUse * 1e6) / 1e6}，许可 {b.xLimit} mm。
        </p>
        <p>
          对独立组合的平移与转角，检查端点和距离驻点。用最长射线及固定物相对位移界检查全程。各测点最差值可能出现在不同姿态。
        </p>
        <p>{p.code} 视线下界 · 检测头略去起点 0.0001 mm</p>
        {Object.entries(p.channels).map(([k, v]) => (
          <div key={k} className="pr-row">
            <span>{name(k)}</span>
            <span>
              {down(v.lower)}　{v.safe ? '畅通' : '待查'}
            </span>
          </div>
        ))}
        <p>实体净距下界 / 要求</p>
        {Object.entries(clearances).map(([k, v]) => (
          <div key={k} className="pr-row">
            <span>{name(k)}</span>
            <span>
              {down(v.lower)} / {v.required}　{v.safe ? '满足' : '待查'}
            </span>
          </div>
        ))}
        <p>
          连接 {r.parent.slice(0, 12)} · 核查 {r.receipt.slice(0, 12)}
        </p>
      </details>
    </>
  )
}

export default function Attitude({
  brand,
  practice,
  compare,
  initial,
  parent,
  play,
  axis,
  pitch,
  mount,
  codes,
  back,
}: Props) {
  const [form, edit] = useState(empty)
  const [whole, show] = useState(false)
  const [confirmed, agree] = useState(false)
  const [r, set] = useState<Study>()
  const [index, focus] = useState(0)
  const [step, frame] = useState(0)
  const [busy, wait] = useState(false)
  const [warning, warn] = useState('')
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => () => active.current?.abort(), [])
  function point(i: number) {
    show(false)
    focus(i)
    frame(r?.proof.points[i].worst ?? 0)
  }
  function change(v: Setup) {
    if (busy) return
    if (r) panel.current?.scrollTo(0, 0)
    set(undefined)
    focus(0)
    frame(0)
    agree(false)
    edit(v)
    warn('')
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait(false)
    warn('已停止等待，忽略旧结果。后台计算可能仍在运行。')
  }
  async function verify() {
    if (busy || !confirmed || !ready(form, mount)) return
    const ctrl = new AbortController()
    active.current = ctrl
    wait(true)
    warn('')
    try {
      const response = await fetch(
        practice ? '/api/practice/attitude' : '/api/projects/support/incoming/joint/attitude',
        {
          signal: ctrl.signal,
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({
            parent,
            control: { ...form, datum: 'pattern-midpoint', confirmed, compare },
          }),
        }
      )
      const data = await response.json()
      if (!response.ok)
        throw Error(typeof data.detail === 'string' ? data.detail : '请核对尺寸、来源和原工位。')
      if (ctrl.signal.aborted) return
      const i = data.proof.critical
      show(false)
      set(data)
      focus(i)
      frame(data.proof.points[i].worst)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '核查未完成')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait(false)
      }
    }
  }
  function field(k: keyof typeof labels) {
    return (
      <label>
        {labels[k]}
        <input
          inputMode={k === 'source' || k === 'budget' ? 'text' : 'decimal'}
          value={form[k]}
          maxLength={64}
          disabled={busy}
          onChange={(e) => change({ ...form, [k]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <div className="pr-shell at-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>测量姿态</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'} · 孔距 {pitch} mm
        </span>
        <div className="pr-actions">
          <button onClick={back}>
            <ArrowLeft size={16} />
            返回改型
          </button>
        </div>
      </header>
      <div className="pr-body">
        <Sight
          whole={whole}
          show={show}
          initial={initial}
          result={r}
          index={index}
          step={step}
          point={point}
          frame={frame}
        />
        <aside className="pr-panel" aria-label="测量与定位">
          <div className="pr-scroll" ref={panel}>
            {r ? (
              <Results
                r={r}
                point={point}
                index={index}
                tryCap={(n) =>
                  change({ ...form, kind: 'trial', source: '定位控制试算', yaw: n.toFixed(3) })
                }
              />
            ) : (
              <>
                <h2>装好后还能测到吗</h2>
                <p>
                  {codes.join('、')} 同站测 Ø32 外圆。孔距 {pitch} mm 给出的间隙转角上界为{' '}
                  {angularBound(play)}°。装好后能保持多准，仍需定位依据。
                </p>
                <p>
                  以总装两孔中点 X {axis}、Y 0 为基准。检测头随安装件绕 +Z 转动，再沿 X
                  平移。其余自由度锁定。
                </p>
                <div className="pr-change">
                  <div className="pr-row">
                    <h3>保持条件</h3>
                    <button
                      disabled={busy || mount < Number(sample.travel)}
                      className="pr-link"
                      onClick={() => change(sample)}
                    >
                      载入定位试算
                    </button>
                  </div>
                  <div className="pr-options pr-length">
                    {(['trial', 'declared'] as const).map((k) => (
                      <button
                        key={k}
                        disabled={busy}
                        aria-pressed={form.kind === k}
                        onClick={() => change({ ...empty, kind: k })}
                      >
                        {k === 'trial' ? '试算假设' : '图纸或工艺给定'}
                      </button>
                    ))}
                  </div>
                  {field('source')}
                  <div className="at-fields">
                    {field('travel')}
                    {field('yaw')}
                  </div>
                  <small>偏差 0 至 {Math.min(mount, 1)} mm，转角 0 至 3°。最多四位小数。</small>
                  <div className="at-fields">
                    {field('reserve')}
                    {field('budget')}
                  </div>
                  <small>量程两端各留 0 至 2 mm。不加余量请填 0。来源仅记录代号，需自行核对。</small>
                  <label className="at-agree">
                    <input
                      type="checkbox"
                      disabled={busy}
                      checked={confirmed}
                      onChange={(e) => agree(e.target.checked)}
                    />
                    按此基准核查。假定 X 与转角可独立组合，紧固后一直保持在该范围内。
                  </label>
                </div>
              </>
            )}
          </div>
          <div className="pr-foot">
            <small>
              仅评估几何可测性。工装保持能力、受力变形与测量精度未验证。原连接包不含本次评估。
            </small>
            {warning && (
              <p className="pr-warn" role="alert">
                {warning}
              </p>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle className="spin" size={16} />
                  复算原连接与视线
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={13} />
                  停止等待
                </button>
              </div>
            ) : r ? (
              <div className="pr-row">
                <button className="pr-link" onClick={() => save(r)}>
                  <Download size={15} />
                  下载核查记录
                </button>
                <button className="secondary" onClick={() => change(form)}>
                  修改定位条件
                </button>
              </div>
            ) : (
              <button className="primary" disabled={!confirmed || !ready(form, mount)} onClick={verify}>
                核查测量姿态 <ArrowRight size={16} />
              </button>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
