import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  ScanLine,
  Download,
  LockKeyhole,
  Check,
  Save,
  CircleAlert,
  SlidersHorizontal,
} from 'lucide-react'
import type { RecordPair } from './Compare'
import type { Report } from './Incoming'
import { checked } from './ReviewPanel'
import type { Item } from './ReviewPanel'
import { SupportView } from './SupportView'
import { version } from './model'
import type { Relation, Selection, XYZ } from './model'
import type { MeshData } from './model'
import { NeighborPicker, PairInfo, fixedColor, identity, include, marker } from './Neighbor'
import type { Contact, Guard, FixedPart, NeighborDraft } from './Neighbor'
import { DeviationFields, DeviationInfo, summary, fmt } from './Deviation'
import type { RangeResult, Deviation } from './Deviation'
import { trialBetween } from './trialBetween'
import { TravelFields, TravelInfo, transitLabel } from './Travel'
import type { Travel, Result as TravelResult } from './Travel'
import { travelProbe } from './travelProbe'
import { matches, resetGroup } from './coverage'
import type { Coverage, Result, Inspection } from './coverage'
import { InspectionFields, CoveragePanel } from './Inspection'
import { SightInfo, sightLabel, sightPoints } from './Sight'
import type { Sight, Reading } from './Sight'
import { rangeTrial } from './rangeTrial'
import './adjustment.css'

const endpoint = '/api/projects/support/incoming/adjust'
const directions = ['+X', '-X', '+Y', '-Y', '+Z', '-Z']
const hardware: Record<string, string> = {
  seat: '支承座',
  base: '基座',
  shaft: '落座轴件',
  guide: '导向座',
  pin: '定位销',
  retracted: '退回的销',
}
type Pair = [number, number]
type Measures = Omit<Report, 'mesh'>
type Row = {
  actual?: string
  id: string
  name: string
  r: Relation
  point: Pair
  static?: Relation | null
}
type Proposal = {
  readings?: Result[]
  mechanical?: boolean
  sight?: Reading
  travel?: TravelResult
  terminal?: boolean
  nominal?: boolean
  deviation?: RangeResult
  neighbors?: Contact[]
  withoutNeighbors?: boolean
  offset: number
  pose: Item['placement']
  report: Measures
  proof: string
  minimum: number
  limit: string
  issues: string[]
  eligible: boolean
  gaps: Record<string, number>
}
type Plan = {
  coverage?: Coverage
  mechanicalRecommended?: number | null
  terminalRecommended?: number | null
  nominalRecommended?: number | null
  neighbors?: FixedPart[]
  neighborMeshes?: MeshData[]
  withoutNeighbors?: number | null
  receipt: string
  target: number
  recommended: number | null
  refinement: { from: number; deficit: number; offset: number } | null
  options: Proposal[]
  request: {
    neighbors?: Guard[]
    inspection?: Inspection
    sight?: Sight
    travel?: Travel
    deviation?: Deviation
    basis: string
    direction: string
    limit: string
    step: string
    instruction: string
    source: string
    permission: string
    manual: string | null
  }
}
const mm = (n: number) => Number(n.toFixed(7)) + ' mm'
function metric(r: Relation, gap?: number) {
  if (r.status === 'interference') return '干涉 ' + r.volume + ' mm³'
  return r.status === 'contact' ? '接触' : mm(gap ?? r.gap)
}
function relationRows(report: Measures): Row[] {
  return [
    ...report.segments.map((r, i) => ({
      id: 'leg-' + i,
      name: '第 ' + (i + 1) + ' 段',
      r,
      point: r.witness?.point ?? r.start,
      static: r.witness,
    })),
    ...Object.entries(report.installed).map(([k, r]) => ({
      id: 'site-' + k,
      name: hardware[k],
      r,
      point: [0, 0] as Pair,
    })),
    ...report.samples.map((r, i) => ({ id: 'sample-' + i, name: '节点 ' + (i + 1), r, point: r.point })),
  ]
}
function obstacles(r: Proposal, fixed?: FixedPart) {
  const rows = relationRows(r.report)
  const contact = r.neighbors?.[0]
  if (fixed && contact) {
    rows.push({ id: 'neighbor-0', name: '固定邻件', r: contact, point: [0, 0] })
    const issue = relationRows(fixed.report).find((q) => q.id === fixed.issues[0])
    if (issue) rows.push({ ...issue, actual: issue.id, id: 'fixed-0', name: '邻件 · ' + issue.name })
  }
  return rows
}
function obstacle(r: Proposal, fixed?: FixedPart) {
  const id = r.issues[0] ?? r.limit
  return obstacles(r, fixed).find((q) => q.id === id)!
}
function explanation(r: Proposal, fixed?: FixedPart) {
  if (r.mechanical && r.readings)
    return (
      r.readings.filter((q) => q.status === 'pass').length +
      ' / ' +
      r.readings.length +
      ' 项可测' +
      (r.eligible ? ' · 选入分工' : '')
    )
  if (r.mechanical && r.sight) return r.eligible ? '各项通过' : sightLabel(r.sight)
  if (r.travel && r.terminal)
    return r.travel.status === 'stationary' ? '原位满足终态' : transitLabel(r.travel)
  if (r.nominal && r.deviation) return summary(r.deviation)
  const q = obstacle(r, fixed)
  if (!r.eligible) {
    return (
      q.name +
      ' · ' +
      (q.r.status === 'separate'
        ? '净空 ' +
          metric(
            q.r,
            q.actual
              ? fixed?.gaps[q.actual]
              : q.id === 'neighbor-0'
                ? r.neighbors?.[0].exactGap
                : r.gaps[q.id]
          )
        : metric(q.r))
    )
  }
  return r.offset ? (fixed ? '取轴净空 ' : '最小净空 ') + mm(r.minimum) : '原位已满足'
}
function download(plan: Plan, pair: RecordPair) {
  const data = {
    format: plan.request.inspection
      ? 'cad-design/adjustment-6'
      : plan.request.sight
        ? 'cad-design/adjustment-5'
        : plan.request.travel
          ? 'cad-design/adjustment-4'
          : plan.request.deviation
            ? 'cad-design/adjustment-3'
            : plan.neighbors
              ? 'cad-design/adjustment-2'
              : 'cad-design/adjustment-1',
    before: pair.before,
    after: pair.after,
    plan,
  }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, (k, v) => (k === 'neighborMeshes' ? undefined : v), 2) + '\n'], {
      type: 'application/json',
    })
  )
  link.download = 'adjust-' + plan.receipt.slice(0, 12) + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}
async function post(path: string, body: unknown, signal?: AbortSignal) {
  return (
    await checked(
      await fetch(endpoint + path, {
        method: 'POST',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(body),
        signal,
      })
    )
  ).json()
}
const blank = { instruction: '', source: '', direction: '', step: '', limit: '', permission: '' }
type Inputs = typeof blank
function Assignment({
  picker,
  processFields,
  ready,
  form,
  set,
  approved,
  approve,
  run,
  busy,
  cancel,
  manual,
}: {
  picker: ReactNode
  processFields: ReactNode
  ready: boolean
  form: Inputs
  set: (f: Inputs) => void
  approved: boolean
  approve: (v: boolean) => void
  run: () => void
  busy: boolean
  cancel: () => void
  manual: string
}) {
  function field(id: keyof Inputs, title: string, hint: string, numeric = false) {
    return (
      <label>
        {title}
        <input
          value={form[id]}
          placeholder={hint}
          disabled={busy}
          maxLength={numeric ? 12 : 64}
          inputMode={numeric ? 'decimal' : 'text'}
          onChange={(e) => set({ ...form, [id]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <>
      <section className="adj-fields">
        <h3>
          取轴要求 <small>公称净空下限</small>
        </h3>
        {field('instruction', '设计委托', '如 取轴至少留 1 mm')}
        {field('source', '目标来源', '如 工位任务 T01')}
      </section>
      {picker}
      <section className="adj-fields">
        <h3>
          <LockKeyhole size={15} />
          安装位置 <small>{approved ? '限本次试移' : '默认固定'}</small>
        </h3>
        <p>只调整新件安装点。轴件、座体、取轴路径、姿态和其他平移方向锁定。</p>
        <div className="adj-grid">
          <label>
            总装方向
            <select
              value={form.direction}
              disabled={busy}
              onChange={(e) => set({ ...form, direction: e.target.value })}
            >
              <option value="">锁定</option>
              {directions.map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          </label>
          {field('limit', '上限 mm', '如 2', true)}
          {field('step', '步距 mm', '如 0.5', true)}
        </div>
        {field('permission', '调整许可来源', '如 布置确认 M02')}
        <small>
          从原位逐步试到上限，最多 6 个非零位置。{manual && '另查手动位置 ' + manual + ' mm。'}
        </small>
      </section>
      {processFields}
      <section className="adj-fields">
        <label className="cmp-confirm">
          <input
            type="checkbox"
            checked={approved}
            disabled={busy || !ready || Object.values(form).some((v) => !v.trim())}
            onChange={(e) => approve(e.target.checked)}
          />
          已确认新件沿{form.direction || '所选方向'}在
          {form.limit ? ' 0 至 ' + form.limit + ' mm' : '许可范围'}内有安装调整权限
        </label>
        {busy ? (
          <button className="secondary incoming-wide" onClick={cancel}>
            取消试算
          </button>
        ) : (
          <button className="primary incoming-wide" disabled={!approved || !ready} onClick={run}>
            <ScanLine size={16} />
            生成并验证位置
          </button>
        )}
      </section>
    </>
  )
}
export function Adjustment({
  record,
  brand,
  onExit,
}: {
  record: RecordPair
  brand: ReactNode
  onExit: () => void
}) {
  const { before, after, state, result } = record
  const current = result.after
  const [cpu, setCpu] = useState(false)
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const [form, update] = useState(blank)
  const [neighbor, updateNeighbor] = useState<NeighborDraft | undefined>(() => {
    const item = after.adjustment?.neighbors?.[0].item,
      guard = after.adjustment?.request.neighbors?.[0]
    return item && guard
      ? { item, clearance: guard.clearance, source: guard.source, confirmed: false }
      : undefined
  })
  const [deviation, adjustDeviation] = useState<Deviation | undefined>(() => {
    const prev = after.adjustment?.request.deviation
    return prev ? { ...prev, confirmed: false } : undefined
  })
  const [travel, setTravel] = useState<Travel | undefined>(() => {
    const prev = after.adjustment?.request.travel
    return prev ? { ...prev, confirmed: false } : undefined
  })
  function resetTravel() {
    setTravel((prev) => (prev ? { ...prev, confirmed: false } : undefined))
  }
  const [sight, setSight] = useState<Sight | undefined>(() => {
    const prior = after.adjustment?.request.sight
    return prior ? { ...prior, confirmed: false } : undefined
  })
  const [inspection, setInspection] = useState<Inspection | undefined>(() => {
    const prev = after.adjustment?.request.inspection
    return prev ? resetGroup(prev) : undefined
  })
  const [duty, setDuty] = useState(0)
  function resetSight() {
    setInspection((prev) => (prev ? resetGroup(prev) : undefined))
    setSight((prev) => (prev ? { ...prev, confirmed: false } : undefined))
  }
  const ready =
    (!inspection || inspection.confirmed) &&
    (!sight || sight.confirmed) &&
    (!travel || travel.confirmed) &&
    (!neighbor || !!(neighbor.confirmed && neighbor.mesh && neighbor.item)) &&
    (!deviation || (deviation.confirmed && form.direction[1] === deviation.axis[1]))
  const [approved, approve] = useState(false)
  const [manual, typeOffset] = useState('')
  const [plan, setPlan] = useState<Plan>()
  const [active, select] = useState(0)
  const [key, locate] = useState('')
  const [local, focus] = useState(false)
  const [outline, reveal] = useState(true)
  const [wire, showWire] = useState(false)
  const [busy, wait] = useState(false)
  const [saving, saveBusy] = useState(false)
  const [title, name] = useState('')
  const [saved, stored] = useState<Item>()
  const [confirm, ask] = useState(false)
  const [error, fail] = useState('')
  const controller = useRef<AbortController | null>(null)
  const operation = useRef({ key: '', id: '' })
  const panel = useRef<HTMLElement>(null)
  const selected = plan?.options[active]
  const winner = plan && plan.recommended !== null ? plan.options[plan.recommended] : undefined
  const report = selected?.report ?? current
  const fixed = plan?.neighbors?.[0]
  const pair = selected?.neighbors?.[0]
  const fixedMesh = plan?.neighborMeshes?.[0] ?? neighbor?.mesh
  const single = plan?.withoutNeighbors != null ? plan.options[plan.withoutNeighbors] : undefined
  const rows = selected ? obstacles(selected, fixed) : relationRows(report)
  const worst = selected
    ? obstacle(selected, fixed)
    : (rows.find((q) => q.r.status === 'interference') ??
      rows.find((q) => q.r.status === 'contact') ??
      rows[0])
  const nominal = plan?.nominalRecommended != null ? plan.options[plan.nominalRecommended] : undefined
  const mechanical =
    plan?.mechanicalRecommended != null ? plan.options[plan.mechanicalRecommended] : undefined
  const halfway =
    plan && sight ? rangeTrial(plan.options, plan.request.manual, plan.recommended) : undefined
  const suggestion =
    !inspection && !sight && (!travel || plan?.terminalRecommended === null)
      ? trialBetween(plan)
      : undefined
  const trial =
    travel && plan && !mechanical
      ? travelProbe(plan.options, plan.request.manual, plan.recommended)
      : undefined
  const terminal = plan?.terminalRecommended != null ? plan.options[plan.terminalRecommended] : undefined
  const trip = selected?.travel?.status === 'stationary' ? undefined : selected?.travel
  const tracing = key === 'travel' && !!trip
  const range = selected?.deviation
  const inspecting = key === 'deviation' && !!range?.shift
  const activeTask = plan?.request.inspection?.tasks[duty]
  const activeSight = activeTask?.sight ?? sight
  const reading = selected?.readings?.[duty] ?? selected?.sight
  const shotIndex = key.startsWith('sight.') ? Number(key.slice(6)) : undefined
  const shot = shotIndex != null ? reading?.samples[shotIndex] : undefined
  const preview = !!shot || tracing || inspecting
  const seating = !plan && (travel?.stage === 'seated' || !!inspection || sight?.target === 'seated-od')
  const activeKey = seating || shot ? 'site-shaft' : tracing ? trip.id : inspecting ? range.id : key
  const row = rows.find((q) => q.id === activeKey) ?? worst
  const id = inspecting ? range.id! : (row.actual ?? row.id)
  const motion = !id.startsWith('site-') && !id.startsWith('neighbor-') && id !== 'permission'
  const blocked = shot
    ? false
    : tracing
      ? trip.witness.status !== 'separate'
      : inspecting
        ? !!range.witness && range.witness.status !== 'separate'
        : (row.static ?? row.r).status !== 'separate' && row.static !== null
  const base = after.placement
  const nominalPose = selected?.pose ?? base
  const delta = shot ? shot.shift : tracing ? trip.shift : inspecting ? range.shift! : [0, 0, 0]
  const pose = { x: nominalPose.x + delta[0], y: nominalPose.y + delta[1], z: nominalPose.z + delta[2] }
  const reviewPoint = inspecting ? (range.witness?.sample?.point ?? row.point) : row.point
  const shift: XYZ = [pose.x - base.x, pose.y - base.y, pose.z - base.z]
  const bounds = include(
    include(
      report.bounds.map((v, i) => v + delta[i % 3]),
      current.bounds
    ),
    fixed?.report.bounds ?? neighbor?.bounds
  )
  const moving = !!selected?.offset
  const distance = moving ? form.direction + ' ' + mm(selected.offset) : '新件原位'
  const seeThrough = local && !!fixedMesh && !!pair && wire
  const showOutline = moving && outline && !seeThrough && !preview
  const changed = plan && manual.trim() !== (plan.request.manual ?? '')
  function cancel() {
    controller.current?.abort()
    controller.current = null
    wait(false)
    fail('已取消本次试算。')
  }
  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape' && busy) cancel()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [busy])
  function inspectTravel(t: NonNullable<typeof trip>) {
    const localView = t.id === 'neighbor-0'
    locate('travel')
    focus(localView)
    showWire(localView && t.witness.status === 'interference')
  }
  function inspectShot(index?: number) {
    focus(false)
    showWire(false)
    locate(index == null ? '' : 'sight.' + index)
  }
  function choose(i: number, j = duty) {
    setDuty(j)
    select(i)
    showWire(false)
    const next = plan?.options[i]?.readings?.[j] ?? plan?.options[i]?.sight
    locate(next ? 'sight.' + next.selected : '')
    ask(false)
    stored(undefined)
    fail('')
    focus(false)
  }
  function edit() {
    setPlan(undefined)
    resetSight()
    resetTravel()
    adjustDeviation((prev) => (prev ? { ...prev, confirmed: false } : undefined))
    updateNeighbor((n) => (n ? { ...n, confirmed: false } : undefined))
    choose(0)
    approve(false)
    typeOffset('')
    panel.current?.scrollTo(0, 0)
  }
  async function run(extra = manual) {
    if (!approved || !ready || busy || saving) return
    const ctl = new AbortController()
    controller.current = ctl
    wait(true)
    fail('')
    ask(false)
    stored(undefined)
    try {
      const request = {
        ...form,
        comparison: {
          before: before.ref,
          after: after.ref,
          base: state.revision,
          reference: record.reference,
          sameDatum: true,
        },
        basis: result.basis,
        authorized: approved,
        ...(inspection ? { inspection } : {}),
        ...(sight ? { sight } : {}),
        ...(travel ? { travel } : {}),
        ...(deviation ? { deviation } : {}),
        ...(neighbor?.item
          ? {
              neighbors: [
                {
                  ref: neighbor.item.ref,
                  clearance: neighbor.clearance,
                  source: neighbor.source,
                  confirmed: neighbor.confirmed,
                },
              ],
            }
          : {}),
        manual: extra.trim() || null,
      }
      const data: Plan = await post('', request, ctl.signal)
      if (ctl.signal.aborted || controller.current !== ctl) return
      if (
        data.request.basis !== result.basis ||
        !!inspection !== !!data.request.inspection ||
        !!inspection !== !!data.coverage ||
        (inspection &&
          !matches(
            inspection,
            data.request.inspection,
            data.coverage,
            data.options,
            data.recommended
          )) ||
        !!sight !== !!data.request.sight ||
        (sight &&
          (Object.entries(sight).some(
            ([name, v]) =>
              data.request.sight?.[name as keyof Sight] !== (typeof v === 'string' ? v.trim() : v)
          ) ||
            data.options.some(
              (r) =>
                !r.sight ||
                !r.sight.samples[r.sight.selected] ||
                r.eligible !== (r.mechanical && r.sight.status === 'pass')
            ))) ||
        !!travel !== !!data.request.travel ||
        (travel &&
          (data.request.travel?.stage !== travel.stage ||
            data.request.travel.source !== travel.source.trim() ||
            data.request.travel.clearance !== travel.clearance.trim() ||
            data.options.some(
              (r) =>
                !r.travel || (r.mechanical ?? r.eligible) !== (r.terminal && r.travel.status === 'pass')
            ))) ||
        !!deviation !== !!data.request.deviation ||
        (deviation &&
          data.options.some(
            (r) =>
              !r.deviation ||
              (r.terminal ?? r.mechanical ?? r.eligible) !== (r.nominal && r.deviation.status === 'pass')
          )) ||
        data.neighbors?.[0].item.ref.seal !== neighbor?.item?.ref.seal ||
        (neighbor &&
          (!data.neighborMeshes?.[0] ||
            data.options.some((r) => r.neighbors?.[0].id !== neighbor.item?.ref.id))) ||
        data.options.some((r) => r.pose.base !== state.revision || r.pose.sha256 !== current.sha256)
      )
        throw Error('比对依据变化，请重新比对。')
      setPlan(data)
      const i =
        data.recommended ??
        data.mechanicalRecommended ??
        data.terminalRecommended ??
        data.nominalRecommended ??
        data.options.length - 1
      const open = data.options[i].readings?.findIndex((r) => r.status !== 'pass') ?? -1
      const assigned = data.coverage?.layouts.find((l) => l.index === i)?.codes[0]
      const j = assigned ? data.coverage!.tasks.findIndex((t) => t.code === assigned) : Math.max(0, open)
      choose(i, j)
      const initial = data.options[i].travel
      if (initial && initial.status === 'fail') inspectTravel(initial)
      else inspectShot(data.options[i].readings?.[j]?.selected ?? data.options[i].sight?.selected)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctl.signal.aborted) fail(e instanceof Error ? e.message : '试算未完成')
    } finally {
      if (controller.current === ctl) wait(false)
    }
  }
  async function keep() {
    if (saving || busy || !plan || !moving || !selected.eligible || !title.trim() || changed || !confirm)
      return
    saveBusy(true)
    fail('')
    try {
      const signature = JSON.stringify([title, active, plan.receipt])
      if (operation.current.key !== signature)
        operation.current = { key: signature, id: crypto.randomUUID() }
      const reply = await post('/save', {
        request: plan.request,
        receipt: plan.receipt,
        selected: active,
        confirmed: true,
        title,
        operation: operation.current.id,
      })
      if (reply.item.proof !== selected.proof || reply.item.parent?.id !== record.after.ref.id)
        throw Error('无法核对回执，请查评估记录。')
      stored(reply.item)
      ask(false)
    } catch (e) {
      fail(e instanceof Error ? e.message : '未能核对保存结果，请查看评估记录。')
    } finally {
      saveBusy(false)
    }
  }
  return (
    <div className="shell seats incoming compare adj">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <button className="seat-back" onClick={onExit} disabled={saving}>
          <ArrowLeft size={16} />
          返回比对
        </button>
        <b>新件避让</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          {plan ? (
            <button
              className="secondary"
              disabled={!!changed || busy}
              onClick={() => download(plan, record)}
            >
              <Download size={15} />
              导出试算
            </button>
          ) : (
            <span>Ø32 · 试算</span>
          )}
        </div>
      </header>
      <main className="incoming-main">
        <SupportView
          part={state.instances[32]}
          boundary={state.boundary}
          selection={selection}
          onSelect={setSelection}
          onCpu={setCpu}
          installed
          onToggle={() => {}}
          sample={0}
          obstacle={false}
          incoming={{
            mesh: current.mesh,
            bounds,
            hardware: state.stop,
            shot,
            probeLabel: preview && id !== 'neighbor-0' ? row.name + '最近点' : undefined,
            released: motion || id === 'site-retracted',
            conflict: blocked ? id : '',
            reveal: false,
            layers: {
              chunks: [
                ...(seeThrough
                  ? []
                  : [
                      { mesh: current.mesh, color: blocked && !row.actual ? 0xe47741 : 0x248c9c, shift },
                    ]),
                ...(fixedMesh ? [{ mesh: fixedMesh, color: fixedColor }] : []),
              ],
              probe:
                shot && activeSight
                  ? sightPoints(shot, activeSight, report.station.shaftZ)
                  : tracing
                    ? marker(trip.witness)
                    : inspecting
                      ? marker(range.witness)
                      : local || row.id === 'neighbor-0'
                        ? marker(pair)
                        : undefined,
              outlines: showOutline || seeThrough ? [current.mesh] : [],
              outlineShift: seeThrough ? shift : undefined,
              local,
            },
          }}
          motion={
            !local && motion
              ? { points: current.station.points, position: reviewPoint, blocked }
              : undefined
          }
        >
          <div className={preview ? 'incoming-view dv-view' : 'incoming-view'}>
            <strong>
              {tracing ? '目标 ' : inspecting || shot ? '公称 ' : ''}
              {distance} · {local ? '局部' : '工位'}
            </strong>
            {shot && (
              <>
                <span className={'dv-caption ' + (shot.status === 'pass' ? 'dv-ok' : '')}>
                  {activeTask && activeTask.code + ' · '}
                  {sightLabel(shot)}
                  {shot.distance != null ? ' · ' + mm(shot.distance) : ''}
                  {shot.at ? ' · 偏差 ' + fmt(shot.at) + ' mm' : ''}
                </span>
                <span>方框为发出点 · {shot.distance != null ? '圆点为外圆交点' : '虚线为方向示意'}</span>
                <span>青色虚线为目标带投影</span>
              </>
            )}
            {tracing && (
              <span className={'dv-caption ' + (trip.status === 'pass' ? 'dv-ok' : '')}>
                行程 {fmt(trip.at)} mm · {row.name} · {transitLabel(trip)}
              </span>
            )}
            {inspecting && (
              <span className={'dv-caption ' + (range.status === 'pass' ? 'dv-ok' : '')}>
                安装偏差 {deviation?.axis} {fmt(range.at!)} mm · {summary(range)}
              </span>
            )}
            <span className="dv-origin">
              新件原点 ({[pose.x, pose.y, pose.z].map(fmt).join(', ')}) mm
            </span>
            {tracing && <span>行程实测 · {metric(trip.witness, trip.gap)}</span>}
            {inspecting && range.witness && (
              <span>
                {range.id?.startsWith('leg-') ? '取轴扫掠' : '偏差位姿'} ·{' '}
                {metric(range.witness, range.witness.exactGap)}
              </span>
            )}
            {inspecting && motion && (
              <span>
                {range.witness?.sample
                  ? '轴移 Y ' + fmt(reviewPoint[0]) + '，Z ' + mm(reviewPoint[1])
                  : '未复现，轴件示意'}
              </span>
            )}
            {fixedMesh && <span className="nb-caption">金色固定 · {neighbor?.item?.title}</span>}
            {!preview && local && pair && (
              <span>
                两件{pair.zone ? '交叠范围 · ' : '最近点 · '}
                {metric(pair, pair.exactGap)}
              </span>
            )}
            {seeThrough && <span>紫色虚线 · 新件当前位置</span>}
            {showOutline && <span>紫色虚线 · 原位轮廓</span>}
            {!preview && !local && (
              <>
                <span>
                  {seating ? '工序预览 · ' : ''}
                  {row.name}
                  {motion && ' · 轴移 Y ' + row.point[0] + '，Z ' + mm(row.point[1])}
                </span>
                <span>
                  {row.static === null
                    ? '未找到复现点，显示段首'
                    : (row.static ? '此处静态 · ' : '') + metric(row.static ?? row.r)}
                </span>
              </>
            )}
          </div>
          <div className="cmp-controls">
            <div className="cmp-switch">
              <button aria-pressed={!local} onClick={() => focus(false)}>
                工位
              </button>
              <button
                disabled={!!shot || (tracing && trip.id !== 'neighbor-0') || seating}
                aria-pressed={local}
                onClick={() => focus(true)}
              >
                局部
              </button>
            </div>
            {local && pair && (
              <div className="cmp-switch">
                <button aria-pressed={seeThrough} onClick={() => showWire(!wire)}>
                  看穿新件
                </button>
              </div>
            )}
            {moving && !seeThrough && !preview && (
              <div className="cmp-switch">
                <button aria-pressed={outline} onClick={() => reveal(!outline)}>
                  原位轮廓
                </button>
              </div>
            )}
          </div>
        </SupportView>
        <aside ref={panel} aria-label="避让试算">
          <section className="adj-origin">
            <div className="incoming-inline">
              <h2>{after.title}</h2>
              {plan && (
                <button className="incoming-text" onClick={edit} disabled={busy || saving}>
                  <SlidersHorizontal size={14} /> 修改条件
                </button>
              )}
            </div>
            <p>
              {before.issue} → {after.issue} · 加料 {result.added} mm³ · 减料 {result.removed} mm³
            </p>
            <p>
              新件原位 ({[base.x, base.y, base.z].join(', ')}) mm ·{' '}
              {current.station.target ? '工位下限 ' + mm(current.station.target) : '直升 64 mm'}
            </p>
            {plan && (
              <details>
                <summary>
                  取轴 ≥ {plan.target} mm · {form.direction} 可调至 {form.limit} mm
                </summary>
                <p>
                  {form.instruction} · {form.source}
                </p>
                <p>
                  许可来源 {form.permission} · 搜索步距 {form.step} mm
                </p>
                <p>轴件、座体、取轴路径、其他自由度及原件均固定。</p>
              </details>
            )}
          </section>
          {!plan || !selected ? (
            <Assignment
              ready={ready}
              processFields={
                <>
                  <TravelFields
                    value={travel}
                    change={(v) => {
                      if (v?.stage === 'seated') focus(false)
                      resetSight()
                      setTravel(v)
                      approve(false)
                      fail('')
                    }}
                    busy={busy}
                    neighbor={neighbor?.item?.title}
                    direction={form.direction}
                    stop={!!current.station.stop}
                  />
                  <InspectionFields
                    value={sight}
                    group={inspection}
                    busy={busy}
                    update={(v, g) => {
                      if (v?.target || g) focus(false)
                      setSight(v)
                      setInspection(g)
                      approve(false)
                      fail('')
                    }}
                  />
                </>
              }
              picker={
                <>
                  <NeighborPicker
                    record={record}
                    value={neighbor}
                    busy={busy}
                    onChange={(v) => {
                      resetTravel()
                      resetSight()
                      updateNeighbor(v)
                      approve(false)
                      fail('')
                    }}
                  />
                  <DeviationFields
                    busy={busy}
                    value={deviation}
                    direction={form.direction}
                    change={(v) => {
                      resetSight()
                      adjustDeviation(v)
                      approve(false)
                      fail('')
                    }}
                  />
                </>
              }
              form={form}
              set={(f) => {
                if (
                  f.direction !== form.direction ||
                  f.limit !== form.limit ||
                  f.permission !== form.permission
                )
                  adjustDeviation((prev) => (prev ? { ...prev, confirmed: false } : undefined))
                resetTravel()
                resetSight()
                update(f)
                approve(false)
                fail('')
              }}
              approved={approved}
              approve={approve}
              run={() => void run()}
              busy={busy}
              cancel={cancel}
              manual={manual}
            />
          ) : (
            <>
              {plan.coverage && plan.request.inspection ? (
                <CoveragePanel
                  spec={plan.request.inspection}
                  result={plan.coverage}
                  active={active}
                  task={duty}
                  manual={plan.request.manual}
                  disabled={!!changed || busy || saving}
                  rows={plan.options}
                  pick={choose}
                  trial={(n) => {
                    typeOffset(String(n))
                    void run(String(n))
                  }}
                />
              ) : (
                <section className={'adj-answer ' + (winner ? '' : 'adj-none')} role="status">
                  <h3>
                    {winner ? <Check size={17} /> : <CircleAlert size={16} />}
                    {winner &&
                    travel &&
                    terminal?.offset === 0 &&
                    (!sight || terminal.sight?.status === 'pass')
                      ? '原位可用，另有直移方案'
                      : winner
                        ? winner.offset
                          ? '建议沿 ' + form.direction + ' 移动 ' + mm(winner.offset)
                          : '建议保留原位'
                        : mechanical && sight
                          ? '避让可行，测量条件未通过'
                          : travel && terminal
                            ? '终态可用，尚无可直移方案'
                            : plan.options.some(
                                  (r) =>
                                    r.deviation?.status === 'review' ||
                                    r.travel?.status === 'review' ||
                                    r.sight?.status === 'review'
                                )
                              ? '暂无可推荐位置，仍有区间待复核'
                              : '已查位置均未达标'}
                  </h3>
                  <p>
                    {winner
                      ? '已查 ' +
                        plan.options.length +
                        ' 个位置，' +
                        (travel
                          ? '已查合格行程中最短为 ' + mm(winner.offset) + '。'
                          : winner.offset
                            ? '其中这个位置达标且移动最少。'
                            : '原位已满足安装和取轴要求。') +
                        (deviation ? '公称取轴最小净空 ' : '取轴全程最小净空 ') +
                        mm(winner.minimum) +
                        '。' +
                        (winner.minimum === plan.target ? '刚好达到下限，未留偏差余量。' : '')
                      : mechanical && sight
                        ? mm(mechanical.offset) +
                          ' 处装卸' +
                          (travel ? '和直移' : '') +
                          '通过，但' +
                          sightLabel(mechanical.sight!) +
                          '。'
                        : terminal && travel
                          ? terminal.travel?.status === 'fail' && terminal.travel.where === 'start'
                            ? '起点已受阻。只改目标位置无法解决。'
                            : '终态和行程分别核查，当前没有同时通过的非零位置。'
                          : fixed?.issues.length
                            ? '固定邻件自身已与工位要求冲突。只移动新件无法解决，请先复核邻件位姿和取轴条件。'
                            : '已查 ' +
                              plan.options.length +
                              ' 个离散位置。可在许可范围内补点核查，或协调硬点。'}
                  </p>
                  {terminal && !(terminal.mechanical ?? terminal.eligible) && (
                    <p>
                      {terminal.offset
                        ? mm(terminal.offset) + ' 处的终态通过。请单独核对直移条件。'
                        : '原位满足终态要求，无需为满足终态而调节。'}
                    </p>
                  )}
                  {!sight && <p>未核查测量功能。</p>}
                  {halfway && !changed && (
                    <p className="adj-probe">
                      {mm(halfway.low)} 处可测但避让未过。可在两处之间试算，保留原测量要求。
                      <button
                        className="incoming-text"
                        disabled={busy || saving}
                        onClick={() => {
                          const value = halfway.offset.toFixed(7).replace(/0+$/, '').replace(/\.$/, '')
                          typeOffset(value)
                          void run(value)
                        }}
                      >
                        补查 {mm(halfway.offset)}
                      </button>
                    </p>
                  )}
                  {trial && !changed && (
                    <p className="adj-probe">
                      去往 {mm(trial.target)} 时，{mm(trial.at)} 处受阻。起点对该件有 {mm(trial.spare)}{' '}
                      余量，可先试一半。
                      <button
                        className="incoming-text"
                        disabled={busy || saving}
                        onClick={() => {
                          const value = trial.distance.toFixed(7).replace(/0+$/, '').replace(/\.$/, '')
                          typeOffset(value)
                          void run(value)
                        }}
                      >
                        补查 {mm(trial.distance)}
                      </button>
                    </p>
                  )}
                  {nominal &&
                    !(nominal.terminal ?? nominal.mechanical ?? nominal.eligible) &&
                    nominal.deviation && (
                      <button
                        className="incoming-text dv-link"
                        disabled={busy || saving}
                        onClick={() => {
                          choose(plan.nominalRecommended!)
                          locate('deviation')
                          focus(nominal.deviation?.id === 'neighbor-0')
                        }}
                      >
                        复核公称建议 {mm(nominal.offset)} · {summary(nominal.deviation)}
                      </button>
                    )}
                  {!deviation && <p>未校核安装偏差，仅供公称复核。</p>}
                  {fixed &&
                    single &&
                    !(single.nominal ?? single.terminal ?? single.mechanical ?? single.eligible) && (
                      <p>
                        单件原建议 {mm(single.offset)} 已排除，{explanation(single, fixed)}。
                      </p>
                    )}
                  {!range && pair?.passed && fixed && pair.exactGap === fixed.clearance && (
                    <p>当前位置两件净空刚好达标，未留偏差余量。</p>
                  )}
                  {suggestion && !changed && (
                    <p className="adj-probe">
                      {travel ? '只补查终态可行性，仍需核对行程。' : ''}
                      {mm(suggestion.from)} 处还差 {fmt(suggestion.short)} mm。按实际位置许可，公称上限为{' '}
                      {fmt(suggestion.ceiling)} mm。中间还有位置未验证。
                      <button
                        className="incoming-text"
                        disabled={busy || saving}
                        onClick={() => {
                          const value = fmt(suggestion.offset)
                          typeOffset(value)
                          void run(value)
                        }}
                      >
                        补查 {mm(suggestion.offset)}
                      </button>
                    </p>
                  )}
                  {plan.refinement && !changed && (
                    <p className="adj-probe">
                      移动 {mm(plan.refinement.from)} 时净空还差 {mm(plan.refinement.deficit)}。
                      <button
                        className="incoming-text"
                        disabled={busy || saving}
                        onClick={() => {
                          const extra = plan
                            .refinement!.offset.toFixed(7)
                            .replace(/0+$/, '')
                            .replace(/\.$/, '')
                          typeOffset(extra)
                          void run(extra)
                        }}
                      >
                        补查 {mm(plan.refinement.offset)}
                      </button>
                    </p>
                  )}
                </section>
              )}
              {reading && activeSight && (
                <section className="dv-panel">
                  {activeTask && (
                    <p className="ip-label">
                      {activeTask.code} · {activeTask.revision} · {distance}
                    </p>
                  )}
                  <SightInfo
                    value={reading}
                    spec={activeSight}
                    active={!!shot}
                    index={shotIndex}
                    pick={inspectShot}
                  />
                </section>
              )}
              {trip && travel && (
                <section className="dv-panel">
                  <TravelInfo
                    trip={trip}
                    spec={travel}
                    terminal={!!selected.terminal}
                    active={tracing}
                    toggle={() => {
                      if (tracing) {
                        locate('')
                        focus(false)
                        showWire(false)
                      } else inspectTravel(trip)
                    }}
                  />
                </section>
              )}
              {range && deviation && (
                <section className="dv-panel">
                  <DeviationInfo
                    result={range}
                    spec={deviation}
                    active={inspecting}
                    toggle={() => {
                      locate(inspecting ? '' : 'deviation')
                      focus(!inspecting && range.id === 'neighbor-0')
                      showWire(false)
                    }}
                  />
                </section>
              )}
              {fixed && pair && (
                <section className="nb-result">
                  <div className="incoming-inline">
                    <h3>
                      <LockKeyhole size={14} />
                      {travel ? '终态 · ' : range ? '公称 · ' : ''}
                      {fixed.item.title}
                    </h3>
                    <button
                      className="incoming-text"
                      onClick={() => {
                        locate('neighbor-0')
                        focus(true)
                        reveal(false)
                      }}
                    >
                      两件定位
                    </button>
                  </div>
                  <PairInfo pair={pair} required={fixed.clearance} />
                  {fixed.issues.length ? (
                    <button
                      className="incoming-text adj-fail"
                      onClick={() => {
                        locate('fixed-0')
                        focus(false)
                      }}
                    >
                      邻件自身未通过 · 定位{rows.find((q) => q.id === 'fixed-0')?.name}
                    </button>
                  ) : (
                    <p>邻件自身安装及取轴通过</p>
                  )}
                  <details>
                    <summary>固定依据 · {plan.request.neighbors?.[0].source}</summary>
                    {identity(fixed.item)}
                    <p>
                      邻件取轴最小净空 {mm(fixed.minimum)} · 要求 ≥ {plan.target} mm
                    </p>
                  </details>
                </section>
              )}
              <section className="adj-table">
                <h3>
                  位置对照 <small>相对原位 · {form.direction} · mm</small>
                </h3>
                {plan.options.map((r, i) => (
                  <button
                    className="adj-row"
                    key={i}
                    disabled={saving || busy}
                    aria-pressed={active === i}
                    onClick={() => choose(i)}
                  >
                    <b>{r.offset || '原位'}</b>
                    <span className={r.eligible ? 'adj-pass' : 'adj-fail'}>{explanation(r, fixed)}</span>
                    <small>
                      {r.readings && r.mechanical
                        ? r.eligible
                          ? '选入分工'
                          : '见分工'
                        : plan.recommended === i
                          ? '推荐'
                          : r.eligible
                            ? '可选'
                            : r.travel?.status === 'stationary'
                              ? '起点'
                              : r.deviation?.status === 'review' ||
                                  r.travel?.status === 'review' ||
                                  r.sight?.status === 'review'
                                ? '待复核'
                                : '未通过'}
                    </small>
                  </button>
                ))}
                <div className="adj-manual">
                  <label>
                    补查位移 mm
                    <input
                      inputMode="decimal"
                      maxLength={12}
                      value={manual}
                      disabled={busy || saving}
                      onChange={(e) => {
                        typeOffset(e.target.value)
                        fail('')
                        ask(false)
                      }}
                      placeholder={'大于 0，至 ' + form.limit}
                    />
                  </label>
                  {busy ? (
                    <button className="secondary" onClick={cancel}>
                      取消试算
                    </button>
                  ) : (
                    <button
                      className="secondary"
                      disabled={saving || !changed}
                      onClick={() => void run()}
                    >
                      重新试算
                    </button>
                  )}
                </div>
                {changed && (
                  <p className="adj-alert">补点已改，上方仍为上次结果。重算后才能导出或另存。</p>
                )}
              </section>
              <section className="adj-details">
                <h3>
                  当前查看 · {distance}
                  <small>
                    {selected.readings && selected.mechanical
                      ? selected.eligible
                        ? '选入分工'
                        : '见分工'
                      : selected.travel?.status === 'stationary'
                        ? '直移起点'
                        : selected.eligible
                          ? range
                            ? '区间通过'
                            : '满足公称条件'
                          : range?.status === 'review' ||
                              trip?.status === 'review' ||
                              reading?.status === 'review'
                            ? '待复核'
                            : '未通过'}
                  </small>
                </h3>
                <p>
                  {explanation(selected, fixed)}
                  {!range && selected.eligible && ' · ' + worst.name + ' 限制取轴'}
                </p>
                {selected.issues.some((k) => k.startsWith('site-')) && (
                  <p>安装未分离。即使取轴满足净空，也不能推荐。</p>
                )}
                {selected.report.segments.some((s) => s.status === 'interference') &&
                  selected.report.samples.every((p) => p.status === 'separate') && (
                    <p>检查节点均分离，途中干涉。</p>
                  )}
                {saved ? (
                  <p className="adj-pass" role="status">
                    已另存「{saved.title}」，可在评估记录中重开。未采用。
                  </p>
                ) : (
                  moving &&
                  selected.eligible &&
                  !changed &&
                  (confirm ? (
                    <div className="adj-fields">
                      <label>
                        评估名称
                        <input
                          value={title}
                          maxLength={48}
                          onChange={(e) => name(e.target.value)}
                          disabled={saving}
                        />
                      </label>
                      <p>
                        保留新件公称位置、原件、来源、许可条件{range ? '、安装偏差依据' : ''}
                        {travel ? '、直移工序与行程证据' : ''}
                        {sight ? '、测量条件与命中证据' : ''}
                        {inspection ? '、整组任务和独立工位证据' : ''}
                        {fixed ? '、固定邻件依据' : ''}和所选位置。关联「
                        {after.title}」，不改工位。
                        {plan.coverage &&
                          '本记录以当前公称位置为准。确认分工为 ' +
                            plan.coverage.layouts
                              .map(
                                (l) =>
                                  l.station +
                                  ' 处 ' +
                                  mm(plan.options[l.index].offset) +
                                  ' ' +
                                  l.codes.join('、')
                              )
                              .join('，') +
                            '。'}
                      </p>
                      <div className="incoming-inline">
                        <button className="secondary" onClick={() => ask(false)} disabled={saving}>
                          返回试算
                        </button>
                        <button
                          className="primary"
                          disabled={!title.trim() || saving}
                          onClick={() => void keep()}
                        >
                          {saving ? '复算并保存…' : '确认另存'}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      className="secondary adj-action"
                      disabled={busy || saving}
                      onClick={() => {
                        name((after.issue + ' 避让 ' + distance).slice(0, 48))
                        ask(true)
                      }}
                    >
                      <Save size={14} />
                      另存当前评估
                    </button>
                  ))
                )}
              </section>
            </>
          )}
          {error && <p role="alert">{error}</p>}
          {plan && selected && (
            <section className="adj-checks">
              <h3>
                {trip ? '终态公称 · ' : range ? '公称位置 · ' : ''}逐项复核<small>点选回到三维</small>
              </h3>
              {rows.map((q) => (
                <button
                  key={q.id}
                  className="adj-row"
                  aria-pressed={!preview && row.id === q.id}
                  onClick={() => {
                    locate(q.id)
                    focus(false)
                  }}
                >
                  <span>{q.name}</span>
                  <span>
                    {q.id.startsWith('sample-') ? 'Y ' + q.point[0] + ' · Z ' + q.point[1] : ''}
                  </span>
                  <span className={selected.issues.includes(q.id) ? 'adj-fail' : ''}>
                    {metric(
                      q.r,
                      q.actual
                        ? fixed?.gaps[q.actual]
                        : q.id === 'neighbor-0'
                          ? pair?.exactGap
                          : selected.gaps[q.id]
                    )}
                  </span>
                </button>
              ))}
            </section>
          )}
          <p className="incoming-note">
            {travel
              ? '只核查已声明的静止工序和直线行程。运动误差、预置装入路径未验。'
              : '仅核查离散安装位置。取轴路径按连续段复核，未验证新件移位过程。'}
            试移会改变测量位置，请复核测量功能、夹爪、安装与公差。
          </p>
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
          未采用
          <i />
          mm
        </span>
      </footer>
    </div>
  )
}
