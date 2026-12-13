import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, Box, Check, CircleAlert, Download, FileBox, FileUp, ScanLine, X } from 'lucide-react'
import { version } from './model'
import type { MeshData, Relation, Selection } from './model'
import { SupportView } from './SupportView'
import type { Insert } from './SupportView'
import { headName } from './BoundaryPanel'
import type { Boundary } from './BoundaryPanel'
import type { StopReport } from './StopPanel'
import './incoming.css'

type State = { revision: number; boundary: Boundary; instances: { 32: Insert }; stop: StopReport | null }
type Point = [number, number]
type Check = Relation & { point: Point }
type Leg = Relation & { start: Point; end: Point; meets: boolean; witness: Check | null }
type Report = {
  base: number
  sha256: string
  basis: string
  unit: string
  bytes: number
  solids: number
  faces: number
  volume: number
  bounds: number[]
  localBounds: number[]
  size: number[]
  matrix: number[]
  mesh: MeshData
  installed: Record<string, Relation>
  samples: Check[]
  segments: Leg[]
  station: { points: Point[]; adopted: boolean; target: number | null; shaftZ: number }
}
const origin = { x: '0', y: '0', z: '0', rx: '0', ry: '0', rz: '0' }
const h01 = { ...origin, x: '25', z: '60', rz: '90' }
const axes = ['x', 'y', 'z'] as const
const rotations = ['rx', 'ry', 'rz'] as const
const bodies: Record<string, string> = {
  seat: 'Ø32 支承座',
  base: '基座',
  shaft: '轴件落座',
  guide: '止挡导向座',
  pin: '销·定位',
  retracted: '销·退回',
}
const names = { separate: '分离', contact: '接触', interference: '干涉' }
const fmt = (n: number) => String(Number(n.toFixed(6)))
const value = (r: Relation) =>
  r.status === 'interference' ? fmt(r.volume) + ' mm³' : fmt(r.gap) + ' mm'
const label = (p: Point) => 'Y ' + fmt(p[0]) + ' · Z +' + fmt(p[1])
const position = (p: number[]) => p.map(fmt).join('，')
function priority(data: Report) {
  const blocked = Object.entries(data.installed).find(([, v]) => v.status === 'interference')
  if (blocked) return 'site-' + blocked[0]
  const segment = data.segments.findIndex((s) => s.status === 'interference')
  if (segment >= 0) return 'leg-' + segment
  const contact = Object.entries(data.installed).find(([, v]) => v.status === 'contact')
  if (contact) return 'site-' + contact[0]
  const gaps = data.segments.map((s) => s.gap)
  return 'leg-' + gaps.indexOf(Math.min(...gaps))
}

function results(report: Report) {
  const items = [
    ...Object.entries(report.installed).map(([k, v]) => ({
      id: 'site-' + k,
      name: bodies[k],
      row: v,
      pose: [0, 0] as Point,
      released: k === 'retracted',
      section: '安装关系',
    })),
    ...report.samples.map((s, i) => ({
      id: 'point-' + i,
      name: label(s.point),
      row: s,
      pose: s.point,
      released: true,
      section: '离散点',
    })),
    ...report.segments.map((s, i) => ({
      id: 'leg-' + i,
      name: '第 ' + (i + 1) + ' 段',
      row: s,
      pose: s.witness?.point ?? s.start,
      released: true,
      section: '整段扫掠',
    })),
  ]
  return items
}

async function loadStep(
  file: File,
  draft: typeof origin,
  base: number,
  signal: AbortSignal
): Promise<Report> {
  if (!globalThis.crypto?.subtle) throw Error('计算原件摘要需要本机地址或 HTTPS。')
  const data = await file.arrayBuffer()
  const hash = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', data)), (b) =>
    b.toString(16).padStart(2, '0')
  ).join('')
  const placement = {
    base,
    sha256: hash,
    ...Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)])),
  }
  const response = await fetch('/api/projects/support/incoming', {
    method: 'POST',
    cache: 'no-store',
    signal,
    body: data,
    headers: {
      'Content-Type': 'application/octet-stream',
      'X-Cad-Intent': 'local-workbench',
      'X-Cad-Placement': JSON.stringify(placement),
    },
  })
  const record = await response.json()
  if (!response.ok) throw Error(record.detail || '复核未完成，请检查文件和工位版本。')
  if (record.base !== base || record.sha256 !== hash) throw Error('工位或原件已改变，请重新检查。')
  return record
}

export function Incoming({ brand, state, suffix }: { brand: ReactNode; state: State; suffix: string }) {
  const [file, setFile] = useState<File>()
  const [draft, setDraft] = useState(origin)
  const [report, setReport] = useState<Report>()
  const [choice, choose] = useState('')
  const [original, setOriginal] = useState(false)
  const [reveal, setReveal] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const [cpu, setCpu] = useState(false)
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const input = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLElement>(null)
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])
  function reset(message = '') {
    controller.current?.abort()
    controller.current = null
    setBusy(false)
    setError('')
    setOriginal(false)
    setReport(undefined)
    setSelection({ slot: 'single', face: 'part' })
    setNote(message)
  }
  function selectFile(next: File) {
    reset()
    setDraft(origin)
    setFile(undefined)
    if (!/\.(step|stp)$/i.test(next.name) || !next.size || next.size > 2 * 1024 * 1024) {
      setError('请选择非空 .step 或 .stp 文件，限 2 MiB。')
      return
    }
    setFile(next)
  }
  async function run() {
    if (!file || busy) return
    reset()
    const ctl = new AbortController()
    controller.current = ctl
    setBusy(true)
    try {
      const result = await loadStep(file, draft, state.revision, ctl.signal)
      if (controller.current !== ctl || ctl.signal.aborted) return
      const first = priority(result)
      choose(first)
      setReveal(first.startsWith('site-') && first !== 'site-shaft')
      setReport(result)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (controller.current === ctl)
        setError(e instanceof Error ? e.message : '没有取得可用结果，请重试。')
    } finally {
      if (controller.current === ctl) {
        setBusy(false)
        controller.current = null
      }
    }
  }
  function exportReport() {
    if (!report) return
    const data = {
      format: 'cad-design/incoming-1',
      ...report,
      mesh: undefined,
      placement: Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)])),
    }
    const href = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' })
    )
    const link = document.createElement('a')
    link.href = href
    link.download = 'STEP-' + version(report.base) + '-' + report.sha256.slice(0, 12) + '.json'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(href), 10000)
  }
  const items = report ? results(report) : []
  const current = items.find((i) => i.id === choice)
  const active = !original && report && current
  const leg = active && choice.startsWith('leg-') ? report.segments[Number(choice.slice(4))] : null
  const risky = !!current && current.row.status !== 'separate' && !(leg && !leg.witness)
  const pose = active ? current.pose : undefined
  const originalName = headName(state.boundary)
  const part = state.instances[32]
  const status =
    report &&
    (Object.values(report.installed).some((c) => c.status === 'interference')
      ? '安装干涉'
      : report.segments.some((s) => s.status === 'interference')
        ? '取轴干涉'
        : items.some((c) => c.row.status === 'contact')
          ? '存在接触'
          : report.segments.some((s) => !s.meets)
            ? '低于目标净空'
            : '公称分离')
  return (
    <div
      className="shell seats incoming"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
          if (busy) reset('已取消，本次结果不再显示。')
          else if (report) setOriginal(true)
        }
      }}
    >
      <header>
        {brand}
        <span className="divide brand-divider" />
        <a className="seat-back" href={'?support=1' + suffix}>
          <ArrowLeft size={16} />
          返回工位
        </a>
        <b>STEP 评估</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          {report && (
            <button className="secondary" onClick={exportReport}>
              <Download size={15} />
              导出复核记录
            </button>
          )}
          {!report && <span>只读 · Ø32</span>}
        </div>
      </header>
      <main className="incoming-main">
        <SupportView
          part={part}
          boundary={state.boundary}
          selection={selection}
          onSelect={setSelection}
          onCpu={setCpu}
          installed
          onToggle={() => {}}
          sample={0}
          obstacle={false}
          incoming={
            active
              ? {
                  mesh: report.mesh,
                  bounds: report.bounds,
                  hardware: state.stop,
                  released: current.released,
                  conflict: risky ? choice : '',
                  reveal,
                }
              : undefined
          }
          stop={
            !active && state.stop
              ? { r: state.stop, dy: 0, dz: 0, slide: 0, risk: false, label: '定位' }
              : undefined
          }
          motion={
            active && current.section !== '安装关系'
              ? { points: report.station.points, position: current.pose, blocked: risky }
              : undefined
          }
        >
          <div className="incoming-view" aria-live="polite">
            {active && pose ? (
              <>
                <strong>
                  {current.section} · {current.name}
                </strong>
                <span>
                  {leg && !leg.witness ? '未复现，显示段首' : '轴件位移 ' + label(pose) + ' mm'}
                </span>
                {reveal && <span>紫色虚线 · 外来件全部棱边</span>}
                {leg?.witness && (
                  <span>
                    复现点 · {names[leg.witness.status]} {value(leg.witness)}
                  </span>
                )}
                {!leg && (
                  <span>
                    {names[current.row.status]} · {value(current.row)}
                  </span>
                )}
              </>
            ) : (
              <>
                <strong>原工位 · {version(state.revision)}</strong>
                <span>Ø32 支承座 · {originalName}</span>
              </>
            )}
          </div>
          {report && (
            <div className="incoming-toggle" role="group" aria-label="边界对照">
              <button aria-pressed={original} onClick={() => setOriginal(true)}>
                原工位
              </button>
              <button aria-pressed={!original} onClick={() => setOriginal(false)}>
                外来件
              </button>
              {active && (
                <button aria-pressed={reveal} onClick={() => setReveal(!reveal)}>
                  透显棱边
                </button>
              )}
            </div>
          )}
        </SupportView>
        <aside ref={panel} aria-label="外来件复核">
          <div className="incoming-file">
            <div className="incoming-inline">
              <h2>
                <FileBox size={17} />
                {file ? file.name : '替换检测头试查'}
              </h2>
              {file && (
                <button className="incoming-text" onClick={() => input.current?.click()}>
                  换文件
                </button>
              )}
            </div>
            <input
              ref={input}
              type="file"
              hidden
              accept=".step,.stp"
              aria-label="外来 STEP"
              onChange={(e) => {
                const candidate = e.currentTarget.files?.[0]
                if (candidate) selectFile(candidate)
                e.currentTarget.value = ''
              }}
            />
            {!file ? (
              <>
                <p>选择一件受信的毫米制实体，按总装坐标试放。原检测头、工位和任务保持不变。</p>
                <button className="primary incoming-wide" onClick={() => input.current?.click()}>
                  <FileUp size={16} />
                  选择 STEP
                </button>
                <p>.step / .stp · 单实体 · 最大 2 MiB</p>
              </>
            ) : (
              !report && <p>{Math.ceil(file.size / 1024)} KiB · 确认坐标后发送到当前工作台服务</p>
            )}
            {error && <p role="alert">{error}</p>}
            {note && <p role="status">{note}</p>}
          </div>
          {!report && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                void run()
              }}
            >
              <h3>
                <Box size={16} />
                零件到总装
              </h3>
              <div className="incoming-presets">
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => setDraft(origin)}
                >
                  共用总装坐标
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => setDraft(h01)}
                >
                  套用 H01 位姿
                </button>
              </div>
              {[axes, rotations].map((group, i) => (
                <fieldset key={i} disabled={busy}>
                  <legend>{i ? '绕总装轴旋转 · °' : '原点位置 · mm'}</legend>
                  <div>
                    {group.map((axis, index) => (
                      <label key={axis}>
                        <span>
                          {i ? 'R' : ''}
                          {axes[index].toUpperCase()}
                        </span>
                        <input
                          aria-label={(i ? '绕' : '平移') + axes[index].toUpperCase()}
                          type="number"
                          required
                          step="any"
                          min={i ? -360 : -1000}
                          max={i ? 360 : 1000}
                          value={draft[axis]}
                          onChange={(e) => {
                            setError('')
                            setDraft({ ...draft, [axis]: e.currentTarget.value })
                          }}
                        />
                      </label>
                    ))}
                  </div>
                </fieldset>
              ))}
              <p>先按 X、Y、Z 固定轴顺序旋转，再平移。安装基准由工程师确认。</p>
              {busy ? (
                <div className="incoming-inline">
                  <span role="status">正在复核实体与扫掠…</span>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => reset('已取消，本次结果不再显示。')}
                  >
                    <X size={15} />
                    取消复核
                  </button>
                </div>
              ) : (
                <button className="primary incoming-wide" disabled={!file} type="submit">
                  <ScanLine size={16} />
                  检查装卸
                </button>
              )}
            </form>
          )}
          {report && (
            <>
              <div className="incoming-meta">
                <div className="incoming-inline">
                  <b>
                    {report.solids} 个实体 · {report.size.map(fmt).join(' × ')} mm
                  </b>
                  <button className="incoming-text" onClick={() => reset('修改后请重新检查。')}>
                    修改位姿
                  </button>
                </div>
                <p>
                  原点 ({axes.map((k) => draft[k]).join('，')}) mm · 旋转 (
                  {rotations.map((k) => draft[k]).join('，')})°
                </p>
                <details>
                  <summary>核对原件与变换矩阵</summary>
                  <p>
                    STEP · {report.unit} · {report.bytes} 字节 · {report.faces} 面
                  </p>
                  <p>体积 {fmt(report.volume)} mm³</p>
                  <p>原件 SHA-256</p>
                  <code>{report.sha256}</code>
                  <p>
                    零件范围 {position(report.localBounds.slice(0, 3))} 至{' '}
                    {position(report.localBounds.slice(3))}
                  </p>
                  <p>
                    总装范围 {position(report.bounds.slice(0, 3))} 至 {position(report.bounds.slice(3))}
                  </p>
                  <p>零件 → 总装 · 旋转与平移</p>
                  <div className="incoming-matrix">
                    {report.matrix.map((v, i) => (
                      <span key={i}>{fmt(v)}</span>
                    ))}
                  </div>
                </details>
              </div>
              <div className="incoming-summary">
                <h3 className={status === '公称分离' ? 'incoming-ok' : 'incoming-alert'}>
                  {status === '公称分离' ? <Check size={16} /> : <CircleAlert size={16} />}
                  {status}
                </h3>
                <p>
                  {report.station.adopted
                    ? '沿用已采用的取轴路径，目标净空 ' + report.station.target + ' mm。'
                    : '尚无已采用路径，按 +Z 直升 64 mm 试查。'}
                  {report.samples.every((r) => r.status === 'separate') && (
                    <span>{report.samples.length} 个离散点均分离。</span>
                  )}
                </p>
                <p>新件定位基准待确认，原尺寸链结论不随件沿用。</p>
              </div>
              {['整段扫掠', '安装关系', '离散点'].map((group) => (
                <section key={group}>
                  <h3>
                    {group}
                    <small>
                      {group === '整段扫掠'
                        ? '扫掠体与外来件'
                        : group === '安装关系'
                          ? '当前工位与外来件'
                          : '轴件位移 · mm'}
                    </small>
                  </h3>
                  {items
                    .filter((i) => i.section === group)
                    .map((item) => {
                      const seg = 'meets' in item.row ? (item.row as Leg) : undefined
                      return (
                        <button
                          className="incoming-row"
                          key={item.id}
                          aria-pressed={!!active && item.id === choice}
                          onClick={() => {
                            choose(item.id)
                            if (
                              item.section === '安装关系' &&
                              item.row.status !== 'separate' &&
                              item.id !== 'site-shaft'
                            )
                              setReveal(true)
                            setOriginal(false)
                          }}
                        >
                          <span>{item.name}</span>
                          <span
                            className={
                              item.row.status !== 'separate' || seg?.meets === false
                                ? 'incoming-alert'
                                : ''
                            }
                          >
                            {seg && !seg.meets && seg.status === 'separate'
                              ? '净空不足'
                              : names[item.row.status]}
                          </span>
                          <span>{value(item.row)}</span>
                          {seg && (
                            <small>
                              {label(seg.start)} → {label(seg.end)} mm
                            </small>
                          )}
                        </button>
                      )
                    })}
                </section>
              ))}
              <p className="incoming-note">
                分离显示最小间隙，干涉显示交叠体积。扫掠覆盖轴件公称平移，未计算夹爪、工艺公差或安装强度。
              </p>
            </>
          )}
          {!report && (
            <div className="incoming-note">
              仅复核外来件与 Ø32 工位。新件不得套用原折边尺寸链，试查不会生成工程修订。
            </div>
          )}
        </aside>
      </main>
      <footer>
        <span className="foot-left">
          <span className="dot" />
          {cpu ? 'CPU 显示' : 'WebGL 2'}
          <i />
          总装坐标系
        </span>
        <span className="foot-hint">
          拖动旋转 <i /> Shift + 拖动平移 <i /> 滚轮缩放
        </span>
        <span className="foot-right">
          只读评估 <i />
          mm
        </span>
      </footer>
    </div>
  )
}
