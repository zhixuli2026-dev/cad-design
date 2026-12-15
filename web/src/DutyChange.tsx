import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, FileUp, LoaderCircle } from 'lucide-react'
import { fileHeader, readLocalPart, type LocalPart } from './localStep'
import { recordURL, assertEdition, assertComparison } from './recordStudy'
import { verifyBoard, type Board } from './dutyStudy'
import {
  approval,
  available,
  impact,
  names,
  result,
  verifyChange,
  verifyReview,
  type Mode,
  type Preview,
  type Request,
  type Save,
  type Slot,
} from './dutyChangeStudy'
import ShaftScene from './ShaftScene'
import './dutyChange.css'
import type { Precedent } from './dutyChangeStudy'
import { LastDecision, DecisionDelta, instruction } from './Precedent'
import { GoalEditor, GoalResult, type Draft } from './PositionGoal'

const signed = (n: number) => (n > 0 ? '+' : '') + String(+n.toFixed(4))
const setAt = <T,>(list: T[], i: number, value: T) => list.map((x, k) => (k === i ? value : x))
const range = (a: { low: number; high: number }) => a.low + ' 至 ' + a.high
const state = (s: Slot) =>
  !s.check
    ? '无原工位'
    : !s.overlap
      ? '错段待查'
      : s.check.report.outcome === 'keep'
        ? '可沿用'
        : s.check.report.outcome === 'rebuild'
          ? '需调整'
          : '受阻'

async function send<T>(file: LocalPart, q: Request | Save, signal: AbortSignal) {
  const save = 'operation' in q
  const input = save ? q.query : q
  if (input.sha256 !== file.sha256 || input.size !== file.raw.size)
    throw Error('工件文件已变，请重新读取。')
  const response = await fetch('/api/practice/duties/' + (save ? 'adopt' : 'review'), {
    method: 'POST',
    headers: {
      'X-Cad-Intent': 'local-workbench',
      'Content-Type': 'application/octet-stream',
      'X-Cad-Placement': fileHeader(q),
    },
    body: file.raw,
    signal,
  })
  const body = await response.json()
  if (!response.ok) throw Error(body.detail || '本次换件无法确认，请重新核实原版。')
  return body as T
}

function checkScenes(base: Board, q: Request, x: Preview) {
  verifyReview(base, q, x)
  x.scenes.forEach((scene, i) => {
    const item = base.stations[i]?.item
    if (!scene || !item) return
    const slot = x.report.slots[i]
    for (const variant of ['check', 'near', 'byGoal'] as const) {
      const near = variant === 'near',
        extra = variant === 'byGoal'
      const receipt = slot[variant]
      if (!receipt) continue
      assertComparison(
        item,
        {
          sample: 'local',
          base: item.ref,
          sha256: q.sha256,
          size: q.size,
          axis: q.selection?.axis ?? null,
          selection: q.selection && {
            basis: q.selection.basis,
            target: q.selection.targets[i],
            end: slot.end.key,
          },
          ...(near ? { strategy: 'nearest' } : {}),
        },
        {
          ...x,
          ...receipt,
          ...scene,
          nextStudy: extra ? (scene.goalStudy ?? null) : near ? scene.nearStudy : scene.nextStudy,
          proposedStop: extra ? (scene.goalStop ?? null) : near ? scene.nearStop : scene.proposedStop,
        }
      )
    }
  })
}

function Evidence({ slot, locate }: { slot: Slot; locate: (n: number) => void }) {
  const c = slot.check?.report,
    w = slot.worst
  if (!c) return <p>原分工没有落实这一项，暂无可复核的实物。可保留缺项后在分工页安排工位。</p>
  const limit = c.limits
  return (
    <div className="dc-check">
      <div className="du-line">
        <h2>原挡外伸 {c.reach} mm</h2>
        <b>
          {slot.end.name} · 中点 Y {c.current.center[1]}
        </b>
      </div>
      {c.control && (
        <p>
          {c.control.scope === 'hard' ? '项目硬点' : '优先保留'} · {c.control.reason}
        </p>
      )}
      <p>
        可行区间 {limit?.window ? limit.window.join(' 至 ') + ' mm' : '不可用'} · 定位余量{' '}
        {limit?.slack != null ? limit.slack + ' mm' : '未确定'}
      </p>
      {w && (
        <div className={'dc-edge' + (w.distance < w.reserve ? ' dc-fail' : '')}>
          <button onClick={() => locate(w.index)}>定位 {w.ray}</button>
          <b>
            距{w.edge === 'high' ? '+Y' : '−Y'} 段边 {w.nominal} → {w.distance} mm
          </b>
          <p>
            名义 → 最坏 · 要求 ≥ {w.reserve} mm
            {w.distance < w.reserve
              ? '，不足 ' + +(w.reserve - w.distance).toFixed(4) + ' mm'
              : '，满足边距要求'}
          </p>
          <p>
            最坏时测线 Y {w.rayY}，段边 Y {w.edgeY} mm。
          </p>
        </div>
      )}
      <details className="du-extra">
        <summary>测线落点、端面和工具</summary>
        {c.current.rays.map((p) => (
          <p key={p.code}>
            {p.code} · {p.name || '未命中外圆'} ·{' '}
            {p.hit === 'target' ? '目标段' : p.hit === 'reserve' ? '距边不足' : '未覆盖目标'} · 距边{' '}
            {p.edgeMargin == null ? '待查' : +p.edgeMargin.toFixed(4) + ' mm'}
          </p>
        ))}
        <p>
          原位接触 {c.after.ok ? '通过' : '受阻'} · 端面 {+c.after.area.toFixed(3)} mm²
        </p>
        <p>
          杆长 {c.setup.length} mm · 套筒 Ø{c.setup.diameter} ·{' '}
          {c.setup.drive === 'separate' ? '依次操作' : '同时操作'}
        </p>
        <p>
          定位 {c.original.end.name} → {slot.end.name} ·{' '}
          {c.original.end.side === 'left' ? '左端' : '右端'}靠挡
        </p>
        {c.changes.map((v, i) => (
          <p key={i}>
            总装 Y {v.y.join(' 至 ')} · Ø{v.old} → Ø{v.new}
          </p>
        ))}
        {!c.changes.length && <p>对齐轴心后，未见各段直径轮廓变化。</p>}
      </details>
      {c.outcome === 'blocked' && (
        <p className="wc-bad">
          当前端无法给出同时满足支承、安装、测量和误差要求的摆放。请暂缓这一项或重新设计。
        </p>
      )}
      {c.outcome === 'fixing' && <p className="wc-bad">固定条件受阻，需复核工具与止挡装卸。</p>}
    </div>
  )
}

function Options({ slot: s, mode, pick }: { slot: Slot; mode: Mode | null; pick: (m: Mode) => void }) {
  const c = s.check?.report
  return (
    <section className="dc-options">
      <h2>如何处理 {s.old.name}</h2>
      {available(s).map((m) => {
        const p = result(s, m)
        const delta = p?.reach != null && c ? p.reach - c.reach : null
        return (
          <button
            key={m}
            aria-label={s.old.name + ' ' + names[m]}
            aria-pressed={mode === m}
            onClick={() => pick(m)}
          >
            <span>
              <b>{names[m]}</b>
              {p && <b>{p.reach} mm</b>}
            </span>
            <small>
              {p ? (
                <>
                  余量 {p.slack} mm{p.slack === 0 ? ' · 正好压线' : ''} ·{' '}
                  {m === 'new'
                    ? '新系列，不继承原约束'
                    : m === 'keep'
                      ? '不改原挡，追加新件依据'
                      : '外伸 ' + signed(delta!) + ' mm，复核加工与装配'}
                </>
              ) : (
                '保留旧工位，新分工中不出件'
              )}
            </small>
          </button>
        )
      })}
      {c?.control?.scope === 'hard' && (
        <p className="st-hint">原接口已锁定。调整须单独核准，不通过另建绕开。</p>
      )}
      {s.different && (
        <p className="st-hint">
          改动越小，现场调整可能越少。余量为零时，任何额外偏差都可能越界。返工、节拍与量具能力须现场核实。
        </p>
      )}
    </section>
  )
}

type RequestDraft = Draft & { basis?: Precedent }
type Props = { brand: ReactNode; base: Board; close: (v?: Board) => void }
type Pose = 'old' | 'current' | 'next'

export default function DutyChange({ brand, base, close }: Props) {
  const [file, setFile] = useState<LocalPart>()
  const [draft, write] = useState<RequestDraft>()
  const [dismissed, dismiss] = useState(false)
  const manual = useRef<Preview | undefined>(undefined)
  const [x, set] = useState<Preview>()
  const [targets, choose] = useState(['', ''])
  const [modes, assign] = useState<(Mode | null)[]>([null, null])
  const [index, show] = useState(base.stations[0] ? 0 : 1)
  const [pose, turn] = useState<Pose>('current')
  const [ray, aim] = useState(0)
  const [confirm, check] = useState(false)
  const [reason, note] = useState('')
  const [basis, explain] = useState(['', ''])
  const [approved, approve] = useState([false, false])
  const [accept, agree] = useState(false)
  const [retry, remember] = useState<Save>()
  const [busy, wait] = useState('')
  const [error, warn] = useState('')
  const active = useRef<AbortController | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => () => active.current?.abort(), [])
  function top() {
    panel.current?.scrollTo(0, 0)
  }
  function reset() {
    agree(false)
    explain(['', ''])
    approve([false, false])
    note('')
    remember(undefined)
    warn('')
    check(false)
  }
  function editGoal(d?: RequestDraft) {
    if (busy || confirm) return
    reset()
    assign([null, null])
    write(d?.basis && d.index !== d.basis.index ? { index: d.index, text: '' } : d)
    if (x?.report.objective) {
      set(manual.current)
      turn('current')
      top()
    }
  }
  function focus(i: number) {
    show(i)
    turn('current')
    aim(x?.report.slots[i]?.worst?.index ?? 0)
    top()
  }
  async function perform(status: string, run: (signal: AbortSignal) => Promise<void>) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    wait(status)
    warn('')
    try {
      await run(c.signal)
    } catch (err) {
      if (!c.signal.aborted) warn(err instanceof Error ? err.message : '换件服务暂不可用。')
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  function read(next?: File, inputDraft = draft) {
    if (busy) return
    reset()
    turn('current')
    assign([null, null])
    if (next) {
      dismiss(false)
      write(undefined)
      manual.current = undefined
      setFile(undefined)
      set(undefined)
      choose(['', ''])
      show(base.stations[0] ? 0 : 1)
    }
    const request =
      !next && inputDraft
        ? { target: targets[inputDraft.index], text: inputDraft.text.trim() }
        : undefined
    void perform(
      next
        ? '核实原工位，读取新件…'
        : request
          ? '按余量反求位置，复核两项装配…'
          : '复核两项原位与可用调整…',
      async (signal) => {
        const f = next ? await readLocalPart(next, signal) : file
        if (!f || signal.aborted) return
        setFile(f)
        const q: Request = {
          base: base.ref,
          size: f.raw.size,
          ...(request ? { goal: request } : {}),
          ...(request && inputDraft?.basis ? { precedent: inputDraft.basis.source } : {}),
          sha256: f.sha256,
          selection: !next && x ? { axis: x.report.axis, basis: x.report.basis, targets } : null,
        }
        const answer = await send<Preview>(f, q, signal)
        if (signal.aborted) return
        checkScenes(base, q, answer)
        set(answer)
        const g = answer.report.objective
        if (!g) manual.current = answer
        if (g) {
          show(g.index)
          aim(g.worst?.index ?? answer.report.slots[g.index].worst?.index ?? 0)
          if (g.status === 'ready') {
            assign(answer.report.slots.map((_, i) => (i === g.index ? 'goal' : 'keep')))
            turn('next')
          }
        } else if (q.selection) {
          const first = answer.report.slots.findIndex(
            (s) => s.check && (s.check.report.outcome !== 'keep' || !s.overlap)
          )
          const i = first >= 0 ? first : answer.report.slots.findIndex((s) => s.check)
          show(i)
          aim(answer.report.slots[i]?.worst?.index ?? 0)
          assign(answer.report.slots.map((s) => (s.check ? null : 'defer')))
        }
        top()
      }
    )
  }
  function save() {
    if (!x || !file || !confirm || !accept || busy) return
    void perform('复算选定方案并保存分工…', async (signal) => {
      const cmd = retry ?? approval(x, modes as Mode[], basis, reason)
      remember(cmd)
      const response = await send<{ board: Board }>(file, cmd, signal)
      if (signal.aborted) return
      const b = response.board
      verifyBoard(b, cmd.operation)
      verifyChange(b)
      if (
        !b.change ||
        b.change.command.expected !== cmd.expected ||
        b.change.command.reason !== cmd.reason ||
        b.change.command.actions.some(
          (d, i) =>
            d.decision !== cmd.actions[i].decision ||
            d.reach !== cmd.actions[i].reach ||
            d.amendment?.reason !== cmd.actions[i].amendment?.reason
        )
      )
        throw Error('回执和本次决策不同，请回分工记录核实。')
      for (const s of b.stations) if (s) assertEdition(s.item, s.item.ref.id)
      close(b)
    })
  }
  const status = busy ? (
    <p role="status" className="st-status">
      <LoaderCircle size={16} />
      {busy}
    </p>
  ) : error ? (
    <p role="alert" className="wc-bad">
      {error}
    </p>
  ) : null
  const header = (
    <>
      <input
        hidden
        type="file"
        aria-label="换件 STEP"
        accept=".step,.stp"
        ref={input}
        disabled={!!busy || confirm}
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) read(f)
        }}
      />
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>换件复核</b>
        <span className="pr-sub">
          {base.title} · 分工第 {base.revision} 版
        </span>
        <div className="pr-actions">
          <button disabled={confirm && !!busy} onClick={() => close()}>
            <ArrowLeft size={16} />
            分工记录
          </button>
        </div>
      </header>
    </>
  )
  if (!x || !file)
    return (
      <div className="pr-shell sr-shell co-shell sh-shell wc-shell st-shell du-shell dc-shell">
        {header}
        <main className="st-intake">
          <div>
            <h1>换件以后，哪一站要动？</h1>
            <p>先按原挡位置复核两项测量，再决定是否改动。原分工与已出件的版本都会保留。</p>
            {base.stations.map((s, i) => (
              <div className="du-line dc-origin" key={i}>
                <b>
                  {base.targets[i]} · {base.owners[i] ? '工位 ' + base.owners[i] : '待分配'}
                </b>
                {s && (
                  <span>
                    {s.item.datum} 定位 · 外伸 {s.item.report.reach} mm · 第 {s.item.revision} 版
                  </span>
                )}
              </div>
            ))}
            <button
              className="st-open"
              disabled={!!busy}
              onClick={() => input.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                if (!busy && e.dataTransfer.files.length === 1) read(e.dataTransfer.files[0])
              }}
            >
              <FileUp size={26} />
              <b>选择新版 STEP</b>
              <span>本机文件 · .step / .stp · 最大 2 MiB</span>
            </button>
            <p className="st-hint">同规格 72 mm 阶梯轴。文件送到当前工作台服务解析，确认后保存。</p>
            {status}
          </div>
        </main>
      </div>
    )
  const r = x.report,
    slots = r.slots,
    s = slots[index],
    mode = modes[index]
  const ready = !!r.query.selection && targets.every((key, i) => key === r.query.selection?.targets[i])
  const valid = ready && slots.every((t) => t.overlap)
  const objective = r.objective
  const checked =
    valid &&
    (!draft || objective?.status === 'ready') &&
    modes.every(Boolean) &&
    modes.some((m) => m !== 'defer')
  const scene = x.scenes[index],
    fresh = x.independent?.[index]
  const view = scene ?? x.scenes.find((v) => v)!
  const prior = pose === 'old'
  const next = ready && pose === 'next' && mode && mode !== 'defer' && scene
  const shape = prior ? x.oldPart : x.newPart
  const after =
    mode === 'goal'
      ? view.goalStudy
      : mode === 'nearest'
        ? view.nearStudy
        : mode === 'new'
          ? fresh?.placed
          : view.nextStudy
  const placed = prior ? view.oldStudy : next && after ? after : view.newStudy
  const stop =
    mode === 'goal'
      ? view.goalStop
      : mode === 'nearest'
        ? view.nearStop
        : mode === 'new'
          ? fresh?.stop
          : view.proposedStop
  const goal = s.choices.find((v) => v.land.key === targets[index])
  const label = prior
    ? '原件 ' + s.old.name
    : next
      ? names[mode!] + ' · ' + s.target?.name
      : !scene
        ? '待分配 · 参考另一工位'
        : ready
          ? '原位 · ' + s.target?.name
          : goal
            ? '待复核 ' + goal.land.name
            : '点选新版外圆'
  const needs = slots.map((a, i) => modes[i] && impact(a, modes[i]!))
  const unresolved = needs.some((need, i) => need && (!approved[i] || !basis[i].trim()))
  function select(face: number) {
    if (!x || confirm || busy || prior || next) return
    const item = slots[index].choices.find((o) => o.land.face === face)
    if (!item) return warn('请选择与原任务直径相同的外圆。')
    if (item.land.key === targets[1 - index]) return warn('两项不能共用同一段。可先清除错误选择。')
    if (draft?.basis && targets[index] && item.land.key !== targets[index]) editGoal()
    else if (objective) editGoal(draft)
    choose(setAt(targets, index, item.land.key))
    reset()
    assign(slots.map((t) => (t.check ? null : 'defer')))
    turn('current')
  }
  function clear() {
    if (busy || confirm) return
    if (draft?.basis) editGoal()
    else if (objective) editGoal(draft)
    choose(['', ''])
    reset()
    assign(slots.map((t) => (t.check ? null : 'defer')))
    turn('current')
    focus(base.stations[0] ? 0 : 1)
  }
  return (
    <div className="pr-shell sr-shell co-shell sh-shell wc-shell st-shell du-shell dc-shell">
      {header}
      <div className="pr-body">
        <section className="wc-scene">
          <div className="wc-switch" aria-label="显示位置">
            <button aria-pressed={prior} disabled={!scene} onClick={() => turn('old')}>
              原件
            </button>
            <button aria-pressed={!prior && !next} onClick={() => turn('current')}>
              新件原位
            </button>
            <button
              aria-pressed={!!next}
              disabled={!ready || !mode || mode === 'defer'}
              onClick={() => turn('next')}
            >
              选定方案
            </button>
          </div>
          <ShaftScene
            data={x.data}
            result={x.result}
            shaft={shape}
            study={prior || next ? placed : { ...placed, target: goal?.land ?? null }}
            index={ray}
            choose={aim}
            select={select}
            compare={{
              old: prior || !!next,
              label,
              stop: next ? (stop ?? null) : view.stop,
              changes: !prior && !next ? s.check?.report.changes : undefined,
            }}
          />
        </section>
        <aside className="wc-panel" aria-label="换件方案" aria-busy={!!busy}>
          <div className="wc-scroll" ref={panel}>
            <div className="wc-select">
              <b>{file.name}</b>
              {!confirm && (
                <button disabled={!!busy} onClick={() => input.current?.click()}>
                  换文件
                </button>
              )}
            </div>
            <p className="st-hint">
              局部 +{r.oldAxis} → +{r.axis} · 对齐总装 +Y · {file.sha256.slice(0, 12)}
            </p>
            <h1>
              {confirm
                ? '确认换件范围'
                : objective
                  ? objective.status === 'ready'
                    ? '按目标核对调整'
                    : '请复核定位条件'
                  : !ready
                    ? '新件上对应哪两段？'
                    : !valid
                      ? '请核实对应关系'
                      : slots.every((slot) => state(slot) === '可沿用')
                        ? '两站原挡均可沿用'
                        : '先查受影响的工位'}
            </h1>
            <div className="dc-tabs">
              {slots.map((row, i) => (
                <button
                  key={i}
                  aria-label={'复核任务 ' + (i + 1)}
                  aria-pressed={index === i}
                  onClick={() => focus(i)}
                >
                  <b>
                    {row.owner ? '工位 ' + row.owner : '待分配'} · {row.old.name}
                  </b>
                  <span>
                    {ready
                      ? objective && i === objective.index
                        ? '原要求 · ' + state(row)
                        : state(row)
                      : '→ ' +
                        (row.choices.find((l) => l.land.key === targets[i])?.land.name ?? '待选段')}
                  </span>
                  {ready && modes[i] && <small>{names[modes[i]!]}</small>}
                </button>
              ))}
            </div>
            {!confirm && !objective && !draft && !dismissed && x.precedent && (
              <LastDecision
                notice={x.precedent}
                slots={slots}
                targets={targets}
                busy={!!busy}
                ignore={() => dismiss(true)}
                refer={(p, edit) => {
                  const proposal = { index: p.index, text: instruction(p), basis: p }
                  editGoal(proposal)
                  focus(p.index)
                  if (!edit) read(undefined, proposal)
                }}
              />
            )}
            {draft?.basis && !objective && (
              <p className="st-hint">参考第 {draft.basis.revision} 版。按本次填写的要求重新计算。</p>
            )}
            {r.comparison && objective && (
              <DecisionDelta entry={r.comparison} minimum={objective.minimum} />
            )}
            {!confirm && !objective && (
              <GoalEditor
                slots={slots}
                targets={targets}
                draft={draft}
                edit={editGoal}
                browse={focus}
                busy={!!busy}
                ready={targets.every(Boolean)}
                index={index}
              />
            )}
            {objective && (
              <>
                {!confirm && (
                  <div className="pg-reset">
                    <button
                      disabled={!!busy}
                      className="dc-text"
                      onClick={() => {
                        editGoal(draft)
                        focus(objective.index)
                      }}
                    >
                      修改委托
                    </button>
                    <button disabled={!!busy} className="dc-text" onClick={() => editGoal()}>
                      撤销委托，返回手动
                    </button>
                  </div>
                )}
                {index === objective.index || confirm ? (
                  <GoalResult report={r} />
                ) : (
                  <p className="pg-hold">
                    工位 {objective.protected} 要求保持原挡。
                    {objective.status === 'protected' ? '原挡无法沿用，请先协调。' : '原位复核见下方。'}
                  </p>
                )}
              </>
            )}
            {confirm ? (
              <>
                {slots.map((row, i) => {
                  const m = modes[i]!,
                    p = result(row, m),
                    rule = needs[i]
                  return (
                    <section key={i} className="du-row">
                      <div className="du-line">
                        <b>
                          {row.old.name} → {row.target!.name}
                        </b>
                        <b>{names[m]}</b>
                      </div>
                      {row.prior && (
                        <a href={recordURL(row.prior.id)} target="_blank" rel="noreferrer">
                          核对原工位 {row.owner}
                        </a>
                      )}
                      {p ? (
                        <p>
                          {row.end.name} · 外伸 {row.check?.report.reach} → {p.reach} mm · 余量 {p.slack}{' '}
                          mm
                        </p>
                      ) : (
                        <p>保留原版本，新分工中不安排这项出件。</p>
                      )}
                      {p && p.slack === 0 && <p className="wc-bad">仅达边界，额外余量为零。</p>}
                      {m === 'new' && <p>独立新建，原工位和约束不随之变更。</p>}
                      {rule && (
                        <>
                          <label className="du-field">
                            {row.old.name} 硬点变更依据
                            <input
                              disabled={!!busy || !!retry}
                              maxLength={148}
                              value={basis[i]}
                              onChange={(e) => {
                                explain(setAt(basis, i, e.target.value))
                                approve(setAt(approved, i, false))
                                agree(false)
                              }}
                            />
                          </label>
                          <label className="du-ack">
                            <input
                              type="checkbox"
                              disabled={!basis[i].trim() || !!busy || !!retry}
                              checked={approved[i]}
                              onChange={(e) => {
                                approve(setAt(approved, i, e.target.checked))
                                agree(false)
                              }}
                            />
                            核准 {row.old.name} 的项目硬点从 {rule.reach} 改为 {p?.reach} mm
                          </label>
                        </>
                      )}
                    </section>
                  )
                })}
                <label className="du-field">
                  换件依据
                  <input
                    maxLength={156}
                    placeholder="图样版次、变更单或复核结论"
                    value={reason}
                    disabled={!!busy || !!retry}
                    onChange={(e) => {
                      note(e.target.value)
                      agree(false)
                    }}
                  />
                </label>
                <label className="du-ack">
                  <input
                    type="checkbox"
                    disabled={!!busy || !!retry || unresolved || !reason.trim()}
                    checked={accept}
                    onChange={(e) => agree(e.target.checked)}
                  />
                  确认装配方向、测量段与逐项变更，按新件重新出件
                </label>
                <p className="st-hint">
                  原分工和原文件保留。沿用实物仍需在工位中追加新件依据。暂缓项保留旧工位，不写新版本。
                </p>
                {retry && !busy && <p>若网络中断，可原样重试。若已有新版请返回分工记录。</p>}
              </>
            ) : !ready ? (
              <section>
                <h2>
                  原 {s.old.name} · Ø{s.old.diameter}
                </h2>
                <p>
                  局部范围 {range(s.old)} mm。点新件外圆或在下方选择，再切换另一项。编号可能随换版改变。
                </p>
                <div className="dc-options">
                  {s.choices.map((o) => (
                    <button
                      key={o.land.key}
                      aria-label={'对应 ' + o.land.name}
                      aria-pressed={goal?.land.key === o.land.key}
                      disabled={!!busy || prior}
                      onClick={() => select(o.land.face)}
                    >
                      <span>
                        <b>
                          {o.land.name} · {range(o.land)} mm
                        </b>
                      </span>
                      <small>
                        {prior
                          ? '请先切回新件原位'
                          : o.overlap
                            ? '与原段重合 ' + o.overlap + ' mm'
                            : '与原段无轴向重合'}
                      </small>
                    </button>
                  ))}
                </div>
                <p className="st-hint">重合量按两件轴中点对齐后计算，仍须核对图样和轴向。</p>
                <details className="du-extra">
                  <summary>核对原点和方向</summary>
                  <p>原件轴中点 ({x.oldPart.part.center.join('，')})</p>
                  <p>新件轴中点 ({x.newPart.part.center.join('，')})</p>
                  <p>{base.form.query.brief || '原任务由模型选面确定'}</p>
                </details>
                {targets.some(Boolean) && (
                  <button className="du-prior" disabled={!!busy} onClick={clear}>
                    清除选择
                  </button>
                )}
              </section>
            ) : (
              <>
                <div className="du-line">
                  <b>
                    {s.old.name} → {s.target?.name} · 重合 {s.overlap} mm
                  </b>
                  <button className="dc-text" onClick={clear}>
                    重新选段
                  </button>
                </div>
                {!valid && (
                  <p role="alert" className="wc-bad">
                    新旧段无轴向重合。同径不代表同一任务，请重新选段或独立设计。
                  </p>
                )}
                <Evidence
                  slot={s}
                  locate={(i) => {
                    aim(i)
                    turn('current')
                  }}
                />
                {valid && !draft && (
                  <Options
                    slot={s}
                    mode={mode}
                    pick={(m) => {
                      reset()
                      assign(setAt(modes, index, m))
                      turn(m === 'defer' ? 'current' : 'next')
                    }}
                  />
                )}
                {valid && mode && mode !== 'defer' && (
                  <p className="st-hint">
                    定位面 Y{' '}
                    {+(s.check!.report.original.center[1] + s.check!.report.original.end.at).toFixed(4)}{' '}
                    → {+((result(s, mode)?.y ?? 0) + s.end.at).toFixed(4)} mm。真实刀具与返工条件待核实。
                  </p>
                )}
              </>
            )}
          </div>
          <footer>
            {status}
            {confirm ? (
              <>
                <button disabled={!!busy} onClick={reset}>
                  返回调整
                </button>
                <button className="primary" disabled={!accept || !!busy || unresolved} onClick={save}>
                  {retry ? '原样重试' : '保存换件分工'}
                </button>
              </>
            ) : (
              <>
                <button onClick={() => close()}>放弃复核</button>
                {draft && !objective ? (
                  <button
                    className="primary"
                    disabled={!!busy || !draft.text.trim() || targets.some((k) => !k)}
                    onClick={() => read()}
                  >
                    按余量试算
                  </button>
                ) : objective && objective.status !== 'ready' ? (
                  <button
                    className="primary"
                    disabled={!!busy}
                    onClick={() => {
                      editGoal(draft)
                      focus(objective.index)
                    }}
                  >
                    调整要求
                  </button>
                ) : !ready ? (
                  <button
                    className="primary"
                    disabled={!!busy || targets.some((k) => !k)}
                    onClick={() => read()}
                  >
                    按原位复核
                  </button>
                ) : !valid ? (
                  <button className="primary" onClick={clear}>
                    重新对应
                  </button>
                ) : modes[index] && !modes[1 - index] ? (
                  <button className="primary" onClick={() => focus(1 - index)}>
                    核对另一项
                  </button>
                ) : (
                  <button
                    className="primary"
                    disabled={!!busy || !checked}
                    onClick={() => {
                      reset()
                      check(true)
                      top()
                    }}
                  >
                    核对换件范围
                  </button>
                )}
              </>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
}
