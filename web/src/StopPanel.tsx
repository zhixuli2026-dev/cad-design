import { useState } from 'react'
import { Axis3D } from 'lucide-react'
import type { MeshData, Relation, XYZ } from './model'
import type { Route } from './RoutePanel'
import './stop.css'

export type StopSpec = { diameter: number; foot: number; stroke: number }
type Part = 'guide' | 'pin'
type Sweep = { gap: number; pin: Relation; guide: Relation; ok: boolean }
export type StopReport = {
  basis: string
  spec: StopSpec
  ok: boolean
  issues: string[]
  target: number
  recommended: number
  parts: Record<Part, { translation: XYZ; definition: string; volume: number }>
  meshes: Record<Part, MeshData>
  mount: {
    base: Relation
    others: Record<string, Relation>
    ok: boolean
    overlap: number
    edge: number
    boltY: number
    seatGap: number
  }
  release: { end: Relation; exposed: number; others: Record<string, Relation> }
  fixed: Sweep[]
  legs: Sweep[]
  axis: number
  contactY: number
  locator: { low: number; high: number }
  axialMinimum: number
}
type StopTrial = { result: StopReport; proof: string; base: number }
const steps = ['定位', '退销', '首抬', '让位', '上提', '取出']
const back = ['复位', '落座', '回中', '下降', '横移', '移入前']
const names = { diameter: '销径', foot: '底脚前缘 Y', stroke: '退销行程' }
const limits = { diameter: [8, 16], foot: [12, 26], stroke: [-3, 12] }
type Field = keyof StopSpec
const fields = Object.keys(names) as Field[]
export const initialStop = (target = 1) => ({ diameter: 10, foot: 15, stroke: Math.ceil(target + 0.5) })
export function useStop() {
  const [trial, setTrial] = useState<StopTrial>()
  const [dirty, setDirty] = useState(false)
  const [ack, setAck] = useState(false)
  const [step, setStep] = useState(0)
  const [fixed, setFixed] = useState(false)
  const [reverse, setReverse] = useState(false)
  const [generation, setGeneration] = useState(0)
  function change() {
    setDirty(true)
    setTrial(undefined)
    setAck(false)
    setFixed(false)
    setStep(0)
    setReverse(false)
  }
  function reset() {
    change()
    setDirty(false)
    setGeneration((n) => n + 1)
  }
  function receive(value: StopTrial) {
    setTrial(value)
    setDirty(false)
    setAck(false)
    setStep(2)
    setReverse(false)
    setFixed(false)
  }
  return {
    trial,
    dirty,
    ack,
    setAck,
    step,
    setStep,
    fixed,
    setFixed,
    reverse,
    setReverse,
    generation,
    change,
    reset,
    receive,
  }
}
type Study = ReturnType<typeof useStop>
export function position(study: Study, r: StopReport, route: Route) {
  const { step, fixed, reverse } = study
  const [dy, dz] = route.detour.points[Math.max(0, step - 1)]
  const slide = fixed || !step ? 0 : r.spec.stroke
  const legs = fixed ? r.fixed : r.legs
  const risk = reverse
    ? step === 0
      ? r.spec.stroke < 0 && !fixed
      : step < 5 && !legs[step - 1].ok
    : step === 1
      ? slide < r.target
      : step > 1 && !legs[step - 2].ok
  const label = (reverse ? back : steps)[step]
  return { dy, dz, slide, risk, r, label }
}
export type StopPose = ReturnType<typeof position>

export function StopPanel({
  ready,
  retired,
  report,
  initial,
  study,
  busy,
  check,
  axial,
  route,
}: {
  ready: boolean
  retired: boolean
  report?: StopReport | null
  initial: StopSpec
  study: Study
  busy: boolean
  check: (data: StopSpec) => void
  axial: () => void
  route?: Route | null
}) {
  const [draft, setDraft] = useState({
    diameter: String(initial.diameter),
    foot: String(initial.foot),
    stroke: String(initial.stroke),
  })
  const [error, setError] = useState('')
  const { trial, fixed, setFixed, step, setStep, reverse, setReverse } = study
  function submit() {
    const spec = { ...initial }
    for (const key of fields) {
      const n = Number(draft[key])
      const [a, b] = limits[key]
      if (!draft[key] || !Number.isFinite(n) || n < a || n > b || Number(n.toFixed(1)) !== n) {
        setError(names[key] + '需在 ' + a + ' 至 ' + b + ' mm，步距 0.1 mm。')
        return
      }
      spec[key] = n
    }
    check(spec)
  }
  if (!ready || !route)
    return (
      <section className="stop-empty">
        <h3>
          <Axis3D size={16} /> 端面止挡
        </h3>
        <p>
          {retired ? '原止挡的条件已变，预案已停用。' : ''}止挡靠在 Ø32 轴的 +Y 端面。请先采用检测头
          B、绕让路径和端面定位尺寸链。
        </p>
        <button className="secondary" disabled={busy} onClick={axial}>
          前往尺寸链
        </button>
      </section>
    )
  const legs = report && (fixed ? report.fixed : report.legs)
  const stroke = fixed ? 0 : report?.spec.stroke
  const ok = report?.ok && !fixed
  const order = reverse ? [5, 4, 3, 2, 1, 0] : [0, 1, 2, 3, 4, 5]
  function read(i: number) {
    if (!legs) return ''
    if (reverse && i === 5) return '起点'
    if (!reverse && i === 0) return '靠紧'
    if (reverse ? i === 0 : i === 1) return stroke
    return Number(legs[reverse ? i - 1 : i - 2].gap.toFixed(3))
  }
  return (
    <>
      <section className="stop-result">
        <h3>
          <Axis3D size={16} /> 端面止挡 <small>总装 +Y · mm</small>
        </h3>
        {report && legs ? (
          <>
            <div className="seat-switch">
              <button aria-pressed={!fixed} disabled={busy} onClick={() => setFixed(false)}>
                退让方案
              </button>
              <button
                aria-pressed={fixed}
                disabled={busy}
                onClick={() => {
                  setFixed(true)
                  study.setAck(false)
                }}
              >
                固定对照
              </button>
            </div>
            <div className="ax-summary">
              <div>
                <strong className={ok ? 'route-pass' : 'out'}>
                  {fixed ? '首抬滑擦' : ok ? '几何条件满足' : '需要调整'}
                </strong>
                <span>
                  {trial ? '只查结果' : '已采用预案'} · 目标 ≥ {report.target}
                </span>
              </div>
              {fixed ? (
                <p>落座允许接触，未退销就抬轴会滑擦端面。</p>
              ) : (
                report.issues.map((s) => (
                  <p key={s} className="out">
                    {s}
                  </p>
                ))
              )}
              {!fixed && ok && (
                <p>
                  先退销 {stroke}，最小工作间隙 {Math.min(...legs.map((x) => x.gap))}。回装落座后再伸销。
                </p>
              )}
              {!fixed && report.release.end.volume > 0 && (
                <p>压入体积 {Number(report.release.end.volume.toFixed(3))} mm³</p>
              )}
            </div>
            <div className="stop-motion">
              <b>{reverse ? '回装' : '取轴'}顺序</b>
              <button
                className="head-file"
                disabled={busy}
                onClick={() => {
                  setReverse(!reverse)
                  setStep(reverse ? 0 : 5)
                }}
              >
                {reverse ? '看取轴' : '看回装'}
              </button>
            </div>
            <div className="stop-steps" aria-label="止挡动作">
              {order.map((i) => (
                <button key={i} aria-pressed={i === step} onClick={() => setStep(i)}>
                  {(reverse ? back : steps)[i]}
                  <small>{read(i)}</small>
                </button>
              ))}
            </div>
            <p className="stop-caption">
              {reverse ? '下排为各回装段最小净空和最后伸销量。' : '下排为退销行程和各取轴段最小净空。'}
            </p>
          </>
        ) : (
          <p>
            {study.dirty
              ? '尺寸已改，重新只查后可比较固定与先退销。'
              : retired
                ? '上次止挡预案已停用。请按现有条件重新核对。'
                : '由轴端 Y=36 反推止挡位置，检查固定和先退销两种做法。'}
          </p>
        )}
      </section>
      <section className="stop-form">
        <form
          id="stop-form"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
          noValidate
        >
          <div className="stop-inputs">
            {fields.map((key) => (
              <label key={key}>
                {names[key]}
                <input
                  type="number"
                  step="0.1"
                  disabled={busy}
                  value={draft[key]}
                  onChange={(e) => {
                    setDraft({ ...draft, [key]: e.target.value })
                    setError('')
                    study.change()
                  }}
                />
              </label>
            ))}
          </div>
          {error && (
            <p className="out" role="alert">
              {error}
            </p>
          )}
          <div className="route-buttons">
            <button className="secondary" disabled={busy} type="submit">
              只查止挡
            </button>
            <button
              className="secondary"
              disabled={busy}
              type="button"
              onClick={() => {
                const s = initialStop(route.clearance)
                setDraft({ diameter: '10', foot: '15', stroke: String(s.stroke) })
                setError('')
                study.change()
                check(s)
              }}
            >
              试查建议值
            </button>
          </div>
          <p>
            退销沿 +Y，填 0 查固定销。建议行程 {Math.ceil(route.clearance + 0.5)}，含 0.5
            预留并向上取整。
          </p>
        </form>
      </section>
      {report && (
        <section className="stop-mount">
          <h3>
            底脚与端面 <small>{report.mount.ok ? '已查搭接' : '检查安装'}</small>
          </h3>
          <p>
            搭接 {report.mount.overlap} · 孔净边距 {report.mount.edge} · 距两座 {report.mount.seatGap}
          </p>
          <p>
            销端 Y={report.contactY}，沿用定位偏差 {report.locator.low} 至 {report.locator.high}
            。折边极限间隙 {report.axialMinimum}。
          </p>
          {trial && ok && (
            <label className="stop-ack">
              <input
                type="checkbox"
                disabled={busy}
                checked={study.ack}
                onChange={(e) => study.setAck(e.target.checked)}
              />
              仅采用预案，紧固与驱动待确认
            </label>
          )}
          <details>
            <summary>查看接口与检查范围</summary>
            <p>
              导向座两孔 Ø4.5，X=±7，Y={report.mount.boltY}。底脚贴合 Z=30，孔净边距要求 ≥2，距两座
              ≥1。均为演练条件。
            </p>
            <p>
              销轴高 {Number(report.axis.toFixed(4))}，径向间隙 {report.release.others.guide.gap}
              ，退后伸出 {fixed ? 8 : report.release.exposed}，要求 ≥1。
            </p>
            <p>基座未开孔。只查公称平移。夹紧、复位精度、抓手及互锁待核。</p>
            <button className="head-file" disabled={busy} onClick={axial}>
              追溯端面尺寸链
            </button>
          </details>
        </section>
      )}
    </>
  )
}
