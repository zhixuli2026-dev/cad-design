import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  Box,
  Check,
  CircleAlert,
  Download,
  FileBox,
  FileUp,
  History,
  Save,
  ScanLine,
  X,
} from 'lucide-react'
import { version } from './model'
import type { MeshData, Relation, Selection } from './model'
import { SupportView } from './SupportView'
import type { Insert } from './SupportView'
import { headName } from './BoundaryPanel'
import type { Boundary } from './BoundaryPanel'
import type { StopReport } from './StopPanel'
import {
  ReviewList,
  ReviewForm,
  ReviewDelta,
  shortDate,
  positionOf,
  get,
  checked,
  service,
} from './ReviewPanel'
import { Carrier } from './Carrier'
import { PastInspection } from './Inspection'
import { SightInfo } from './Sight'
import { TravelInfo } from './Travel'
import { PairInfo, fixedColor, identity, include, marker } from './Neighbor'
import { DeviationInfo } from './Deviation'
import type { Item, Historical, Previous } from './ReviewPanel'
import './incoming.css'

export type State = {
  revision: number
  boundary: Boundary
  instances: { 32: Insert }
  stop: StopReport | null
}
type Point = [number, number]
type Check = Relation & { point: Point }
type Leg = Relation & { start: Point; end: Point; meets: boolean; witness: Check | null }
export type Report = {
  base: number
  sha256: string
  seat: string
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
  station: {
    original: string
    stop: unknown
    points: Point[]
    adopted: boolean
    target: number | null
    shaftZ: number
  }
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

async function sha(data: ArrayBuffer) {
  if (!globalThis.crypto?.subtle) throw Error('计算原件摘要需要本机地址或 HTTPS。')
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', data)), (b) =>
    b.toString(16).padStart(2, '0')
  ).join('')
}

async function loadStep(
  file: File,
  draft: typeof origin,
  base: number,
  signal: AbortSignal
): Promise<{ report: Report; proof: string }> {
  const data = await file.arrayBuffer()
  const hash = await sha(data)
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
  return { report: record, proof: response.headers.get('X-Cad-Report') ?? '' }
}

export function Incoming({
  brand,
  state: initial,
  suffix,
}: {
  brand: ReactNode
  state: State
  suffix: string
}) {
  const [state, setState] = useState(initial)
  const [head, setHead] = useState(initial.revision)
  const [mode, setMode] = useState<'trial' | 'list' | 'save'>('trial')
  const [mount, setMount] = useState(false)
  const [opened, setOpened] = useState<Item>()
  const [neighborMesh, setNeighborMesh] = useState<MeshData>()
  const fixed = opened?.adjustment?.neighbors?.[0]
  const pair = opened?.adjustment?.pairs?.[0]
  const [previous, setPrevious] = useState<Previous>()
  const [proof, setProof] = useState('')
  const [saving, setSaving] = useState(false)
  const [working, setWorking] = useState('')
  const [archiveError, setArchiveError] = useState('')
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
  useEffect(() => {
    if (!opened) return
    const ctl = new AbortController()
    function refresh() {
      get<{ head: number }>(service, ctl.signal)
        .then((data) => {
          if (!ctl.signal.aborted) setHead((h) => Math.max(h, data.head))
        })
        .catch(() => {})
    }
    window.addEventListener('focus', refresh)
    return () => {
      ctl.abort()
      window.removeEventListener('focus', refresh)
    }
  }, [opened])
  function viewReport(result: Report) {
    const first = priority(result)
    choose(first)
    setReveal(first.startsWith('site-') && first !== 'site-shaft')
    setReport(result)
    panel.current?.scrollTo(0, 0)
  }
  function menu(mode: 'list' | 'save' | 'trial') {
    setMode(mode)
    setArchiveError('')
    panel.current?.scrollTo(0, 0)
  }
  function cancelArchive() {
    controller.current?.abort()
    controller.current = null
    setWorking('')
    setArchiveError('已取消，保留原来页面。')
  }
  async function archiveJob(label: string, request: (signal: AbortSignal) => Promise<() => void>) {
    if (working || saving || busy) return
    const ctl = new AbortController()
    controller.current = ctl
    setWorking(label)
    setArchiveError('')
    try {
      const finish = await request(ctl.signal)
      if (controller.current !== ctl || ctl.signal.aborted) return
      finish()
    } catch (e) {
      if (controller.current === ctl) setArchiveError(e instanceof Error ? e.message : '无法恢复记录。')
    } finally {
      if (controller.current === ctl) {
        controller.current = null
        setWorking('')
      }
    }
  }
  function openRecord(item: Item) {
    void archiveJob('核验原件与工位，正在复算…', async (signal) => {
      const data = await get<Historical>(service + '/' + item.ref.id, signal)
      if (
        data.item.ref.seal !== item.ref.seal ||
        data.report.base !== data.state.revision ||
        data.item.ref.id !== item.ref.id ||
        data.report.sha256 !== item.placement.sha256
      )
        throw Error('记录不符，请重新打开评估列表。')
      return () => {
        setError('')
        setNote('')
        setFile(undefined)
        setOriginal(false)
        setSelection({ slot: 'single', face: 'part' })
        setNeighborMesh(data.neighborMeshes?.[0])
        setOpened(data.item)
        setPrevious(data.comparison ?? undefined)
        setState(data.state)
        setHead(data.head)
        setDraft(positionOf(item.placement))
        setProof(item.proof)
        menu('trial')
        viewReport(data.report)
      }
    })
  }
  function editRecord(derive: boolean) {
    if (!opened || !report) return
    const item = opened
    void archiveJob('正在读取当前工位…', async (signal) => {
      const latest = await get<State>('/api/projects/support', signal)
      let original: File | undefined
      if (derive) {
        const reply = await checked(
          await fetch(service + '/' + item.ref.id + '/part.step', { signal, cache: 'no-store' })
        )
        const bytes = await reply.arrayBuffer()
        if ((await sha(bytes)) !== item.placement.sha256) throw Error('原件校验失败，未开始复查。')
        original = new File([bytes], item.issue + '.step')
      }
      return () => {
        setState(latest)
        setHead(latest.revision)
        setOpened(undefined)
        setNeighborMesh(undefined)
        setPrevious(derive ? { item, report } : undefined)
        setDraft(derive ? positionOf(item.placement) : origin)
        setFile(original)
        setReport(undefined)
        setOriginal(false)
        setProof('')
        setNote('')
        setError('')
        setSelection({ slot: 'single', face: 'part' })
        menu('trial')
      }
    })
  }
  function acceptReceipt(item: Item) {
    setOpened(item)
    setFile(undefined)
    setNote('评估已保存，工位未更改。')
    setOriginal(false)
    menu('trial')
  }
  function reset(message = '') {
    controller.current?.abort()
    controller.current = null
    setBusy(false)
    setError('')
    setOriginal(false)
    setReport(undefined)
    setProof('')
    setArchiveError('')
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
      setProof(result.proof)
      viewReport(result.report)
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
      format: opened ? 'cad-design/review-1' : 'cad-design/incoming-1',
      review: opened,
      start: opened?.parent ? previous?.item : undefined,
      ...report,
      mesh: undefined,
      placement: Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)])),
    }
    const href = URL.createObjectURL(
      new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' })
    )
    const link = document.createElement('a')
    link.href = href
    link.download =
      'STEP-' +
      version(report.base) +
      '-' +
      report.sha256.slice(0, 12) +
      '-' +
      (opened?.ref.id ?? report.basis).slice(0, 8) +
      '.json'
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
  if (mount && opened && report)
    return (
      <Carrier
        brand={brand}
        item={opened}
        state={state}
        report={report}
        neighbor={neighborMesh}
        head={head}
        back={() => setMount(false)}
      />
    )
  return (
    <div
      className="shell seats incoming"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !event.nativeEvent.isComposing) {
          if (saving) return
          if (working) cancelArchive()
          else if (mode !== 'trial') menu('trial')
          else if (busy) reset('已取消，本次结果不再显示。')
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
                  bounds: include(report.bounds, fixed?.bounds),
                  layers:
                    fixed && neighborMesh
                      ? {
                          local: false,
                          chunks: [
                            { mesh: report.mesh, color: risky ? 0xeb7451 : 0x248c9c },
                            { mesh: neighborMesh, color: fixedColor },
                          ],
                          outlines: reveal ? [report.mesh] : [],
                          probe: marker(pair),
                        }
                      : undefined,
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
                {fixed && <span className="nb-caption">金色固定 · {fixed.item.title}</span>}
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
          {working ? (
            <div className="incoming-inline review-nav">
              <span role="status">{working}</span>
              <button className="secondary" onClick={cancelArchive}>
                取消读取
              </button>
            </div>
          ) : (
            <>
              {mode !== 'save' && (
                <div className="incoming-inline review-nav">
                  {mode === 'list' ? (
                    <button className="incoming-text" onClick={() => menu('trial')}>
                      <ArrowLeft size={15} /> 返回评估
                    </button>
                  ) : (
                    <button disabled={busy} className="incoming-text" onClick={() => menu('list')}>
                      <History size={16} />
                      评估记录
                    </button>
                  )}
                  <a
                    className="incoming-text"
                    href={'?support=1&compare=1' + suffix}
                    target="_blank"
                    rel="noopener"
                  >
                    改版比对
                  </a>
                  {mode === 'trial' &&
                    (opened ? (
                      <button className="incoming-text" onClick={() => editRecord(false)}>
                        新试放
                      </button>
                    ) : report && file && proof ? (
                      <button className="secondary" onClick={() => menu('save')}>
                        <Save size={14} />
                        {previous ? '另存评估' : '保存评估'}
                      </button>
                    ) : (
                      <small>{file ? '未保存' : '本项目 · Ø32'}</small>
                    ))}
                </div>
              )}
              {archiveError && <p role="alert">{archiveError}</p>}
              {mode === 'list' ? (
                <ReviewList onOpen={openRecord} />
              ) : mode === 'save' && report && file ? (
                <ReviewForm
                  file={file}
                  report={report}
                  proof={proof}
                  draft={draft}
                  previous={previous}
                  onSaved={acceptReceipt}
                  onDismiss={() => menu('trial')}
                  busy={saving}
                  setBusy={setSaving}
                />
              ) : (
                <>
                  {opened && (
                    <div className="review-saved">
                      <h2>
                        <FileBox size={17} />
                        {opened.title}
                      </h2>
                      <p>
                        {opened.source} · {opened.issue} · {shortDate(opened)}
                      </p>
                      {(opened.adjustment?.sight || opened.adjustment?.inspection) && (
                        <button className="primary incoming-wide" onClick={() => setMount(true)}>
                          设计安装件
                        </button>
                      )}
                      {opened.adjustment?.sight && opened.adjustment.request.sight && (
                        <details className="dv-past ms-past">
                          <summary>测量功能 · {opened.adjustment.request.sight.source}</summary>
                          <SightInfo
                            value={opened.adjustment.sight}
                            spec={opened.adjustment.request.sight}
                          />
                        </details>
                      )}
                      {opened.adjustment?.inspection && opened.adjustment.request.inspection && (
                        <PastInspection
                          spec={opened.adjustment.request.inspection}
                          saved={opened.adjustment.inspection}
                        />
                      )}
                      {opened.adjustment &&
                        !opened.adjustment.inspection &&
                        !opened.adjustment.sight && <p>该评估未核查测量功能。</p>}
                      {opened.adjustment?.travel && opened.adjustment.request.travel && (
                        <details className="dv-past tr-past">
                          <summary>
                            现场直移 · {opened.adjustment.request.direction} {opened.adjustment.offset}{' '}
                            mm · {opened.adjustment.request.travel.source}
                          </summary>
                          <TravelInfo
                            trip={opened.adjustment.travel}
                            spec={opened.adjustment.request.travel}
                            terminal={true}
                          />
                        </details>
                      )}
                      {opened.adjustment && !opened.adjustment.travel && (
                        <p>该评估未核查现场直移和预置装入路径。</p>
                      )}
                      {opened.adjustment?.deviation && opened.adjustment.request.deviation && (
                        <details className="dv-past">
                          <summary>安装偏差 · {opened.adjustment.request.deviation.source}</summary>
                          <DeviationInfo
                            result={opened.adjustment.deviation}
                            spec={opened.adjustment.request.deviation}
                          />
                          <p>图中为原公称安装点。现版单件复查未带入安装偏差。</p>
                        </details>
                      )}
                      {fixed && pair && (
                        <details className="nb-past">
                          <summary>固定邻件 · {fixed.item.title}</summary>
                          {identity(fixed.item)}
                          <PairInfo pair={pair} required={fixed.clearance} />
                          <p>
                            {opened.adjustment?.request.neighbors?.[0].source} · 邻件取轴最小净空{' '}
                            {Number(fixed.minimum.toFixed(7))} mm
                          </p>
                          <p>现版复查仅试放新件。请在避让时重新确认固定邻件。</p>
                        </details>
                      )}
                      {opened.adjustment && (
                        <details className="adj-past">
                          <summary>
                            避让依据 · {opened.adjustment.request.direction} 移动{' '}
                            {opened.adjustment.offset} mm
                          </summary>
                          <p>
                            取轴目标 ≥ {opened.adjustment.target} mm · {opened.adjustment.request.source}
                          </p>
                          <p>
                            可调上限 {opened.adjustment.request.limit} mm · 搜索步距{' '}
                            {opened.adjustment.request.step} mm · {opened.adjustment.request.permission}
                          </p>
                          <p>
                            {opened.adjustment.recommended === opened.adjustment.selected
                              ? '选择推荐位置'
                              : '工程师另选位置'}{' '}
                            · 原试算最小净空 {opened.adjustment.minimum.toFixed(7)}{' '}
                            mm。须核对测量功能与实际安装。
                          </p>
                          <code>{opened.adjustment.receipt}</code>
                        </details>
                      )}
                      <p className={state.revision !== head ? 'incoming-alert' : ''}>
                        {state.revision !== head
                          ? '历史评估 · 按 ' +
                            version(state.revision) +
                            ' 复现，工位已到 ' +
                            version(head)
                          : '已按 ' + version(state.revision) + ' 复算核对'}{' '}
                        · 未采用
                      </p>
                      <div className="incoming-inline">
                        <button className="primary" onClick={() => editRecord(true)}>
                          在现版复查
                        </button>
                        <a
                          href={service + '/' + opened.ref.id + '/part.step'}
                          className="incoming-text"
                          download
                        >
                          下载原件
                        </a>
                      </div>
                      {note && <p role="status">{note}</p>}
                    </div>
                  )}
                  {previous && !opened && !report && (
                    <div className="review-from">
                      <div className="incoming-inline">
                        <b>对照「{previous.item.title}」</b>
                        <button className="incoming-text" onClick={() => setPrevious(undefined)}>
                          结束对照
                        </button>
                      </div>
                      <p>
                        起点 {version(previous.report.base)} · 当前 {version(state.revision)}
                        。换文件后请先核对局部基准，再决定是否沿用位姿。
                      </p>
                    </div>
                  )}
                  {!opened && (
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
                          <button
                            className="primary incoming-wide"
                            onClick={() => input.current?.click()}
                          >
                            <FileUp size={16} />
                            选择 STEP
                          </button>
                          <p>.step / .stp · 单实体 · 最大 2 MiB</p>
                        </>
                      ) : (
                        !report && (
                          <p>{Math.ceil(file.size / 1024)} KiB · 确认坐标后发送到当前工作台服务</p>
                        )
                      )}
                      {error && <p role="alert">{error}</p>}
                      {note && <p role="status">{note}</p>}
                    </div>
                  )}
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
                        {previous && (
                          <button
                            className="secondary"
                            type="button"
                            disabled={busy}
                            onClick={() => setDraft(positionOf(previous.item.placement))}
                          >
                            沿用记录位姿
                          </button>
                        )}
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
                          {!opened && (
                            <button
                              className="incoming-text"
                              onClick={() => reset('修改后请重新检查。')}
                            >
                              修改位姿
                            </button>
                          )}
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
                            总装范围 {position(report.bounds.slice(0, 3))} 至{' '}
                            {position(report.bounds.slice(3))}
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
                      {previous && (
                        <ReviewDelta
                          previous={previous}
                          report={report}
                          draft={draft}
                          onOpen={() => openRecord(previous.item)}
                        />
                      )}
                      {['整段扫掠', '安装关系', '离散点'].map((group) => (
                        <section key={group}>
                          <h3>
                            {group}
                            <small>
                              {group === '整段扫掠'
                                ? '扫掠体与外来件'
                                : group === '安装关系'
                                  ? '评估工位与外来件'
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
                </>
              )}
            </>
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
          工位只读 <i />
          mm
        </span>
      </footer>
    </div>
  )
}
