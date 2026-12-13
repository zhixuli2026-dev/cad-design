import { useState } from 'react'
import { GitCompareArrows } from 'lucide-react'
import { version } from './model'
import { motionAt, viewRoute } from './RoutePanel'
import type { Route } from './RoutePanel'
import type { Axial, Input } from './AxialPanel'
import type { StopReport } from './StopPanel'
import { AllowanceEditor, Effects, origin, changesFor } from './AllowanceEditor'
import type { Amendment, Changes, CompareView, Edits, Impact } from './AllowanceEditor'
import type { TaskRef, Saved } from './DesignTasks'
import type { Exchange, Reply } from './TaskDiscussion'
import './brief.css'

export const briefExample = '别改两只座和检测头，Ø32 端面定位，净空至少 1 mm，尽量少走，先给我比较'
type Name = 'nominal' | 'short' | 'margin' | 'previous' | 'repair'
type View = 'fold' | 'pin' | 'path'
type Preference = 'short' | 'margin'
export type Conditions = {
  clearance: number
  preference: Preference
  sample: boolean
  maximum: number | null
  offset: number | null
  stroke: number | null
}
export type Review = Conditions & { changes?: Changes }
type Context = {
  amendment?: Amendment
  base: number
  requirements: Conditions
  source: 'unknown' | 'sample' | 'adopted' | 'revised'
  previousDatum: 'center' | 'end' | null
  inputs: Input
  diameter: number
  foot: number
  hardware: 'proposal' | 'prior' | 'adopted'
  previous: { lift: number; offset: number; stroke: number | null } | null
}
type Metrics = {
  id: Name
  ok: boolean
  issues: string[]
  stroke: number
  reserve: number | null
  limiting: 'path' | 'axial' | 'stop'
  gaps: { path: number; axial?: number; stop?: number }
}
type Row = Metrics & { route: Route; chain: Axial | null; stop: StopReport | null }
export type Decision = {
  task?: TaskRef
  impact?: Impact
  choice: Name
  best: Name
  context: Context
  rows: (Metrics & { travel: number; route: { offset: number; lift: number } })[]
}
export type BriefTrial = {
  task?: TaskRef
  synced?: boolean
  base: number
  proof: string
  result: {
    context: Context
    impact?: Impact
    rows: Row[]
    best: Name | null
    minimumOffset: number | null
  }
}
const fields = { clearance: '目标净空', maximum: '单程上限', offset: '锁定让位', stroke: '锁定退销' }
const names = {
  nominal: '公称线',
  short: '短行程',
  margin: '留余量',
  previous: '原动作',
  repair: '只改让位',
}
const limits = { path: '原工位扫掠', axial: '折边极限', stop: '止挡间隙' }
const stages = ['首抬', '让位', '上提', '回中']
const objects = { head: '检测头', seat: '座', base: '基座' }
const views = { fold: '折边极限', pin: '首抬与销', path: '路径瓶颈' }
const rows = Object.keys(fields) as (keyof typeof fields)[]
const fmt = (v?: number | null) => (v == null ? '—' : Number(v.toFixed(4)))
const draftFor = (c?: Conditions) => ({
  edits: {} as Edits,
  clearance: String(c?.clearance ?? ''),
  maximum: String(c?.maximum ?? ''),
  offset: String(c?.offset ?? ''),
  stroke: String(c?.stroke ?? ''),
  preference: c?.preference ?? 'short',
  sample: c?.sample ?? false,
})
const label = (row: { id: Name }, cond: Conditions) =>
  cond.offset != null && row.id !== 'previous'
    ? row.id === 'margin'
      ? '多退销'
      : '定让位'
    : names[row.id]
export function useBrief() {
  const [trial, setTrial] = useState<BriefTrial>()
  const [task, setTask] = useState<TaskRef>()
  const [turns, setTurns] = useState<Exchange[]>([])
  const [backup, setBackup] = useState<{ trial: BriefTrial; choice: Name }>()
  const [inspecting, inspect] = useState(false)
  const probe = inspecting ? turns.at(-1)?.probe : undefined
  function forget() {
    inspect(false)
    setTurns([])
    setBackup(undefined)
  }
  const [draft, setDraft] = useState(draftFor())
  const [dirty, setDirty] = useState(false)
  const [selected, select] = useState<Name>('nominal')
  const [view, setView] = useState<View>('fold')
  const [ack, setAck] = useState(false)
  const [compare, setCompare] = useState<CompareView>()
  function show(mode?: CompareView) {
    inspect(false)
    setAck(false)
    setCompare(mode)
    setView('fold')
  }
  const report = trial?.result
  const current = report?.rows.find((r) => r.id === selected)
  function reset() {
    forget()
    setTask(undefined)
    setTrial(undefined)
    setCompare(undefined)
    setDirty(false)
    setAck(false)
    setDraft(draftFor())
    setView('fold')
  }
  function edit(value: Partial<typeof draft>) {
    setCompare(undefined)
    forget()
    setDraft((d) => ({ ...d, ...value }))
    setTrial(undefined)
    setDirty(true)
    setAck(false)
  }
  function receive(t: BriefTrial, focus?: Name) {
    setCompare(undefined)
    forget()
    setTask(t.task)
    setTrial(t)
    const edits: Edits = {}
    for (const item of t.result.context.amendment?.changes.links ?? []) {
      edits[item.key] =
        'withdraw' in item
          ? { withdraw: true, low: '', high: '', owner: '', reference: '' }
          : {
              withdraw: false,
              low: String(item.low),
              high: String(item.high),
              owner: item.owner,
              reference: item.reference,
            }
    }
    setDraft({ ...draftFor(t.result.context.requirements), edits })
    setDirty(false)
    setAck(false)
    const first = t.result.rows.find((r) => r.id === (focus ?? t.result.best)) ?? t.result.rows[0]
    select(first.id)
    setView(first.chain?.worst ? 'fold' : 'path')
  }
  function respond(text: string, reply: Reply) {
    if (!trial || !current) return
    const { kind, message, details, pending } = reply
    const entry: Exchange = { text, kind, message, details, pending, probe: reply.probe }
    inspect(false)
    if (reply.kind === 'trial') {
      receive(reply.trial, reply.focus)
      setBackup({ trial, choice: current.id })
      entry.delta = reply.delta
      entry.carried = reply.carried
    }
    setTurns([...turns.slice(-4), entry])
    setAck(false)
  }
  function pick(r: Row) {
    inspect(false)
    if (r.id !== selected) setTurns([])
    select(r.id)
    setCompare(undefined)
    setAck(false)
    if ((view === 'fold' && !r.chain?.worst) || (view === 'pin' && !r.stop))
      setView(r.chain?.worst ? 'fold' : 'path')
  }
  const pose =
    probe?.pose ??
    (compare && report?.impact?.original?.[compare]) ??
    (current && view === 'fold' ? current.chain?.worst : undefined)
  const pin =
    current && view === 'pin' && current.stop
      ? {
          r: current.stop,
          dy: 0,
          dz: current.route.lift,
          slide: current.stroke,
          risk: !current.stop.legs[0].ok,
          label: '首抬',
        }
      : undefined
  const path = current?.route.detour
  const leg = path?.segments[path.limiting]
  const motion =
    current && view === 'path' && leg
      ? {
          ...motionAt(current.route, viewRoute(current.route)).motion,
          position: leg.focus.point,
          blocked: !leg.ok,
        }
      : undefined
  return {
    trial,
    task,
    turns,
    respond,
    probe,
    toggleProbe: () => {
      show()
      inspect(!inspecting)
    },
    undoTurn: backup ? () => receive(backup.trial, backup.choice) : undefined,
    dismissTurn: () => setTurns([]),
    stored: (data: Saved) => {
      forget()
      setTask(data.ref)
      setAck(false)
      setTrial((t) => (t ? { ...t, proof: data.proof, task: data.ref, synced: true } : undefined))
    },
    dirty,
    report,
    current,
    view,
    compare,
    show,
    setView: (v: View) => {
      inspect(false)
      setCompare(undefined)
      setView(v)
    },
    ack,
    setAck,
    draft,
    edit,
    receive,
    pick,
    reset,
    pose,
    pin,
    motion,
    leg,
  }
}
type Study = ReturnType<typeof useBrief>

export function BriefPanel({
  study,
  available,
  adopted,
  sample,
  same,
  busy,
  prior,
  openHead,
  submit,
}: {
  study: Study
  available: boolean
  adopted?: Input
  sample: Input
  same: boolean
  busy: boolean
  prior: Decision | null
  openHead: () => void
  submit: (conditions: Review | string) => void
}) {
  const { report, current, draft, edit, leg, view, setView } = study
  const ctx = report?.context
  const known = !!adopted
  const pending = !!Object.keys(draft.edits).length
  const incomplete = ctx?.inputs.links.length !== 3
  if (!available)
    return (
      <section className="brief-empty">
        <h3>
          <GitCompareArrows size={16} /> 取轴联合方案
        </h3>
        <p>保护两只座与安装硬点。需先由工程师接收检测头 B，才能比较 Ø32 轴的绕让、端面偏差和止挡。</p>
        <button className="secondary" disabled={busy} onClick={openHead}>
          先核对检测头 B
        </button>
      </section>
    )
  const conditions = (): Review => ({
    changes: changesFor(draft.edits),
    clearance: Number(draft.clearance),
    maximum: draft.maximum === '' ? null : Number(draft.maximum),
    offset: draft.offset === '' ? null : Number(draft.offset),
    stroke: draft.stroke === '' ? null : Number(draft.stroke),
    preference: draft.preference,
    sample: draft.sample && !known,
  })
  return (
    <div className="brief-ui">
      <section>
        <h3>
          <GitCompareArrows size={16} /> 取轴联合方案 <small>Ø32 · +Y 端面</small>
        </h3>
        <p>
          保护检测头 B、两只座及安装位置。
          {pending
            ? study.trial?.synced
              ? '分项已存入任务，尚未采用。'
              : '试改未保存，沿用未改项。'
            : known
              ? '沿用当前端面偏差。'
              : draft.sample
                ? '使用合成偏差试算。'
                : '需补充折边、行程与端面定位偏差。'}
        </p>
        {!report && prior && !study.dirty && (
          <div className="brief-prior">
            <b>已采用 · {label({ id: prior.choice }, prior.context.requirements)}</b>
            <p>
              来自 {version(prior.context.base)}，首选{' '}
              {label({ id: prior.best }, prior.context.requirements)}。净空目标{' '}
              {prior.context.requirements.clearance} mm。
            </p>
            {prior.task && (
              <p className="adopted-task">
                任务 · {prior.task.title} · 第 {prior.task.version} 版
              </p>
            )}
            {prior.rows.map((r) => (
              <div key={r.id}>
                <span>{label(r, prior.context.requirements)}</span>
                <span>单程 {r.travel}</span>
                <span>{r.ok ? '余量 ' + fmt(r.reserve) : '未通过'}</span>
              </div>
            ))}
            <button
              className="head-file"
              disabled={busy}
              onClick={() => edit({ ...draftFor(prior.context.requirements), sample: false })}
            >
              沿用目标再比较
            </button>
          </div>
        )}
        {!report && prior?.impact && prior.context.amendment && !study.dirty && (
          <Effects
            amendment={prior.context.amendment}
            impact={prior.impact}
            inputs={prior.context.inputs}
            adopted={prior.rows.find((r) => r.id === prior.choice)?.reserve ?? undefined}
          />
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            submit(conditions())
          }}
        >
          <div className="brief-fields">
            {rows.map((k) => (
              <label key={k}>
                {fields[k]}
                <input
                  disabled={busy}
                  value={draft[k]}
                  required={k === 'clearance'}
                  type="number"
                  step="0.1"
                  min={k === 'clearance' || k === 'offset' ? 0.1 : 0}
                  max={{ clearance: 5, maximum: 200, offset: 24, stroke: 12 }[k]}
                  placeholder={k === 'clearance' ? 'mm' : k === 'maximum' ? '不限' : '不锁'}
                  onChange={(e) => edit({ [k]: e.target.value })}
                />
              </label>
            ))}
          </div>
          <AllowanceEditor
            seed={adopted ?? (draft.sample ? sample : undefined)}
            known={known}
            edits={draft.edits}
            busy={busy}
            review={!!report}
            set={(edits) =>
              edit({
                ...(prior && !draft.clearance && !study.dirty
                  ? { ...draftFor(prior.context.requirements), sample: false }
                  : {}),
                edits,
              })
            }
          />
          <div className="brief-controls">
            <select
              value={draft.preference}
              disabled={busy}
              aria-label="比较偏好"
              onChange={(e) => edit({ preference: e.target.value as Preference })}
            >
              <option value="short">行程优先</option>
              <option value="margin">余量优先</option>
            </select>
            <button className="secondary" type="submit" disabled={busy}>
              比较方案
            </button>
            {!report && !draft.clearance && !pending && (
              <button
                type="button"
                className="head-file"
                disabled={busy}
                onClick={() => submit(briefExample)}
              >
                试查示例
              </button>
            )}
          </div>
          {!known && (
            <label className="brief-check">
              <input
                type="checkbox"
                disabled={busy || pending}
                checked={draft.sample}
                onChange={(e) => edit({ sample: e.target.checked })}
              />
              使用端面演练偏差，未经现场确认{pending ? '。切换前请取消分项试改' : ''}
            </label>
          )}
        </form>
        {study.dirty && <p>条件已改，需重新比较。长度单位 mm。</p>}
      </section>
      {report && current && ctx && (
        <>
          {report.impact && ctx.amendment && (
            <Effects
              impact={report.impact}
              amendment={ctx.amendment}
              inputs={ctx.inputs}
              active={study.compare}
              show={study.show}
              busy={busy}
            />
          )}
          <section className="brief-results">
            <h3>
              {report.best
                ? '同版比较'
                : incomplete && report.rows.some((r) => !!r.chain)
                  ? '条件待补'
                  : '所试组合均不满足'}
              <small>{version(ctx.base)} · mm</small>
            </h3>
            <div className="brief-grid">
              <span>方案</span>
              <span>让位</span>
              <span>退销</span>
              <span>单程</span>
              <span>余量</span>
            </div>
            {report.rows.map((r) => (
              <button
                className="brief-grid"
                key={r.id}
                disabled={busy}
                aria-pressed={current.id === r.id}
                onClick={() => study.pick(r)}
              >
                <b>
                  {label(r, ctx.requirements)}
                  {r.id === report.best && <em>首选</em>}
                </b>
                <span>{r.route.offset}</span>
                <span>{r.stroke}</span>
                <span>{r.route.detour.length}</span>
                <span className={r.ok ? 'route-pass' : incomplete ? '' : 'out'}>
                  {r.ok ? fmt(r.reserve) : incomplete && r.chain ? '待补' : '未通过'}
                </span>
              </button>
            ))}
            {same && <p>已采用相同的动作与偏差，无需重复提交。</p>}
            {current.issues.map((i) => (
              <p className={incomplete ? '' : 'out'} key={i}>
                {i}
              </p>
            ))}
            {current.chain?.missing.length ? (
              <p>
                {current.chain.remaining < 0
                  ? '已知偏差已超出 ' + fmt(-current.chain.remaining)
                  : '尚可分配 ' + fmt(current.chain.remaining)}{' '}
                mm。未核极限与止挡。
              </p>
            ) : null}
            {report.best && (
              <p>
                {ctx.requirements.preference === 'short'
                  ? '先比轴件单程，再比退销行程。'
                  : '按三项检查中最小的余量排序。'}
                {report.minimumOffset != null ? '考虑偏差至少让位 ' + report.minimumOffset + '。' : ''}
              </p>
            )}
          </section>
          <section className="brief-focus">
            <div className="seat-switch">
              {(Object.keys(views) as View[]).map((k) => (
                <button
                  key={k}
                  disabled={k === 'pin' ? !current.stop : k === 'fold' ? !current.chain?.worst : false}
                  aria-pressed={!study.compare && view === k}
                  onClick={() => setView(k)}
                >
                  {views[k]}
                </button>
              ))}
            </div>
            <p>
              首抬 {current.route.lift}，{stages[current.route.detour.limiting]}距
              {leg && objects[leg.critical]} {fmt(current.gaps.path)}。折边极限 {fmt(current.gaps.axial)}
              ，距止挡 {fmt(current.gaps.stop)}。
            </p>
            {current.id === 'repair' && (
              <p>
                保留原首抬、退销与销径，仅增加让位。单程增加{' '}
                {fmt(current.route.detour.length - (report.impact?.original?.travel ?? 0))} mm。
              </p>
            )}
            {current.ok && (
              <p>
                限制项为{limits[current.limiting]}。
                {current.reserve === 0 ? '刚好达标，无额外余量。' : ''}退销与伸销各 {current.stroke}
                ，另计驱动时间。
              </p>
            )}
            {ctx.previous && (
              <p>
                当前工程让位 {ctx.previous.offset}、首抬 {ctx.previous.lift}、退销{' '}
                {ctx.previous.stroke ?? '未定'}。
                {ctx.previousDatum === 'center' ? '采用将更换定位基准。' : ''}
              </p>
            )}
            <p>
              销径 {ctx.diameter}，底脚 Y={ctx.foot}。
              {ctx.hardware === 'adopted'
                ? '保留手改与原接口。'
                : ctx.hardware === 'prior'
                  ? '沿用旧止挡驱动重核。'
                  : '新拟 S01，基座未开孔。'}
            </p>
            <details>
              <summary>偏差来源与采用范围</summary>
              <p>
                {ctx.source === 'sample'
                  ? '演练输入'
                  : ctx.source === 'revised'
                    ? '已录入改版，来源未签署'
                    : ctx.source === 'adopted'
                      ? version(ctx.base) + ' 已采用端面链'
                      : '待补充'}
                。仅比较表中组合。
              </p>
              {ctx.inputs.links.map((t) => (
                <p key={t.key}>
                  {{ edge: '折边', travel: '让位', locate: '端面', length: '全长' }[t.key]} {t.low} 至{' '}
                  {t.high} · {origin(t)}
                </p>
              ))}
              <p>
                余量取公称路径、折边极限与止挡公称净空中最小值减目标。未验证整机公差、节拍、紧固、驱动和释放后夹持。
              </p>
            </details>
          </section>
        </>
      )}
    </div>
  )
}
