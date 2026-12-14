import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Download, LoaderCircle, Square, Undo2 } from 'lucide-react'
import LocatorView from './LocatorView'
import type { ComparisonLayers, Pose } from './scene'
import type { XYZ } from './model'
import type { SessionView } from './changeData'
import { preview, download } from './locatorData'
import {
  defaults,
  frame,
  stops,
  blockers,
  crossbar,
  jaw,
  type Spec,
  type Trial,
  type Inputs,
} from './saddleData'
import './saddle.css'

type Props = { brand: ReactNode; session: SessionView; practice?: boolean; back: () => void }

function assembly(
  session: SessionView,
  p: Spec,
  r: Trial | undefined,
  t: number,
  compare: boolean
): ComparisonLayers {
  const layers: ComparisonLayers = { local: true, chunks: [], outlines: [] }
  const { x: dx, opening } = frame(t)
  const shift: XYZ = [dx, 0, 0]
  const b = session.report
  for (const key of ['setting0', 'setting1']) {
    layers.chunks.push({ mesh: b.meshes[key], color: 0xd69b40, shift })
  }
  layers.chunks.push({
    mesh: r?.meshes.saddle ?? crossbar(p),
    color: p.issues.some((k) => k !== 'authority') ? 0xc96139 : 0x16877b,
    shift,
  })
  for (const [key, box] of Object.entries(p.tools)) {
    const y = key === 'stop' ? 0 : key === 'jaw0' ? -opening : opening
    layers.chunks.push({ mesh: r?.meshes[key] ?? jaw(box), color: 0x525e78, shift: [dx, y, 0] })
  }
  const front = p.origin[0] + dx
  layers.probe = [
    [front + Math.min(p.depth, 4.5), -p.spacing / 2, 22],
    [front + 2.75, -3 - opening, 46],
  ]
  if (compare) {
    const first = p.initial
    layers.outlines.push(crossbar(p, first.nominalWidth, 4.5))
    for (const sign of [-1, 1]) {
      layers.outlines.push(
        preview({ ...b.plan, land: first.land }, [b.plan.basis.base, (sign * first.spacing) / 2 + 2, 22])
      )
    }
    layers.outlineShift = shift
  }
  return layers
}

function Labels({
  pose,
  p,
  select,
  focus,
}: {
  pose: Pose
  p: Spec
  select: (n: number) => void
  focus: number
}) {
  const [w, h] = pose.viewport
  if (!pose.probe || pose.probe.length !== 2) return null
  const labels = pose.probe.map(([x, y], i) => {
    const end = Math.max(60, Math.min(w - 94, x - (w < 500 ? 57 : 98)))
    const row = i
      ? Math.max(88, Math.min(h / 2 - 25, y - 25))
      : Math.min(h - 60, Math.max(h / 2 + 25, y + 20))
    return { x, y, end, row, text: i ? '夹持面' : '托底 ' + p.width + ' mm' }
  })
  return (
    <>
      <svg className="pr-probe" viewBox={'0 0 ' + pose.viewport.join(' ')} aria-hidden="true">
        {pose.reveal && (
          <path
            d={pose.reveal}
            stroke="#254779"
            strokeDasharray="5 4"
            strokeWidth="1.25"
            opacity=".75"
            fill="none"
          />
        )}
        {labels.map(({ x, y, end, row }, i) => (
          <g key={i}>
            <path d={`M${x} ${y} L${end} ${row}`} stroke="white" strokeWidth="4" />
            <path d={`M${x} ${y} L${end} ${row}`} stroke="#1558a9" strokeWidth="1.5" />
            <circle cx={x} cy={y} r="3.5" fill="white" stroke="#1558a9" strokeWidth="2" />
          </g>
        ))}
      </svg>
      {labels.map(({ end, row, text }, i) => (
        <button
          key={i}
          className="rv-dim"
          aria-pressed={i === focus}
          style={{ left: (end / w) * 100 + '%', top: (row / h) * 100 + '%' }}
          onClick={() => select(i)}
        >
          {text}
        </button>
      ))}
    </>
  )
}
function Motion({ t, move, p }: { t: number; move: (t: number) => void; p: Spec }) {
  const { x, opening, stage } = frame(t)
  const beyond = Number((p.seat + x - p.limit).toFixed(4))
  return (
    <>
      <div className="pr-row sd-motion">
        <div className="pr-options">
          {stops.map(([at, label]) => (
            <button key={at} aria-pressed={t === at} onClick={() => move(at)}>
              {label}
            </button>
          ))}
        </div>
        <strong>
          +X {x.toFixed(1)}　单指 {opening.toFixed(1)} mm
        </strong>
      </div>
      <input
        type="range"
        min="0"
        max="24"
        step="0.1"
        value={t}
        aria-label="托架动作进度"
        aria-valuetext={
          stage[1] + '，X 位移 ' + x.toFixed(1) + ' mm，单指张开 ' + opening.toFixed(1) + ' mm'
        }
        onChange={(e) => move(+e.target.value)}
      />
      <div className="sd-line" aria-live="polite">
        {beyond > 0 ? <b className="pr-warn">超出许可 {beyond} mm · 仅示意</b> : <b>{stage[1]}</b>}　
        {stage[2]}
      </div>
    </>
  )
}

function Results({ trial: r, session }: { trial: Trial; session: SessionView }) {
  const v = r.proof
  const minTool = (checks: Record<string, { lower: number }>) =>
    Math.min(...['driver0', 'driver1', 'shank0', 'shank1'].map((k) => checks[k].lower))
  const support = minTool(v.checks)
  const overall = Math.min(
    support,
    ...session.report.proof.placements.map((item) => minTool(item.checks))
  )
  return (
    <>
      <p className="pr-good">
        两处托底各 {v.joints.setting0.area} mm²。夹指接触各 {v.grip.jaw0.area} mm²，顶面定高{' '}
        {v.stop.area} mm²。
      </p>
      <p>
        紧固工具与托架至少相距 {support.toFixed(3)} mm，计入两块定位块后为 {overall.toFixed(3)}{' '}
        mm。夹指各松开 {v.grip.jaw0.opened.exactGap.toFixed(1)} mm 后脱离。
      </p>
      <details>
        <summary>查看托架与工位、测线的余量</summary>
        <table className="rv-table">
          <tbody>
            {Object.entries({ ...v.checks, ...v.channels }).map(([name, check]) => (
              <tr key={name}>
                <td>
                  {names[name] ??
                    (name.startsWith('leg-') ? '取轴段 ' + (Number(name.slice(4)) + 1) : name)}
                </td>
                <td>{check.lower.toFixed(4)} mm</td>
              </tr>
            ))}
          </tbody>
        </table>
        <small>按全程外包络扣除适用位移界。复验摘要 {r.receipt.slice(0, 12)}</small>
      </details>
    </>
  )
}
const names: Record<string, string> = {
  base: '基座',
  carrier: '安装件',
  seat: '座体',
  head: '检测头',
  shaft: '轴',
  driver0: '紧固工具 A',
  driver1: '紧固工具 B',
  shank0: '紧固轴 A',
  shank1: '紧固轴 B',
  neighbor: '邻件',
  guide: '导向',
  pin: '销',
  retracted: '退销位',
}

function Sizing({ p, focus }: { p: Spec; focus: number }) {
  const items = blockers(p)
  return (
    <>
      {items.length > 0 && (
        <div role="status">
          {items.map((msg, i) => (
            <p key={i} className={p.issues[i] === 'authority' ? '' : 'pr-warn'}>
              {msg}
            </p>
          ))}
        </div>
      )}
      <div className="sd-focus">
        {p.issues.includes('stem') || p.width < p.spacing + 4 ? (
          '定位块无法完整落在托翼上，接触面积待核。'
        ) : focus === 0 ? (
          <>
            每块托底 {p.bearing} mm² · 沿 Y 单侧余边 {p.edge} mm
            <br />
            保留 0.5 mm 余边并计偏差，总宽至少 {p.minWidth} mm。
          </>
        ) : (
          <>
            顶面 Z 50 定高，夹指沿 ±Y 各张开 3 mm。
            <br />
            抓柄与靠块之间每侧保留 {p.stem} mm。
          </>
        )}
      </div>
      <table className="rv-table" aria-label="空间占用">
        <thead>
          <tr>
            <th>空间 · mm</th>
            <th>需要</th>
            <th>许可上界</th>
          </tr>
        </thead>
        <tbody>
          {[
            ['落座 X', p.seat, p.limit],
            ['退出 X', p.withdrawn, p.limit],
            ['两侧 ±Y', p.side, +p.inputs.side],
            ['顶部 Z', p.top, +p.inputs.top],
          ].map(([name, value, limit]) => (
            <tr key={name}>
              <td>{name}</td>
              <td className={value > limit ? 'sd-bad' : ''}>{value}</td>
              <td>{limit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        底部需留至 Z {p.bottom} mm。托架体积 {p.volume} mm³，沿 +X 退出后
        {p.reserve >= 0 ? '余 ' + p.reserve : '超出 ' + Math.abs(p.reserve)} mm。
      </p>
    </>
  )
}

export default function Saddle({ session, brand, practice, back }: Props) {
  const [inputs, set] = useState<Inputs>(defaults)
  const [p, show] = useState<Spec>()
  const [r, deliver] = useState<Trial>()
  const [compare, overlay] = useState(false)
  const [t, move] = useState(11)
  const [focus, select] = useState(0)
  const [agree, confirm] = useState(false)
  const [busy, wait] = useState(false)
  const [pending, loading] = useState(true)
  const [message, warn] = useState('')
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  const url = practice ? '/api/practice/saddle' : '/api/projects/support/incoming/joint/saddle'
  const parent = session.report.plan
  const layers = useMemo(
    () => (p ? assembly(session, p, r, t, compare) : undefined),
    [p, session, r, t, compare]
  )
  function update(delta: Partial<Inputs>) {
    if (busy) return
    warn('')
    confirm(false)
    loading(true)
    set((old) => ({ ...old, ...delta }))
  }
  useEffect(() => {
    const ctrl = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const data = await request(url, { source: session.source, design: inputs }, ctrl.signal)
        if (!ctrl.signal.aborted) show(data)
      } catch (e) {
        if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '请核对输入')
      } finally {
        if (!ctrl.signal.aborted) loading(false)
      }
    }, 140)
    return () => {
      ctrl.abort()
      window.clearTimeout(timer)
    }
  }, [inputs, session.source, url])
  useEffect(() => () => active.current?.abort(), [])
  async function submit() {
    if (active.current || pending || !p || !agree || p.issues.length || message) return
    const ctrl = new AbortController()
    active.current = ctrl
    wait(true)
    try {
      const result = await request(
        url,
        {
          source: session.source,
          design: inputs,
          run: { confirmed: true, grip: true, trial: true, preview: p.preview },
        },
        ctrl.signal
      )
      if (ctrl.signal.aborted) return
      if (result.plan?.preview !== p.preview || result.state !== 'conditional' || !result.archive)
        throw Error('核查条件不一致，请重试')
      deliver(result)
      move(11)
      overlay(false)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '复验未完成')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait(false)
        confirm(false)
      }
    }
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait(false)
    confirm(false)
    warn('已停止等待，原案保留。后台可能仍在复验。')
  }
  function field(key: keyof Inputs, label: string, hint?: string) {
    return (
      <label>
        {label}
        <input
          aria-label={label}
          type="text"
          maxLength={key === 'owner' ? 64 : 8}
          inputMode={key === 'owner' ? 'text' : 'decimal'}
          value={inputs[key]}
          placeholder={hint}
          onChange={(e) => update({ [key]: e.target.value })}
        />
      </label>
    )
  }
  const revised = p && (p.initial.spacing !== p.spacing || p.initial.land !== p.land)
  return (
    <div className="pr-shell at-shell pf-shell lc-shell rv-shell sd-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>可拆托架</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'} · 双点定位 {session.report.receipt.slice(0, 8)}
        </span>
        <div className="pr-actions">
          <button onClick={back}>
            <ArrowLeft size={15} />
            返回变更
          </button>
        </div>
      </header>
      <div className="pr-body">
        <LocatorView
          initial={session.initial}
          plan={parent}
          result={session.report}
          rig={
            p && layers
              ? {
                  layers,
                  blocked: p.issues.some((k) => k !== 'authority'),
                  draw: (pose) => <Labels pose={pose} p={p} select={select} focus={focus} />,
                  strip: <Motion t={t} move={move} p={p} />,
                }
              : undefined
          }
        />
        <aside className="pr-panel" aria-label="托架与夹持">
          <div ref={panel} className="pr-scroll">
            <fieldset disabled={busy}>
              <div className="pr-row">
                <h2>{r ? '托架几何已复验' : '顶部夹持'}</h2>
                <small>
                  {r ? '试装副本' : pending ? '更新中' : message ? '保留上次预览' : '尺寸预览'}
                </small>
              </div>
              {r ? (
                <Results trial={r} session={session} />
              ) : (
                <p>
                  定位块固接在同一托翼上。夹指夹住中间抓柄，顶部止挡定高。
                  {p && (
                    <>
                      若背面加 3 mm 压板，需到 X {p.rear} mm，
                      {p.rear > p.limit ? '超出许可。' : '仍需另核连接。'}
                    </>
                  )}
                </p>
              )}
              <p>
                台肩 {parent.land} mm · 间距 {parent.spacing} mm
                {session.control.lockSpacing ? '（锁定）' : ''} · {parent.setup.authority}
              </p>
              {revised && (
                <div className="sd-history">
                  <label className="rv-check">
                    <input
                      type="checkbox"
                      checked={compare}
                      onChange={(e) => overlay(e.target.checked)}
                    />
                    叠加初版推算轮廓
                  </label>
                  <p>
                    间距 {p.initial.spacing} → {p.spacing} mm，台肩 {p.initial.land} → {p.land}{' '}
                    mm。初版按整毫米选宽 {p.initial.nominalWidth}，沿用时边距 {p.initial.remaining} mm，
                    {p.initial.remaining < 0.5 ? '需加宽。' : '仍需复核。'}
                  </p>
                </div>
              )}
              {!r && (
                <>
                  <div className="sd-grid">
                    {field('width', '托翼总宽 mm', '建议 ' + (p?.suggested ?? '自动'))}
                    {field('depth', '沿 X 厚度 mm')}
                  </div>
                  <div className="pr-samples">
                    <button onClick={() => update({ width: '', depth: '4.5' })}>用建议尺寸</button>
                    {revised && (
                      <button onClick={() => update({ width: String(p.initial.nominalWidth) })}>
                        试用初版宽度
                      </button>
                    )}
                    <button
                      onClick={() => {
                        update({ depth: '6' })
                        move(21)
                      }}
                    >
                      试厚 6 mm
                    </button>
                  </div>
                  <div className="sd-grid">
                    {field('side', '许可 ±Y mm')}
                    {field('top', '许可 Z 上界 mm')}
                  </div>
                  {field('owner', '空间与工艺依据', practice ? '例如 工装 T21' : '责任方与版次')}
                </>
              )}
              {p && <Sizing p={p} focus={focus} />}
              <details>
                <summary>接触、约束与未证项</summary>
                <p>
                  两块预先固接，再按 {parent.setup.source} 配磨。托面 Z 22。基座与安装件原位，孔距{' '}
                  {parent.basis.pitch} mm，{parent.basis.codes.join('、')} 不变。
                  {session.control.lockLand && '台肩锁定。'}
                </p>
                <p>
                  夹指沿 Y 合拢，顶面止挡定高。夹具沿 −X 压靠基座，安装件受外部 +X
                  推力。紧固后先卸力，整套退出，由外部承托接管再松指。
                </p>
                <p>
                  深灰仅为夹指和定高块工作面占用。完整夹具本体、接管机构、固接工艺、受力、防滑、刚度、变形和重复性待证。
                </p>
              </details>
            </fieldset>
          </div>
          <div className="pr-foot">
            {message && (
              <div className="pr-warn" role="alert">
                {message}{' '}
                <button className="pr-link" onClick={() => update({})}>
                  重试
                </button>
              </div>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle className="spin" size={16} /> 复验原装配与托架
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={13} />
                  停止等待
                </button>
              </div>
            ) : r ? (
              <>
                <small>仅证明限定几何。完整夹持机构、实际承载与重复性待证。</small>
                <div className="pr-row">
                  <button
                    className="secondary"
                    onClick={() => {
                      deliver(undefined)
                      confirm(false)
                    }}
                  >
                    <Undo2 size={14} />
                    改尺寸
                  </button>
                  <button className="primary" onClick={() => download(r, 'saddle')}>
                    <Download size={16} />
                    下载托架包
                  </button>
                </div>
              </>
            ) : (
              <>
                <label className="at-agree">
                  <input
                    type="checkbox"
                    checked={agree}
                    onChange={(e) => confirm(e.target.checked)}
                    disabled={pending || !!message || !p || !!p.issues.length}
                  />
                  仅做试装副本，确认临时空间与外部夹持、压靠、接管假设。完整夹具与受力未证。
                </label>
                <button
                  className="primary"
                  onClick={() => void submit()}
                  disabled={!agree || !!message || pending || !p || !!p.issues.length}
                >
                  复验托架与动作
                </button>
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}

async function request(url: string, body: object, signal: AbortSignal) {
  const res = await fetch(url, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
    body: JSON.stringify(body),
  })
  const data = await res.json()
  if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请核对托架尺寸、许可与来源')
  return data
}
