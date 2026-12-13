import { useEffect, useRef, useState, useMemo } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  ArrowUp,
  Box,
  CheckCheck,
  CircleCheck,
  CircleAlert,
  Download,
  Layers3,
  LockKeyhole,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Undo2,
} from 'lucide-react'
import { TaskDiscussion } from './TaskDiscussion'
import type { Reply } from './TaskDiscussion'
import { Incoming } from './Incoming'
import { Compare } from './Compare'
import { DesignTasks } from './DesignTasks'
import type { TaskRef, Saved } from './DesignTasks'
import { BriefPanel, briefExample, useBrief } from './BriefPanel'
import type { BriefTrial, Review, Decision } from './BriefPanel'
import { request, version, faceNames } from './model'
import type { Selection } from './model'
import type { Diameter, Angle } from './section'
import { angles, diameters, checkSection } from './section'
import { BoundaryPanel, headName } from './BoundaryPanel'
import type { Boundary, Comparison, Release } from './BoundaryPanel'
import { RoutePanel, routeDraft, viewRoute, motionAt } from './RoutePanel'
import type { Trial, Route, Cursor } from './RoutePanel'
import { initialStop, position, StopPanel, useStop } from './StopPanel'
import type { StopReport, StopSpec } from './StopPanel'
import { AxialPanel, blank } from './AxialPanel'
import type { Axial, AxialTrial, Examples, Input } from './AxialPanel'
import { SupportView } from './SupportView'
import type { Insert } from './SupportView'
import './support.css'

type Row = {
  d: Diameter
  angle: Angle
  height: number
  xMin: number
  xMax: number
  zMin: number
  zMax: number
  margin: number
  ok: boolean
  reason: string
}
type Rows = Record<Diameter, Row>
type Analysis = {
  dev: number
  locked: boolean
  current: Rows
  common: string[]
  proposal: Rows | null
  choices: Record<number, Rows>
  affected: string[]
}
type Assembly = {
  brief: Decision | null
  stop: StopReport | null
  priorStop: StopSpec | null
  axial: Axial | null
  priorAxial: Input | null
  route: Route | null
  routeReview: Route | null
  routeRetired: boolean
  boundary: Boundary
  instances: Record<Diameter, Insert>
  dev: number
  locked: boolean
  rows: Rows
}
type Current = Assembly & {
  axialExamples: Examples
  catalog: Release[]
  revision: number
  history: { revision: number; label: string }[]
}
type Preview = Assembly & {
  action: 'preview'
  base: number
  epoch: number
  candidate: string
  analysis: Analysis
  label: string
  changed: string[]
}
type Check = { action: 'check'; base: number; analysis: Analysis }
const none: Selection = { slot: 'single', face: 'part' }
const mm = (v: number) => v.toFixed(2)
const sum = (r: Row) => r.angle + '° · ' + mm(r.height) + ' mm'
const routeExample = '净空 1 mm，先查 Ø32 取轴绕让'
const example = '偏差改为 ±0.032 mm，先查影响'
const suffix = new URLSearchParams(location.search).has('cpu') ? '&cpu' : ''
const textError = (e: unknown) => (e instanceof Error ? e.message : '暂时无法连接，重新读取工程后再试。')
const margin = (row: Row) =>
  !row.ok && row.reason !== '轴高超限'
    ? row.reason
    : (row.margin < 0 ? '超出 ' : '余量 ') + (Math.abs(row.margin) * 1000).toFixed(3) + ' μm'
function crossCheck(rows: Rows, dev: number, instances?: Assembly['instances']) {
  for (const d of diameters) {
    const r = rows[d]
    const local = checkSection(d, r.angle, dev, r.height)
    const report = instances?.[d].report
    if (
      r.d !== d ||
      local.ok !== r.ok ||
      (['xMin', 'xMax', 'zMin', 'zMax'] as const).some((k) => Math.abs(local[k] - r[k]) > 1e-9) ||
      (report &&
        (!r.ok || report.angle !== r.angle || report.height !== r.height || report.diameter !== d))
    ) {
      throw Error('网页解析值、极值结果或实测几何不一致，已停止。请重新读取工程。')
    }
  }
}

function Results({ rows, d, select }: { rows: Rows; d: Diameter; select: (d: Diameter) => void }) {
  return (
    <div className="seat-results">
      {diameters.map((k) => {
        const row = rows[k]
        return (
          <button
            type="button"
            key={k}
            aria-pressed={d === k}
            className={row.ok ? '' : 'out'}
            onClick={() => select(k)}
          >
            <span>
              <b>Ø{k}</b>
              {row.ok ? <CircleCheck /> : <CircleAlert />}
              {margin(row)}
            </span>
            <small>
              {row.zMin.toFixed(6)} – {row.zMax.toFixed(6)} mm
            </small>
          </button>
        )
      })}
    </div>
  )
}

export function Support({ brand }: { brand: ReactNode }) {
  const [state, setState] = useState<Current>()
  const [proposal, setProposal] = useState<Preview>()
  const [analysis, setAnalysis] = useState<Analysis>()
  const [original, setOriginal] = useState(false)
  const [diameter, setDiameter] = useState<Diameter>(32)
  const [selection, setSelection] = useState<Selection>(none)
  const [dev, setDev] = useState('0.030')
  const [locked, setLocked] = useState(false)
  const [angle, setAngle] = useState(110)
  const [height, setHeight] = useState('40.47')
  const [command, setCommand] = useState('')
  const [installed, setInstalled] = useState(false)
  const [tab, setTab] = useState<
    'study' | 'edit' | 'path' | 'head' | 'route' | 'axial' | 'stop' | 'brief'
  >(
    new URLSearchParams(location.search).has('brief')
      ? 'brief'
      : new URLSearchParams(location.search).has('stop')
        ? 'stop'
        : new URLSearchParams(location.search).has('axial')
          ? 'axial'
          : new URLSearchParams(location.search).has('route')
            ? 'route'
            : new URLSearchParams(location.search).has('head')
              ? 'head'
              : 'study'
  )
  const stop = useStop()
  const bundle = useBrief()
  const briefEditing = !!bundle.trial || bundle.dirty
  const inTask = tab === 'brief' && !!bundle.task
  const fragment = bundle.turns.at(-1)?.pending
  const unfinished = inTask && (!!command.trim() || !!fragment || !!bundle.probe)
  useEffect(() => {
    setCommand('')
  }, [bundle.task?.id])
  const joint = tab === 'brief' ? bundle.current : undefined
  const recorded = tab === 'brief' && !briefEditing && state?.brief ? state.axial?.worst : undefined
  const [carry, setCarry] = useState<{ base: number; offset: number; boundary: string; inputs: Input }>()
  const [chain, setChain] = useState<AxialTrial>()
  const [axDirty, setAxDirty] = useState(false)
  const [axReset, setAxReset] = useState(0)
  const [extreme, setExtreme] = useState(false)
  const axForm = useRef<HTMLFormElement>(null)
  const [trial, setTrial] = useState<Trial>()
  const [draft, setDraft] = useState(routeDraft())
  const [cursor, setCursor] = useState<Cursor>({ path: 'straight', distance: 32 })
  const [comparison, setComparison] = useState<Comparison & { returnToBrief?: boolean }>()
  const [prior, setPrior] = useState(false)
  const [acceptedRisk, setAcceptedRisk] = useState(false)
  const [sample, setSample] = useState(0)
  const [obstacle, setObstacle] = useState(false)
  const [cpu, setCpu] = useState(false)
  const [busy, setBusy] = useState<'' | 'study' | 'save' | 'load'>('load')
  const [error, setError] = useState('')
  const [restore, setRestore] = useState(false)
  const [notice, setNotice] = useState('')
  const [client] = useState(() => crypto.randomUUID())
  const epoch = useRef(0)
  const inspector = useRef<HTMLDivElement>(null)
  const current = proposal && !original ? proposal : state
  const row = current?.rows[diameter]
  const savedPath = state?.route ?? state?.routeReview
  const report = tab === 'route' && diameter === 32 ? (trial?.result ?? savedPath) : null
  const motion = useMemo(() => (report ? motionAt(report, cursor).motion : undefined), [report, cursor])
  const chainReport =
    tab === 'axial' ? (chain?.result ?? (axDirty ? undefined : state?.axial)) : undefined
  const carried =
    carry &&
    state &&
    state.boundary.basis === carry.boundary &&
    (state.revision === carry.base ||
      (state.revision === carry.base + 1 && state.route?.offset === carry.offset))
      ? carry.inputs
      : undefined
  const axialPose = useMemo(() => {
    if (tab !== 'axial' || !state?.route || diameter !== 32) return
    if (extreme && chainReport?.worst) return chainReport.worst
    if (chainReport) return chainReport.nominal
    const { half, edge } = state.route.suggestion,
      endY = half - state.route.offset
    return { endY, foldY: edge, length: 2 * half, gap: edge - endY }
  }, [state, chainReport, tab, diameter, extreme])
  const stopReady = state?.axial?.inputs.datum === 'end'
  const stopReport =
    tab === 'stop' ? (stop.trial?.result ?? (stop.dirty ? undefined : state?.stop)) : undefined
  const stopEditing = !!stop.trial || stop.dirty
  const stopPose = stopReport && state?.route ? position(stop, stopReport, state.route) : undefined
  const stopSeed = state?.stop?.spec ?? state?.priorStop ?? initialStop(state?.route?.clearance)
  function openBrief() {
    if (!state || busy || proposal) return
    setTab('brief')
    choose(32)
    clearComparison()
    clearTrial()
    resetChain()
    stop.reset()
    setAnalysis(undefined)
    setRestore(false)
    setNotice('')
    setError('')
    inspector.current?.scrollTo(0, 0)
  }
  useEffect(() => {
    if (tab !== 'brief' && briefEditing) bundle.reset()
  }, [tab, briefEditing])
  async function compareBrief(value: Review | string, task: TaskRef | undefined = bundle.task) {
    if (!state || busy || proposal) return
    if (typeof value === 'string' && Object.keys(bundle.draft.edits).length) {
      setError('正在试改偏差，请先比较方案或取消试改，再发送新委托')
      return
    }
    openBrief()
    if (state.boundary.pin.revision !== 'B') return
    const id = ++epoch.current
    setBusy('study')
    bundle.edit({})
    try {
      const { changes, ...conditions } = typeof value === 'string' ? { changes: undefined } : value
      const result = await request<BriefTrial>('support/brief', {
        base: state.revision,
        epoch: id,
        client,
        action: 'check',
        task,
        ...(typeof value === 'string' ? { instruction: value } : { conditions, changes }),
      })
      if (id !== epoch.current) return
      if (result.base !== state.revision) throw Error('工位已变更，请重读后再试')
      bundle.receive(result)
      setCommand('')
      inspector.current?.scrollTo(0, 0)
    } catch (e) {
      if (id === epoch.current) setError(textError(e))
    } finally {
      if (id === epoch.current) setBusy('')
    }
  }
  const pendingSave = useRef<{ key: string; operation: string; epoch: number } | undefined>(undefined)
  async function keepTask(title: string) {
    const trial = bundle.trial
    if (!state || !trial || busy || trial.synced) return
    const key = JSON.stringify([title, trial.proof, trial.base])
    if (pendingSave.current?.key !== key)
      pendingSave.current = { key, operation: crypto.randomUUID(), epoch: ++epoch.current }
    const { operation, epoch: token } = pendingSave.current
    setBusy('save')
    setError('')
    try {
      const result = await request<Saved>('support/tasks', {
        title,
        client,
        operation,
        epoch: token,
        base: trial.base,
        task: trial.task,
        proof: trial.proof,
        conditions: trial.result.context.requirements,
        changes: trial.result.context.amendment?.changes,
      })
      bundle.stored(result)
      pendingSave.current = undefined
      setNotice('任务已保存，采用版未改')
    } catch (e) {
      setError(textError(e))
    } finally {
      setBusy('')
    }
  }
  async function saveBrief() {
    if (
      !state ||
      busy ||
      !joint?.ok ||
      !bundle.trial ||
      !bundle.ack ||
      bundle.compare ||
      bundle.trial.synced === false
    )
      return
    const meta = { client, base: state.revision, epoch: ++epoch.current }
    setBusy('save')
    try {
      const res = await request<{ candidate: string }>('support/brief', {
        ...meta,
        action: 'prepare',
        proof: bundle.trial.proof,
        task: bundle.trial.task,
        choice: joint.id,
        conditions: bundle.trial.result.context.requirements,
        changes: bundle.trial.result.context.amendment?.changes,
        concept_only: true,
      })
      await request('support/commit', {
        ...meta,
        candidate: res.candidate,
        operation: crypto.randomUUID(),
      })
      await load('联合预案已记录为一次修订')
    } catch (e) {
      bundle.reset()
      setBusy('')
      setError(textError(e) + ' 请重读采用版。')
    }
  }
  function openStop() {
    if (!state || busy || proposal) return
    setTab('stop')
    clearComparison()
    clearTrial()
    resetChain()
    setAnalysis(undefined)
    setError('')
    setNotice('')
    setRestore(false)
    choose(32)
    stop.reset()
    inspector.current?.scrollTo(0, 0)
  }
  useEffect(() => {
    if (tab !== 'stop' && stopEditing) stop.reset()
  }, [tab, stopEditing])
  async function checkStop(inputs: StopSpec) {
    if (!state || busy || proposal || !stopReady) return
    const id = ++epoch.current
    setBusy('study')
    setError('')
    setNotice('')
    setCommand('')
    try {
      const trial = await request<{ result: StopReport; proof: string; base: number }>('support/stop', {
        inputs,
        client,
        epoch: id,
        base: state.revision,
        action: 'check',
      })
      if (id !== epoch.current) return
      if (trial.base !== state.revision || trial.result.axialMinimum !== state.axial?.minimum)
        throw Error('端面依据已变，请重读工程')
      stop.receive(trial)
      inspector.current?.scrollTo(0, 0)
    } catch (e) {
      if (id === epoch.current) {
        stop.change()
        setError(textError(e))
      }
    } finally {
      if (id === epoch.current) setBusy('')
    }
  }
  async function saveStop() {
    if (!state || busy || !stop.trial?.result.ok || !stop.ack || stop.fixed || tab !== 'stop') return
    setBusy('save')
    const meta = { base: state.revision, client, epoch: ++epoch.current }
    try {
      const prepared = await request<{ candidate: string }>('support/stop', {
        ...meta,
        action: 'prepare',
        proof: stop.trial.proof,
        inputs: stop.trial.result.spec,
        concept_only: true,
      })
      await request('support/commit', {
        ...meta,
        candidate: prepared.candidate,
        operation: crypto.randomUUID(),
      })
      await load('止挡预案已采用，基座与定位条件未改')
    } catch (e) {
      stop.reset()
      setBusy('')
      setError(textError(e) + ' 请重读已采用版。')
    }
  }
  function resetChain() {
    setChain(undefined)
    setExtreme(false)
    setAxDirty(false)
    setAxReset((v) => v + 1)
  }
  function openAxial() {
    if (!state || busy || proposal) return
    setTab('axial')
    clearTrial()
    clearComparison()
    setAnalysis(undefined)
    setRestore(false)
    setError('')
    setNotice('')
    choose(32)
    resetChain()
    if (carried) {
      setAxDirty(true)
      setNotice('已带回尺寸偏差，请在当前路径上重新只查')
    }
    inspector.current?.scrollTo(0, 0)
  }
  useEffect(() => {
    if (tab !== 'axial' && (chain || axDirty)) resetChain()
  }, [tab, chain, axDirty])
  async function checkChain(inputs: Input) {
    if (!state || busy || proposal || !state.route) return
    const id = ++epoch.current
    setError('')
    setNotice('')
    setCommand('')
    setBusy('study')
    try {
      const checked = await request<AxialTrial>('support/axial', {
        inputs,
        base: state.revision,
        client,
        epoch: id,
        action: 'check',
      })
      if (id !== epoch.current) return
      if (
        checked.base !== state.revision ||
        checked.result.offset !== state.route.offset ||
        checked.result.target !== state.route.clearance
      )
        throw Error('路径已变，请重读工程')
      setCarry(undefined)
      setChain(checked)
      setAxDirty(false)
      setExtreme(!!checked.result.worst)
      inspector.current?.scrollTo(0, 0)
    } catch (e) {
      if (epoch.current === id) {
        setError(textError(e))
        setChain(undefined)
        setAxDirty(true)
        setExtreme(false)
      }
    } finally {
      if (epoch.current === id) setBusy('')
    }
  }
  async function saveChain() {
    if (!state || busy || !chain?.result.ok || !extreme || tab !== 'axial') return
    setBusy('save')
    const meta = { base: state.revision, client, epoch: ++epoch.current }
    try {
      const prepared = await request<{ candidate: string }>('support/axial', {
        ...meta,
        action: 'prepare',
        proof: chain.proof,
        inputs: chain.result.inputs,
      })
      await request('support/commit', {
        ...meta,
        candidate: prepared.candidate,
        operation: crypto.randomUUID(),
      })
      await load('轴向条件已采用，工件、路径和安装位置不变')
    } catch (e) {
      resetChain()
      setBusy('')
      setError(textError(e) + ' 请重读已采用版。')
    }
  }
  function clearTrial(r = savedPath) {
    setTrial(undefined)
    setDraft(routeDraft(r))
    setCursor(r ? viewRoute(r) : { path: 'straight', distance: 32 })
  }
  function openRoute() {
    if (busy || proposal || !state) return
    setRestore(false)
    setError('')
    setNotice('')
    setAnalysis(undefined)
    setTab('route')
    choose(32)
    setSample(3)
    clearComparison()
    clearTrial()
    inspector.current?.scrollTo(0, 0)
  }
  useEffect(() => {
    if (tab !== 'route' && trial) clearTrial()
  }, [trial, tab])
  function resetDraft(r: Row) {
    setAngle(r.angle)
    setHeight(mm(r.height))
  }
  function choose(d: Diameter) {
    if ((tab === 'route' || tab === 'axial' || tab === 'stop' || tab === 'brief') && d !== 32) {
      if (busy) return
      setTab('path')
      clearTrial()
    }
    setDiameter(d)
    setSelection(none)
    if (current) resetDraft(current.rows[d])
  }
  async function load(message = '') {
    const id = ++epoch.current
    setBusy('load')
    setError('')
    try {
      const next = await request<Current>('support')
      if (epoch.current !== id) return
      crossCheck(next.rows, next.dev, next.instances)
      setState(next)
      bundle.reset()
      stop.reset()
      resetChain()
      clearTrial(next.route ?? next.routeReview)
      clearComparison()
      setProposal(undefined)
      setAnalysis(undefined)
      setOriginal(false)
      setDev(next.dev.toFixed(3))
      setLocked(next.locked)
      resetDraft(next.rows[diameter])
      setNotice(message)
      setSelection(none)
      setRestore(false)
    } catch (e) {
      if (id === epoch.current) setError(textError(e))
    } finally {
      if (id === epoch.current) setBusy('')
    }
  }
  useEffect(() => {
    void load()
  }, [])
  const saving = busy === 'load' || busy === 'save'
  useEffect(() => {
    if (tab !== 'head' && comparison) clearComparison()
  }, [tab, comparison])
  function invalidate(message = '') {
    if (saving) return
    const id = ++epoch.current
    if (proposal || busy === 'study')
      void request('support/interrupt', { client, epoch: id }).catch(() => {
        if (epoch.current === id) setError('停止请求未能确认，请重新读取已采用版。')
      })
    setBusy('')
    clearTrial()
    clearComparison()
    setProposal(undefined)
    setAnalysis(undefined)
    setError('')
    setNotice(message)
    setOriginal(false)
  }
  function cancel() {
    if (!state || saving) return
    invalidate('已取消，采用版未变')
    setDev(state.dev.toFixed(3))
    setLocked(state.locked)
    resetDraft(state.rows[diameter])
    setSelection(none)
  }
  function clearComparison() {
    setComparison(undefined)
    setPrior(false)
    setAcceptedRisk(false)
  }
  function headTab() {
    if (proposal || busy) return
    setTab('head')
    setNotice('')
    setRestore(false)
    inspector.current?.scrollTo(0, 0)
  }
  async function compareHead(rev: string, returnToBrief = false) {
    if (!state || busy || proposal) return
    const target = state.catalog.find((entry) => entry.revision === rev)
    if (!target) return
    headTab()
    clearComparison()
    setCommand('')
    setBusy('study')
    setError('')
    const id = ++epoch.current
    try {
      const result = await request<Comparison>('support/boundary', {
        client,
        epoch: id,
        base: state.revision,
        action: 'check',
        revision: rev,
        sha256: target.sha256,
      })
      if (id !== epoch.current) return
      if (
        result.before !== state.boundary.basis ||
        result.base !== state.revision ||
        result.boundary.pin.revision !== rev
      )
        throw Error('工位依据已变，请重新读取。')
      setComparison({ ...result, returnToBrief })
      const problem = diameters.find((k) => result.boundary.configs[k].blocked) ?? diameter
      choose(problem)
      const focus = result.boundary.configs[problem].shaft.findIndex((r) => r.status !== 'separate')
      setSample(focus < 0 ? 3 : focus)
      setNotice('')
    } catch (e) {
      if (id === epoch.current) setError(textError(e))
    } finally {
      if (id === epoch.current) setBusy('')
    }
  }
  async function calculateRoute(manual: boolean, condition?: string, custom?: typeof draft) {
    if (!state || busy || proposal) return
    const input = custom ?? draft
    const target = Number(condition ?? input.clearance)
    const valid = (x: number, max: number) => x >= 0.1 && x <= max && Number(x.toFixed(1)) === x
    if (
      !valid(target, 5) ||
      (manual && (!valid(Number(input.lift), 63.9) || !valid(Number(input.offset), 24)))
    ) {
      setError('净空 0.1–5，首抬 0.1–63.9，让位 0.1–24 mm。请按 0.1 mm 递增。')
      return
    }
    openRoute()
    setCommand('')
    setDraft(manual ? input : { ...routeDraft(), clearance: String(target) })
    const id = ++epoch.current
    setBusy('study')
    try {
      const result = await request<Trial>('support/route', {
        base: state.revision,
        client,
        epoch: id,
        action: 'check',
        clearance: target,
        ...(manual ? { lift: Number(input.lift), offset: Number(input.offset) } : {}),
      })
      if (epoch.current !== id) return
      if (
        result.base !== state.revision ||
        result.before !== state.boundary.basis ||
        result.result.clearance !== target
      )
        throw Error('工位或净空目标已变，请刷新后重查。')
      setTrial(result)
      setCursor(viewRoute(result.result))
      setDraft(routeDraft(result.result))
    } catch (e) {
      if (epoch.current === id) setError(textError(e))
    } finally {
      if (epoch.current === id) setBusy('')
    }
  }
  async function acceptRoute() {
    if (
      !state ||
      !trial ||
      busy ||
      tab !== 'route' ||
      !trial.result.detour.ok ||
      cursor.path !== 'detour'
    )
      return
    setBusy('save')
    const { clearance, lift, offset } = trial.result
    const meta = { base: state.revision, client, epoch: ++epoch.current }
    try {
      const result = await request<{ candidate: string }>('support/route', {
        ...meta,
        action: 'prepare',
        clearance,
        lift,
        offset,
        proof: trial.proof,
      })
      await request('support/commit', {
        ...meta,
        candidate: result.candidate,
        operation: crypto.randomUUID(),
      })
      await load('已采用绕让，检测头与两只座未变')
    } catch (e) {
      clearTrial()
      setBusy('')
      setError(textError(e) + ' 请重读采用版。')
    }
  }
  async function askTask(text: string) {
    const prior = bundle.trial
    if (!inTask || !state || busy || !text) return
    if (bundle.probe) {
      setError('正在查看反例，请回到所选方案再追问。')
      return
    }
    if (!prior?.task || !joint || bundle.compare) {
      setError(
        bundle.compare
          ? '请先切回所选方案，再按该方案追问。'
          : '手改已保留，请先比较方案，再按新条件追问。'
      )
      return
    }
    const id = ++epoch.current
    setError('')
    setNotice('')
    setBusy('study')
    bundle.setAck(false)
    try {
      const answer = await request<Reply>('support/dialogue', {
        client,
        epoch: id,
        base: state.revision,
        task: prior.task,
        proof: prior.proof,
        choice: joint.id,
        conditions: prior.result.context.requirements,
        changes: prior.result.context.amendment?.changes,
        text,
        pending: fragment,
      })
      if (epoch.current !== id) return
      if (
        answer.epoch !== id ||
        answer.proof !== prior.proof ||
        answer.task.stamp !== prior.task.stamp ||
        answer.base !== state.revision ||
        (answer.kind === 'trial' &&
          (answer.trial.task?.stamp !== prior.task.stamp ||
            answer.trial.base !== state.revision ||
            !answer.trial.result.rows.some((r) => r.id === answer.focus)))
      ) {
        throw Error('回复与当前任务不符，请刷新后重新接手。')
      }
      bundle.respond(text, answer)
      setCommand('')
      inspector.current?.scrollTo(0, 0)
    } catch (e) {
      if (epoch.current === id) setError(textError(e))
    } finally {
      if (epoch.current === id) setBusy('')
    }
  }
  function send() {
    if (inTask) {
      void askTask(command.trim())
      return
    }
    if (/^(?:先查|只查|检查)(?:Ø32)?(?:轴向|端面)?止挡$/i.test(command.replace(/[，。\s]/g, ''))) {
      if (tab === 'stop' && stopReady) {
        document.querySelector<HTMLFormElement>('#stop-form')?.requestSubmit()
      } else {
        openStop()
        setCommand('')
        if (stopReady) void checkStop(stopSeed)
      }
      return
    }
    if (/^(?:先查|只查|检查)(?:Ø32)?轴向尺寸链$/i.test(command.replace(/[，。\s]/g, ''))) {
      if (tab === 'axial' && axForm.current) {
        axForm.current.requestSubmit()
        return
      }
      openAxial()
      setCommand('')
      if (state?.route) void checkChain(carried ?? state.axial?.inputs ?? state.priorAxial ?? blank)
      return
    }
    const routeMatch =
      /^(?:目标)?净空(\d+(?:\.\d+)?)(?:mm|毫米)(?:先查|只查|检查)(?:Ø|直径)?32取轴绕让$/i.exec(
        command.replace(/[，。\s]/g, '')
      )
    if (routeMatch) {
      void calculateRoute(false, routeMatch[1])
      return
    }
    if (/取轴方案|比较|端面定位|中心定位|锁定让位|单程上限|余量优先|尽量少走/.test(command)) {
      void compareBrief(command.trim())
      return
    }
    if (trial) clearTrial()
    const match = /^(?:先查|只查|检查)检测头([AB])版?(?:的)?影响$/i.exec(
      command.replace(/[，。\s]/g, '')
    )
    if (match) {
      void compareHead(match[1].toUpperCase())
    } else {
      clearComparison()
      void study({ instruction: command.trim() })
    }
  }
  async function adopt() {
    if (!state || !comparison || busy || prior || (comparison.boundary.blocked && !acceptedRisk)) return
    const pin = comparison.boundary.pin
    if (pin.revision === 'BOX') return
    setBusy('save')
    setNotice('')
    setError('')
    const meta = { base: state.revision, client, epoch: ++epoch.current }
    try {
      const response = await request<{ candidate: string }>('support/boundary', {
        ...meta,
        action: 'prepare',
        revision: pin.revision,
        sha256: pin.sha256,
        proof: comparison.proof,
        accept_blocked: acceptedRisk,
      })
      await request('support/commit', {
        ...meta,
        candidate: response.candidate,
        operation: crypto.randomUUID(),
      })
      await load('已接收检测头 ' + pin.revision + '，支承座未变')
      if (comparison.returnToBrief) {
        setTab('brief')
        inspector.current?.scrollTo(0, 0)
      }
    } catch (e) {
      clearComparison()
      setBusy('')
      setError(textError(e) + ' 请重新读取已采用版。')
    }
  }
  async function study(payload: object) {
    if (!state || busy) return
    if (!dev.trim() || !Number.isFinite(Number(dev)) || Number(dev) < 0 || Number(dev) > 0.1) {
      setError('请输入 0 至 0.100 mm 的偏差上界')
      return
    }
    const id = ++epoch.current
    setNotice('')
    setError('')
    setBusy('study')
    setProposal(undefined)
    setAnalysis(undefined)
    setOriginal(false)
    try {
      const res = await request<Check | Preview>('support/study', {
        base: state.revision,
        epoch: id,
        client,
        dev: Number(dev),
        locked,
        ...payload,
      })
      if (id !== epoch.current || res.base !== state.revision) return
      crossCheck(res.analysis.current, res.analysis.dev)
      if (res.analysis.proposal) crossCheck(res.analysis.proposal, res.analysis.dev)
      if (res.action === 'preview') crossCheck(res.rows, res.dev, res.instances)
      setAnalysis(res.analysis)
      setDev(res.analysis.dev.toFixed(3))
      setLocked(res.analysis.locked)
      setCommand('')
      setTab('study')
      inspector.current?.scrollTo(0, 0)
      if (res.action === 'preview') {
        setProposal(res)
        const focus = (Number(res.changed[0]) || diameter) as Diameter
        setDiameter(focus)
        resetDraft(res.rows[focus])
        setSelection(none)
      } else {
        if (res.analysis.affected.length) choose(Number(res.analysis.affected[0]) as Diameter)
        setNotice('只查影响，模型未变')
      }
    } catch (e) {
      if (id === epoch.current) setError(textError(e))
    } finally {
      if (id === epoch.current) setBusy('')
    }
  }
  async function apply(undo = false) {
    if (!state || busy || (!undo && (!proposal || original))) return
    setBusy('save')
    setNotice('')
    setError('')
    try {
      const body = undo
        ? { restore: state.revision - 1, epoch: ++epoch.current }
        : { candidate: proposal!.candidate, epoch: proposal!.epoch }
      await request('support/commit', {
        base: state.revision,
        operation: crypto.randomUUID(),
        client,
        ...body,
      })
      await load(undo ? '已恢复到上一版，历史保留' : '已采用并保存')
    } catch (e) {
      setBusy('')
      setError(textError(e) + ' 请重新读取，确认保存结果。')
    }
  }
  if (!state || !current || !row)
    return (
      <div className="seat-loading">
        {brand}
        <p role="status">{error || '正在读取两种规格的三维支承座，首次打开需要重建…'}</p>
        {error && (
          <button className="secondary" onClick={() => load()}>
            重试
          </button>
        )}
      </div>
    )
  if (new URLSearchParams(location.search).has('compare'))
    return <Compare brand={brand} initial={state} suffix={suffix} />
  if (new URLSearchParams(location.search).has('incoming'))
    return <Incoming brand={brand} state={state} suffix={suffix} />
  const part = current.instances[diameter]
  const { study: path } = part.report
  const pathRow = path.samples[sample]
  const comparing = tab === 'head' ? comparison : undefined
  const shownHead = comparing && !prior ? comparing.boundary : current.boundary
  const headRows = shownHead.configs[diameter]
  const headRow = headRows.shaft[sample]
  const risk = diameters.filter((d) => current.boundary.configs[d].blocked)
  const visible = analysis && !proposal ? analysis.current : current.rows
  const active = visible[diameter]
  const grid = checkSection(diameter, active.angle, analysis?.dev ?? current.dev, active.height)
  const edited = Number(dev) !== state.dev || locked !== state.locked
  const same =
    state.route &&
    trial &&
    state.route.clearance === trial.result.clearance &&
    state.route.lift === trial.result.lift &&
    state.route.offset === trial.result.offset
  const hint = bundle.trial
    ? '联合试算'
    : bundle.dirty
      ? '委托待核'
      : stop.trial
        ? '只查止挡'
        : stop.dirty
          ? '止挡待核'
          : chain
            ? '只查尺寸链'
            : axDirty
              ? '尺寸待核'
              : trial
                ? '只查路径'
                : comparing
                  ? '比较中'
                  : proposal
                    ? '待采用'
                    : analysis
                      ? '只查结果'
                      : edited
                        ? '条件待复核'
                        : '已保存'
  const tabNames = {
    brief: '联合',
    study: '轴高复核',
    edit: '手动设计',
    path: '装卸检查',
    route: '取轴路径',
    axial: '尺寸链',
    stop: '止挡',
    head: '边界件',
  }
  const diff =
    analysis?.proposal && diameters.filter((d) => sum(analysis.proposal![d]) !== sum(state.rows[d]))
  const pending = !!proposal || busy === 'study'
  function showOriginal(value: boolean) {
    setOriginal(value)
    setSelection(none)
    resetDraft((value ? state! : proposal!).rows[diameter])
  }
  return (
    <div
      className="shell seats"
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !e.nativeEvent.isComposing) {
          if (briefEditing && !busy) {
            bundle.reset()
            setNotice(bundle.trial?.synced ? '已保留任务，工位未变' : '已取消联合试算，工位未变')
          } else if (stopEditing && !busy) {
            stop.reset()
            setNotice('已取消止挡试算，工位未变')
          } else if ((chain || axDirty) && !busy) {
            setCarry(undefined)
            resetChain()
            setNotice('已取消，工位未变')
          } else if (trial && !saving) {
            clearTrial()
            setNotice('已取消路径比较')
          } else if (comparison && !saving) {
            clearComparison()
            setNotice('已取消边界比较')
          } else if (pending) cancel()
          setRestore(false)
        }
      }}
    >
      <header>
        {brand}
        <span className="divide brand-divider" />
        <a
          className="seat-back"
          href={'./' + (suffix ? '?cpu' : '') + location.hash}
          title="返回三维工作台"
        >
          <ArrowLeft size={16} />
          工作台
        </a>
        <b>换型支承座</b>
        <code>{version(state.revision)}</code>
        <span className="seat-state">
          {!proposal &&
            !analysis &&
            !edited &&
            !comparing &&
            !trial &&
            !axDirty &&
            !chain &&
            !briefEditing &&
            !stopEditing && <CheckCheck size={16} />}
          {hint}
        </span>
        <div className="header-actions">
          <a
            className="incoming-link"
            href={'?support=1&incoming=1' + suffix}
            target="_blank"
            rel="noopener"
            title="在新页面试放外来 STEP，不改已采用版"
          >
            STEP 评估
          </a>
          <button
            className="icon-btn"
            title="撤销上次采用"
            aria-label="撤销上次采用"
            disabled={
              state.revision <= 1 ||
              !!busy ||
              pending ||
              !!comparing ||
              !!trial ||
              !!chain ||
              axDirty ||
              briefEditing ||
              stopEditing
            }
            onClick={() => setRestore(!restore)}
          >
            <Undo2 size={18} />
          </button>
          <button
            className="icon-btn"
            title="重新读取已采用版"
            aria-label="重新读取已采用版"
            disabled={!!busy || pending}
            onClick={() => load()}
          >
            <RefreshCw size={16} />
          </button>
          <a
            className="primary"
            href={'/api/projects/support/handoff/' + state.revision}
            title="仅导出已采用修订"
          >
            <Download size={16} />
            交接包
          </a>
        </div>
        {restore && (
          <div className="seat-restore">
            恢复到 {version(state.revision - 1)}，保留现有版本？
            <button className="secondary" onClick={() => setRestore(false)}>
              取消
            </button>
            <button className="primary" disabled={!!busy} onClick={() => apply(true)}>
              确认恢复
            </button>
          </div>
        )}
      </header>
      <div className="seat-body">
        <nav className="seat-tree" aria-label="工位与零件">
          <h3>
            <Layers3 size={17} />
            换型配置
          </h3>
          {diameters.map((d) => (
            <button key={d} aria-pressed={diameter === d} onClick={() => choose(d)}>
              <Box size={17} />
              <span>
                Ø{d} 支承座<small>{sum(current.rows[d])}</small>
              </span>
            </button>
          ))}
          <section>
            <h3>
              固定接口 <LockKeyhole size={14} />
            </h3>
            <button
              onClick={() => {
                setSelection({ slot: 'single', face: 'mount' })
                setInstalled(false)
                setTab('edit')
              }}
            >
              安装面 <span>Z = 30</span>
            </button>
            <button
              onClick={() => {
                setSelection({ slot: 'single', face: 'hole1' })
                setInstalled(false)
                setTab('edit')
              }}
            >
              紧固通孔 <span>2 × Ø6.6</span>
            </button>
          </section>
          <section>
            <h3>工位边界</h3>
            <button className="head-link" disabled={pending || saving} onClick={headTab}>
              {headName(state.boundary)} · 查看修订
            </button>
            <button
              onClick={() => {
                setInstalled(true)
                setTab('study')
              }}
            >
              显示工件与检测头
            </button>
            {current.stop && (
              <button className="head-link" disabled={pending || saving} onClick={openStop}>
                S01 · Ø{current.stop.spec.diameter} 止挡预案
              </button>
            )}
            {current.priorStop && <p className="out">原止挡预案已停用</p>}
            <p>基座、检测头和工件长度均为合成输入。</p>
            <details>
              <summary>设计依据与分工</summary>
              <p>
                按批换型。两个直径共用一个固定座无法保持同一轴高，整座更换能减少叠加误差。可调校准座待验证。
              </p>
              <p>机械组负责支承与换型。测量组确认头部与判废，控制组确认互锁和防错。</p>
              <p>自重经两斜面传向基座。拟用钢坯铣削后精磨。轴向定位、抗转、紧固与承载仍待检。</p>
            </details>
          </section>
          <a href={'?station=1' + suffix + location.hash}>打开截面试算</a>
        </nav>
        <SupportView
          part={part}
          boundary={shownHead}
          delta={comparing?.delta?.added ?? comparing?.delta?.removed}
          selection={selection}
          onSelect={setSelection}
          onCpu={setCpu}
          installed={installed}
          onToggle={() => setInstalled(!installed)}
          axial={joint ? bundle.pose : (recorded ?? axialPose)}
          axialTarget={
            joint && !bundle.compare ? bundle.report?.context.requirements.clearance : undefined
          }
          stop={
            (joint ? bundle.pin : undefined) ??
            stopPose ??
            (current.stop && diameter === 32 && installed && (tab === 'study' || tab === 'edit')
              ? { r: current.stop, dy: 0, dz: 0, slide: 0, risk: false, label: '定位' }
              : undefined)
          }
          seated={tab === 'stop' || !!(joint && bundle.pin)}
          sample={
            tab === 'brief'
              ? 0
              : tab === 'route' || tab === 'axial'
                ? 3
                : tab === 'stop'
                  ? 0
                  : tab === 'path' || tab === 'head'
                    ? sample
                    : null
          }
          motion={joint ? bundle.motion : motion}
          obstacle={tab === 'path' && obstacle}
        >
          {recorded && (
            <div className="route-view ax-coords brief-pose">
              已采用 · 折边极限
              <br />
              让位 {state.route?.offset} · 退销 {state.stop?.spec.stroke} mm
            </div>
          )}
          {joint && (
            <div className="route-view ax-coords brief-pose">
              {bundle.probe
                ? '反例 · 净空差 ' + bundle.probe.deficit + ' mm'
                : bundle.compare
                  ? bundle.compare === 'before'
                    ? '原动作改前'
                    : '原动作改后'
                  : joint.ok
                    ? '可选预案'
                    : '只查'}{' '}
              · 让位{' '}
              {bundle.probe?.offset ??
                (bundle.compare ? bundle.report?.impact?.original?.offset : joint.route.offset)}{' '}
              mm
              <br />
              {bundle.pose
                ? '极限轴端 Y ' +
                  Number(bundle.pose.endY.toFixed(4)) +
                  ' · 折边 Y ' +
                  Number(bundle.pose.foldY.toFixed(4))
                : bundle.pin
                  ? '首抬 ' + joint.route.lift + ' · 退销 ' + joint.stroke
                  : '路径第 ' + (joint.route.detour.limiting + 1) + ' 段 · 公称扫掠'}
            </div>
          )}
          {stopPose && (
            <div className="route-view ax-coords stop-coords">
              S01 · {stop.fixed ? '固定' : stop.trial ? '试算' : '已采用'} · {stopPose.label}
              <br />
              销端 Y {Number((stopPose.r.contactY + stopPose.slide).toFixed(2))}　轴端 Y{' '}
              {Number((stopPose.r.contactY + stopPose.dy).toFixed(2))} mm
              <br />
              轴心 Z {Number((stopPose.r.axis + stopPose.dz).toFixed(3))} mm
            </div>
          )}
          {axialPose && (
            <div className="route-view ax-coords">
              {extreme ? '最不利态' : '公称态'} · 轴心 Z 92 mm
              <br />
              轴端 Y {Number(axialPose.endY.toFixed(4))}　折边 Y {Number(axialPose.foldY.toFixed(4))} mm
            </div>
          )}
          {tab === 'route' && (
            <div className="route-view">
              {!report || cursor.path === 'straight'
                ? '原路径'
                : trial
                  ? '未采用'
                  : state.route
                    ? '已采用方案'
                    : '待重审'}{' '}
              · Ø32{' '}
              {motion
                ? (cursor.path === 'straight' ? '直上' : '绕让') +
                  ' · ΔY ' +
                  Number(motion.position[0].toFixed(3)) +
                  ' / ΔZ ' +
                  Number(motion.position[1].toFixed(3)) +
                  ' mm'
                : '+32 mm'}
              {motion?.blocked && <span className="route-touch"> · 触及折边</span>}
            </div>
          )}
          {tab === 'head' && (
            <div className="head-view">
              {comparing && !prior ? '未采用' : '当前'} · {headName(shownHead)} · +{pathRow.lift} mm
            </div>
          )}
          <div className="prompt-area">
            {error ? (
              <p className="seat-error" role="alert">
                {error}
              </p>
            ) : busy ? (
              <div className="seat-note" role="status">
                {busy === 'study' ? '正在复核条件与几何…' : '正在同步采用版…'}
              </div>
            ) : (
              notice && (
                <p className="seat-note" role="status">
                  {notice}
                </p>
              )
            )}
            <div className="composer">
              <div className="composer-main">
                <Sparkles className="spark" size={19} />
                <input
                  aria-label="工位设计委托"
                  value={command}
                  maxLength={160}
                  disabled={saving}
                  placeholder={
                    tab === 'brief'
                      ? inTask
                        ? fragment
                          ? '补充责任组和版本号'
                          : '追问当前任务，或试改一个条件'
                        : '说明 Ø32 端面定位、净空目标与行程偏好'
                      : tab === 'stop'
                        ? '先查端面止挡'
                        : tab === 'axial'
                          ? '先查轴向尺寸链'
                          : tab === 'route'
                            ? routeExample
                            : tab === 'head'
                              ? '先查检测头 ' +
                                (state.boundary.pin.revision === 'B' ? 'A' : 'B') +
                                ' 版影响'
                              : example
                  }
                  onChange={(e) => {
                    if (pending) invalidate()
                    if (stop.trial) stop.change()
                    if (inTask) {
                      setError('')
                      setNotice('')
                      bundle.setAck(false)
                    } else if (bundle.trial) bundle.edit({})
                    if (comparison) clearComparison()
                    if (trial) clearTrial()
                    setCommand(e.target.value)
                  }}
                  onKeyDown={(e) => {
                    if (
                      e.key === 'Enter' &&
                      !e.nativeEvent.isComposing &&
                      e.keyCode !== 229 &&
                      command.trim()
                    )
                      send()
                  }}
                />
                <button
                  className="send"
                  aria-label="发送委托"
                  disabled={!!busy || !command.trim()}
                  onClick={send}
                >
                  <ArrowUp size={18} />
                </button>
              </div>
              <div className="composer-meta">
                <span className="dot" />
                {inTask ? '本地追问 · mm' : '本地指令'}
                <i className="meta-divider" />
                {pending ? (
                  <button disabled={saving} onClick={cancel}>
                    {proposal ? '取消候选' : '停止试算'}
                  </button>
                ) : inTask ? (
                  <button
                    disabled={!!busy || !!command.trim()}
                    onClick={() => void askTask('当前工位采用的是什么')}
                  >
                    查采用版
                  </button>
                ) : (
                  <button
                    onClick={() =>
                      setCommand(
                        tab === 'brief'
                          ? briefExample
                          : tab === 'stop'
                            ? '先查端面止挡'
                            : tab === 'axial'
                              ? '先查轴向尺寸链'
                              : tab === 'route'
                                ? routeExample
                                : tab === 'head'
                                  ? '先查检测头 ' +
                                    (state.boundary.pin.revision === 'B' ? 'A' : 'B') +
                                    ' 版影响'
                                  : analysis
                                    ? '按建议试改'
                                    : example
                      )
                    }
                  >
                    填入示例
                  </button>
                )}
                <span className="scope-text">
                  {inTask
                    ? bundle.trial?.synced
                      ? '已存条件'
                      : '临时条件'
                    : selection.face === 'stopGuide' || selection.face === 'stopPin'
                      ? 'S01 · ' + faceNames[selection.face]
                      : tab === 'stop'
                        ? 'Ø32 · 端面止挡'
                        : selection.face === 'head'
                          ? headName(shownHead) + ' · 受保护'
                          : 'Ø' +
                            diameter +
                            ' · ' +
                            (selection.face === 'part' ? '支承座' : faceNames[selection.face])}
                </span>
              </div>
            </div>
          </div>
        </SupportView>
        <div className="seat-panel">
          <div className="seat-tabs">
            {(['brief', 'study', 'edit', 'path', 'route', 'axial', 'stop', 'head'] as const).map((t) => (
              <button
                key={t}
                aria-pressed={tab === t}
                disabled={
                  saving ||
                  ((t === 'head' || t === 'route' || t === 'axial' || t === 'stop' || t === 'brief') &&
                    pending) ||
                  ((tab === 'head' ||
                    tab === 'route' ||
                    tab === 'axial' ||
                    tab === 'stop' ||
                    tab === 'brief') &&
                    !!busy)
                }
                onClick={() => {
                  if (t === 'brief') {
                    if (tab !== 'brief') openBrief()
                    return
                  }
                  if (t === 'stop') {
                    if (tab !== 'stop') openStop()
                    return
                  }
                  if (t === 'axial') {
                    if (tab !== 'axial') openAxial()
                    return
                  }
                  if (t === 'route') {
                    if (tab !== 'route') openRoute()
                    return
                  }
                  if (t !== 'head' && comparison) {
                    clearComparison()
                    setNotice('已退出边界比较')
                  }
                  setTab(t)
                  inspector.current?.scrollTo(0, 0)
                }}
              >
                {tabNames[t]}
              </button>
            ))}
          </div>
          {risk.length > 0 && (
            <div className="head-warning">
              <CircleAlert size={15} />
              {current.route ? (
                '已用绕让 · Ø32 直上受阻'
              ) : current.routeRetired ? (
                '旧路径停用 · Ø32 直上受阻'
              ) : (
                <>
                  {current === state ? '采用版' : '候选'} · {risk.map((d) => 'Ø' + d).join('、')}{' '}
                  装卸受阻
                </>
              )}
              {tab !== 'route' && !comparing && (
                <button className="route-go" onClick={openRoute} disabled={pending || saving}>
                  {current.route ? '查看路径' : '试算绕让'}
                </button>
              )}
            </div>
          )}
          <div className="seat-inspector" ref={inspector}>
            {proposal && (
              <section className="seat-review">
                <strong>待采用 · {proposal.label}</strong>
                {proposal.changed.map((k) => {
                  const d = Number(k) as Diameter
                  return (
                    <p key={k}>
                      Ø{d}　{sum(state.rows[d])} → {sum(proposal.rows[d])}
                    </p>
                  )
                })}
                <p>
                  {diameters
                    .filter((d) => !proposal.changed.includes(String(d)))
                    .map((d) => 'Ø' + d + ' 定义不变。')}
                  安装面与孔位不动。
                </p>
                <div className="seat-switch">
                  <button aria-pressed={original} onClick={() => showOriginal(true)}>
                    原版
                  </button>
                  <button aria-pressed={!original} onClick={() => showOriginal(false)}>
                    候选
                  </button>
                </div>
              </section>
            )}
            {tab === 'brief' ? (
              <>
                <DesignTasks
                  key={state.revision + '-' + String(briefEditing)}
                  base={state.revision}
                  task={bundle.task}
                  trial={bundle.trial}
                  editing={briefEditing}
                  available={state.boundary.pin.revision === 'B'}
                  busy={!!busy || unfinished}
                  start={compareBrief}
                  save={keepTask}
                />
                {inTask && (
                  <TaskDiscussion
                    turns={bundle.turns}
                    busy={!!busy}
                    dirty={bundle.dirty}
                    blocked={!!command.trim() || !!bundle.compare || !!bundle.probe}
                    comparing={!!bundle.probe}
                    toggle={() => {
                      setError('')
                      bundle.toggleProbe()
                    }}
                    ask={askTask}
                    undo={bundle.undoTurn}
                    dismiss={bundle.dismissTurn}
                  />
                )}
                <BriefPanel
                  study={bundle}
                  available={state.boundary.pin.revision === 'B'}
                  prior={state.brief}
                  busy={!!busy}
                  adopted={stopReady ? state.axial?.inputs : undefined}
                  sample={state.axialExamples.end}
                  same={!!joint?.stop && joint.stop.basis === state.stop?.basis}
                  openHead={() => compareHead('B', true)}
                  submit={compareBrief}
                />
              </>
            ) : tab === 'stop' ? (
              <StopPanel
                key={state.revision + '-' + stop.generation}
                ready={stopReady}
                retired={!!state.priorStop}
                report={stopReport}
                initial={stopSeed}
                study={stop}
                busy={!!busy}
                check={checkStop}
                axial={openAxial}
                route={state.route}
              />
            ) : tab === 'axial' ? (
              <>
                {state.axial?.inputs.datum === 'end' && !axDirty && !chain && (
                  <section className="stop-jump">
                    <button disabled={!!busy} className="secondary" onClick={openStop}>
                      {state.stop ? '查看止挡预案' : '设计端面止挡'}
                    </button>
                  </section>
                )}
                <AxialPanel
                  key={state.revision + '-' + axReset}
                  form={axForm}
                  examples={state.axialExamples}
                  route={state.route}
                  initial={carried ?? state.axial?.inputs ?? state.priorAxial ?? blank}
                  report={chainReport}
                  preview={!!chain}
                  retired={!!state.priorAxial}
                  extreme={extreme}
                  dirty={axDirty}
                  setExtreme={setExtreme}
                  change={() => {
                    setAxDirty(true)
                    setChain(undefined)
                    setExtreme(false)
                    setNotice('')
                    setError('')
                  }}
                  check={checkChain}
                  tryMove={(offset) => {
                    if (chainReport)
                      setCarry({
                        base: state.revision,
                        offset,
                        boundary: state.boundary.basis,
                        inputs: chainReport.inputs,
                      })
                    void calculateRoute(true, undefined, {
                      ...routeDraft(state.route),
                      offset: String(offset),
                    })
                  }}
                  openRoute={openRoute}
                  busy={!!busy}
                />
              </>
            ) : tab === 'route' ? (
              <RoutePanel
                available={state.boundary.pin.revision === 'B'}
                selectB={() => compareHead('B')}
                draft={draft}
                edit={(v) => {
                  clearTrial()
                  setDraft(v)
                  setNotice('')
                  setError('')
                }}
                calculate={calculateRoute}
                report={report}
                trial={!!trial}
                retired={state.routeRetired}
                cursor={cursor}
                move={setCursor}
                busy={!!busy}
              />
            ) : tab === 'head' ? (
              <BoundaryPanel
                current={state.boundary}
                comparison={comparing}
                catalog={state.catalog}
                prior={prior}
                showPrior={(v) => {
                  setPrior(v)
                  setSelection(none)
                }}
                d={diameter}
                select={choose}
                sample={sample}
                setSample={setSample}
                selectHead={() => setSelection({ slot: 'single', face: 'head' })}
                compare={compareHead}
                disabled={!!busy || !!proposal}
              />
            ) : tab === 'study' ? (
              <>
                <section>
                  <h3>
                    <SlidersHorizontal size={16} />
                    工艺条件
                  </h3>
                  <div className="seat-field">
                    <label htmlFor="deviation">交线偏差 ±</label>
                    <input
                      type="number"
                      id="deviation"
                      min="0"
                      max="0.1"
                      step="0.001"
                      value={dev}
                      disabled={saving}
                      onChange={(e) => {
                        invalidate()
                        setDev(e.target.value)
                      }}
                    />
                    mm
                  </div>
                  <div className="seat-row">
                    <label>
                      <input
                        type="checkbox"
                        checked={locked}
                        disabled={saving}
                        onChange={(e) => {
                          invalidate()
                          setLocked(e.target.checked)
                        }}
                      />
                      锁定共角
                    </label>
                    <button
                      className="secondary"
                      disabled={!!busy || !!proposal}
                      onClick={() => study({ action: 'check' })}
                    >
                      只查影响
                    </button>
                  </div>
                </section>
                <section>
                  <h3>
                    {analysis && !proposal
                      ? '影响分析'
                      : proposal && !original
                        ? '候选轴高'
                        : '已采用轴高'}
                    <small>目标 60 ± 0.10 mm</small>
                  </h3>
                  <Results rows={visible} d={diameter} select={choose} />
                  {analysis && !proposal ? (
                    <div className="seat-conclusion">
                      {!active.ok && grid.low <= grid.high && !grid.grid && (
                        <p>
                          Ø{diameter} 保持 {active.angle}° 时，交线高允许区间为 {grid.low.toFixed(6)} 至{' '}
                          {grid.high.toFixed(6)} mm，区间内没有 0.01 mm 网格点。
                        </p>
                      )}
                      {analysis.proposal ? (
                        <>
                          {diff?.length ? (
                            <p>
                              建议{diff.length === 1 ? '只改' : '调整'}
                              {diff
                                .map((d) => ' Ø' + d + ' 至 ' + sum(analysis.proposal![d]))
                                .join('、')}
                              。{diff.length === 1 ? '另一规格可保留。' : ''}
                            </p>
                          ) : (
                            <p>现有几何满足这组条件。</p>
                          )}
                          <button
                            className="primary"
                            disabled={
                              !!busy ||
                              (!diff?.length &&
                                analysis.dev === state.dev &&
                                analysis.locked === state.locked)
                            }
                            onClick={() => study({ action: 'preview' })}
                          >
                            {diff?.length ? '生成三维候选' : '试用新条件'}
                          </button>
                        </>
                      ) : (
                        <p className="out">
                          {analysis.locked
                            ? '已锁定共角，四个夹角均不能同时满足两种规格。'
                            : '给定范围内没有可行组合。'}
                          请复核工艺偏差或支承原理。
                        </p>
                      )}
                      <details>
                        <summary>比较四种夹角</summary>
                        <table>
                          <thead>
                            <tr>
                              <th>夹角</th>
                              <th>Ø20</th>
                              <th>Ø32</th>
                            </tr>
                          </thead>
                          <tbody>
                            {angles.map((a) => (
                              <tr key={a}>
                                <td>{a}°</td>
                                {diameters.map((d) => {
                                  const x = analysis.choices[a][d]
                                  return <td key={d}>{x.ok ? mm(x.height) + ' mm' : x.reason}</td>
                                })}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </details>
                    </div>
                  ) : (
                    <p>
                      按交线偏差 ±{current.dev.toFixed(3)} mm 复核。每个规格采用 8 组极值，按批次换座。
                    </p>
                  )}
                </section>
                <section>
                  <h3>
                    Ø{diameter} 接触横距<small>5.50 – 12.00 mm</small>
                  </h3>
                  <p>
                    {active.xMin.toFixed(4)} – {active.xMax.toFixed(4)} mm · {active.reason}
                  </p>
                  <p>轴径 ±0.10 mm，半角 ±0.020°。刚性、自重落座，限 Y = 0 截面。</p>
                </section>
              </>
            ) : tab === 'edit' ? (
              <>
                <section>
                  <h3>
                    Ø{diameter} 支承座<small>手动试改</small>
                  </h3>
                  <div className="seat-field">
                    <label htmlFor="angle">内夹角</label>
                    <select
                      id="angle"
                      value={angle}
                      disabled={saving}
                      onChange={(e) => {
                        invalidate()
                        setAngle(+e.target.value)
                      }}
                    >
                      {angles.map((a) => (
                        <option key={a} value={a}>
                          {a}°
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="seat-field">
                    <label htmlFor="height">交线高 Z</label>
                    <input
                      type="number"
                      id="height"
                      value={height}
                      step=".01"
                      disabled={saving}
                      onChange={(e) => {
                        invalidate()
                        setHeight(e.target.value)
                      }}
                    />
                    mm
                  </div>
                  <p>
                    以总装基准为准，步距 0.01 mm。当前偏差 ±{dev} mm，{locked ? '锁定共角' : '允许分角'}
                    。
                  </p>
                  <button
                    className="primary"
                    disabled={!!busy || !height || !!proposal}
                    onClick={() =>
                      study({ action: 'manual', manual: { diameter, angle, height: Number(height) } })
                    }
                  >
                    试改 Ø{diameter}
                  </button>
                </section>
                <section>
                  <h3>STEP 独立读回</h3>
                  <p>
                    实测 {sum(row)}。零件原点位于总装 (0, 14, 30)
                    mm，坐标轴同向。交线是斜面的延长线，位于退刀槽内。
                  </p>
                  <p>
                    贴合面积 {part.report.mountArea.toFixed(2)} mm²。两个通孔中心位于 (±23,
                    0)，仅用于紧固。
                  </p>
                  <button
                    className="secondary"
                    onClick={() => {
                      setSelection({ slot: 'single', face: 'slope' })
                      setInstalled(false)
                    }}
                  >
                    定位到两侧斜面
                  </button>
                  <p>切换参数会重建轮廓，保留底面与孔位。复装精度和实际加工能力待检。</p>
                </section>
              </>
            ) : (
              <>
                <section>
                  <h3>
                    轴件取出{' '}
                    <small>
                      {current.route && diameter === 32 ? '原直上 · 非采用路径' : '沿总装 +Z'}
                    </small>
                  </h3>
                  <div className="seat-row">
                    <label>
                      <input
                        type="checkbox"
                        checked={obstacle}
                        onChange={(e) => setObstacle(e.target.checked)}
                      />
                      加入模拟邻件
                    </label>
                    <b>+{pathRow.lift} mm</b>
                  </div>
                  <div className="seat-samples">
                    {path.samples.map((r, i) => (
                      <button
                        key={i}
                        className={obstacle && r.obstacle.volume ? 'out' : ''}
                        aria-pressed={sample === i}
                        onClick={() => setSample(i)}
                      >
                        {r.lift}
                      </button>
                    ))}
                  </div>
                  <p>
                    支承座
                    {pathRow.seat.status === 'contact'
                      ? '与轴接触'
                      : '间隙 ' + pathRow.seat.gap.toFixed(6) + ' mm'}
                    。{headName(shownHead)} 间隙 {mm(headRow.gap)} mm。
                  </p>
                  {headRow.status !== 'separate' && (
                    <p className="out">
                      检测头与轴件
                      {headRow.volume ? '干涉，交叠 ' + headRow.volume.toFixed(3) + ' mm³' : '接触'}。
                    </p>
                  )}
                  {pathRow.seat.gap > 0 && pathRow.seat.boxOverlap && <p>包围盒重叠，实体分离。</p>}
                  {obstacle && (
                    <p className={pathRow.obstacle.volume ? 'out' : ''}>
                      {pathRow.obstacle.volume
                        ? '中途干涉，交叠 ' + pathRow.obstacle.volume.toFixed(3) + ' mm³'
                        : '当前位姿与邻件分离'}
                      。虚线为邻件轮廓。
                    </p>
                  )}
                </section>
                <section>
                  <h3>支承座换型</h3>
                  <p>
                    先移开轴件和紧固件。座沿 +Z 抬起 4 mm，再沿 −Y 抽出。下表为座与合成边界的间隙，单位
                    mm。
                  </p>
                  <table>
                    <thead>
                      <tr>
                        <th>ΔY</th>
                        <th>ΔZ</th>
                        <th>基座</th>
                        <th>检测头</th>
                      </tr>
                    </thead>
                    <tbody>
                      {path.changeover.map((r, i) => (
                        <tr key={r.dy + '-' + r.dz}>
                          <td>{r.dy}</td>
                          <td>{r.dz}</td>
                          <td>{mm(r.base.gap)}</td>
                          <td>{mm(headRows.seat[i].gap)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p>仅检查离散位姿。连续扫掠、抓手和真实检测头仍待检。</p>
                </section>
              </>
            )}
            <section>
              <details>
                <summary>版本记录 · {version(state.revision)}</summary>
                {state.history.map((r) => (
                  <p key={r.revision}>
                    {version(r.revision)}　{r.label}
                  </p>
                ))}
              </details>
            </section>
          </div>
          {briefEditing && tab === 'brief' && (
            <div className="joint-accept">
              {bundle.probe && <p className="review-note">只看行程反例，未改变任务或采用版。</p>}
              {bundle.compare && <p className="review-note">查看原动作中，切回所选方案后可采用。</p>}
              {joint?.ok && bundle.trial?.synced !== false && !bundle.compare && (
                <label className="brief-check">
                  <input
                    type="checkbox"
                    checked={bundle.ack}
                    disabled={!!busy || unfinished}
                    onChange={(e) => bundle.setAck(e.target.checked)}
                  />
                  一次采用路径、端面链和止挡预案，紧固与驱动待核
                </label>
              )}
              <div className="seat-accept">
                <button
                  className="secondary"
                  disabled={!!busy}
                  onClick={() => {
                    bundle.reset()
                    setError('')
                    setNotice(bundle.trial?.synced ? '已保留任务，工位未变' : '已取消联合试算，工位未变')
                  }}
                >
                  {bundle.trial?.synced ? '关闭任务' : '取消联合试算'}
                </button>
                <button
                  className="primary"
                  disabled={
                    !!busy ||
                    !!bundle.compare ||
                    unfinished ||
                    !joint?.ok ||
                    bundle.trial?.synced === false ||
                    !bundle.ack ||
                    joint.stop?.basis === state.stop?.basis
                  }
                  onClick={saveBrief}
                >
                  采用联合预案
                </button>
              </div>
            </div>
          )}
          {stopEditing && tab === 'stop' && (
            <div className="seat-accept">
              <button
                className="secondary"
                disabled={!!busy}
                onClick={() => {
                  stop.reset()
                  setNotice('已取消止挡试算，工位未变')
                  setError('')
                }}
              >
                取消止挡试算
              </button>
              <button
                className="primary"
                disabled={
                  !!busy ||
                  !stop.ack ||
                  stop.fixed ||
                  !stop.trial?.result.ok ||
                  state.stop?.basis === stop.trial?.result.basis
                }
                onClick={saveStop}
              >
                采用止挡预案
              </button>
            </div>
          )}
          {(chain || axDirty) && tab === 'axial' && (
            <div className="seat-accept">
              <button
                className="secondary"
                disabled={!!busy}
                onClick={() => {
                  setCarry(undefined)
                  resetChain()
                  setNotice('已取消，工位未变')
                }}
              >
                取消核对
              </button>
              <button
                className="primary"
                disabled={
                  !!busy || !chain?.result.ok || !extreme || chain?.result.basis === state.axial?.basis
                }
                onClick={saveChain}
              >
                采用尺寸链
              </button>
            </div>
          )}
          {trial && tab === 'route' && (
            <div className="seat-accept">
              <button
                className="secondary"
                disabled={saving}
                onClick={() => {
                  clearTrial()
                  setNotice('已取消，工位未变')
                }}
              >
                取消试算
              </button>
              <button
                className="primary"
                disabled={!!busy || !trial.result.detour.ok || cursor.path === 'straight' || !!same}
                onClick={acceptRoute}
              >
                {same ? '已采用该路径' : '采用绕让'}
              </button>
            </div>
          )}
          {comparing && (
            <div className="seat-accept head-apply">
              {comparing.boundary.blocked && (
                <label className="head-consent">
                  <input
                    type="checkbox"
                    checked={acceptedRisk}
                    disabled={saving}
                    onChange={(e) => setAcceptedRisk(e.target.checked)}
                  />
                  仅接收边界，保持装卸受阻
                </label>
              )}
              <button
                className="secondary"
                disabled={saving}
                onClick={() => {
                  clearComparison()
                  setSelection(none)
                  setNotice('已取消，工位未变')
                }}
              >
                取消比较
              </button>
              <button
                className="primary"
                disabled={saving || prior || (comparing.boundary.blocked && !acceptedRisk)}
                onClick={adopt}
              >
                采用检测头 {comparing.boundary.pin.revision}
              </button>
            </div>
          )}
          {proposal && (
            <div className="seat-accept">
              <button className="secondary" onClick={cancel} disabled={saving}>
                取消
              </button>
              <button className="primary" disabled={saving || original} onClick={() => apply()}>
                采用修改
              </button>
            </div>
          )}
        </div>
      </div>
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
          <CircleAlert size={14} />
          合成边界 · 仅供评审
          <i />
          mm
        </span>
      </footer>
    </div>
  )
}
