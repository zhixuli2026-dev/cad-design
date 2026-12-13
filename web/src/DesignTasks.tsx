import { useEffect, useState } from 'react'
import { ClipboardList, RefreshCw } from 'lucide-react'
import { request, version } from './model'
import { origin } from './AllowanceEditor'
import type { Changes } from './AllowanceEditor'
import type { BriefTrial, Conditions, Review } from './BriefPanel'
import type { Input } from './AxialPanel'
import './tasks.css'

export type TaskRef = { id: string; version: number; base: number; title: string; stamp: string }
export type Saved = { ref: TaskRef; proof: string }
type Card = {
  ref: TaskRef
  best: string | null
  conditions: Conditions
  changes: Changes | null
  inputs: Input
  missing: { key: keyof typeof names; owner: string }[]
  active: boolean
  lastUsed: number | null
  delta: { field: string; before: string; after: string }[]
  carry: boolean
}
type List = { revision: number; tasks: Card[] }
const names = { edge: '折边', travel: '实际让位', locate: '端面定位', length: '轴长' }
const status = (t: Card, stale: boolean) =>
  t.active
    ? '当前已采用'
    : t.lastUsed
      ? '曾采用 · ' + version(t.lastUsed)
      : stale
        ? '基版已变'
        : t.missing.length
          ? '待补 ' + t.missing.length + ' 项'
          : t.best
            ? '待选方案'
            : '需要调整'

function Shelf({
  base,
  busy,
  available,
  start,
}: {
  base: number
  busy: boolean
  available: boolean
  start: (input: Review, task?: TaskRef) => void
}) {
  const [list, setList] = useState<List>()
  const [error, setError] = useState('')
  const [seq, refresh] = useState(0)
  const [open, setOpen] = useState(false)
  const [waiting, setWaiting] = useState(false)
  useEffect(() => {
    if (!open) return
    const ctl = new AbortController()
    setWaiting(true)
    setError('')
    request<List>('support/tasks', undefined, ctl.signal)
      .then((data) => {
        if (!ctl.signal.aborted) setList(data)
      })
      .catch(() => {
        if (!ctl.signal.aborted) setError('未能读取任务，请刷新列表。')
      })
      .finally(() => {
        if (!ctl.signal.aborted) setWaiting(false)
      })
    return () => ctl.abort()
  }, [base, seq, open])
  return (
    <div className="design-tasks">
      <div className="task-head">
        <button
          className="task-toggle"
          type="button"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          <ClipboardList size={15} />
          设计任务
        </button>
        {open ? (
          <button
            type="button"
            aria-label="刷新任务"
            className="task-reload"
            onClick={() => refresh((n) => n + 1)}
            disabled={waiting || busy}
          >
            <RefreshCw size={14} />
          </button>
        ) : (
          <span>找回未完成的委托</span>
        )}
      </div>
      {open &&
        (waiting ? (
          <p role="status">读取任务中…</p>
        ) : error ? (
          <p className="out" role="alert">
            {error}
          </p>
        ) : list?.revision !== base ? (
          <p className="out">工位有新修订，请重新读取工程。</p>
        ) : list.tasks.length === 0 ? (
          <p>还没有任务。先比较方案，条件未齐也能保存。</p>
        ) : (
          list.tasks.map((t) => {
            const r = t.ref,
              q = t.conditions,
              stale = base !== r.base
            const pending = t.missing.map((m) => m.owner + '的' + names[m.key]).join('、')
            return (
              <div className="task-item" key={r.id}>
                <div className="task-line">
                  <b>{r.title}</b>
                  <span>{status(t, stale)}</span>
                </div>
                <p>
                  第 {r.version} 版 · 基于 {version(r.base)} · 净空 {q.clearance} mm ·{' '}
                  {q.preference === 'short' ? '行程优先' : '余量优先'}
                </p>
                {pending && <p>待补 {pending}</p>}
                {!pending && !t.best && <p>所试组合未通过，接手后检查限制。</p>}
                <details open={stale && !t.active}>
                  <summary>{stale && !t.active ? '工位变化与原条件' : '目标、锁定与来源'}</summary>
                  <p>
                    单程 {q.maximum == null ? '不限' : '≤ ' + q.maximum} · 让位 {q.offset ?? '未锁'} ·
                    退销 {q.stroke ?? '未锁'} mm
                  </p>
                  {t.inputs.links.map((v) => (
                    <p key={v.key}>
                      {names[v.key]} {v.low} 至 {v.high} · {origin(v)}
                    </p>
                  ))}
                  {t.changes?.links.map(
                    (v) => 'withdraw' in v && <p key={v.key}>试查时撤回{names[v.key]}</p>
                  )}
                  {stale && !t.active && (
                    <>
                      <b>
                        {version(r.base)} → {version(base)}
                      </b>
                      {t.delta.length ? (
                        t.delta.map((row) => (
                          <p key={row.field}>
                            {row.field}　{row.before} → {row.after}
                          </p>
                        ))
                      ) : (
                        <p>相关参数相同，仍须按本版重算。</p>
                      )}
                      {available ? (
                        <p>
                          {t.carry
                            ? '另试沿用目标、锁定与分项输入。'
                            : '另试仅带目标和锁定，按当前工位核对来源。'}
                          原任务保留。
                        </p>
                      ) : (
                        <p>请先核对检测头 B。</p>
                      )}
                    </>
                  )}
                </details>
                {available && !t.active && (
                  <button
                    className="task-open"
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      start(
                        {
                          ...q,
                          sample: stale ? false : q.sample,
                          changes: stale && !t.carry ? undefined : (t.changes ?? undefined),
                        },
                        stale ? undefined : r
                      )
                    }
                  >
                    {stale ? '按当前版另试' : '接手试算'}
                  </button>
                )}
              </div>
            )
          })
        ))}
    </div>
  )
}

export function DesignTasks({
  task,
  trial,
  editing,
  base,
  available,
  busy,
  start,
  save,
}: {
  task?: TaskRef
  trial?: BriefTrial
  editing: boolean
  base: number
  available: boolean
  busy: boolean
  start: (input: Review, task?: TaskRef) => void
  save: (name: string) => void
}) {
  const [name, setName] = useState('')
  if (!editing) return <Shelf base={base} busy={busy} available={available} start={start} />
  if (!task && !trial) return null
  return (
    <div className="design-tasks task-save">
      {task ? (
        <>
          <div className="task-line">
            <b>{task.title}</b>
            <span>
              任务第 {task.version} 版 · {version(task.base)}
            </span>
          </div>
          <div className="task-line">
            <span role="status">
              {trial?.synced
                ? '已保存任务，工位未改'
                : trial
                  ? trial.result.context.inputs.links.length !== 3
                    ? '有条件待补，可先续存'
                    : trial.result.best
                      ? '已重算，续存后可采用'
                      : '所试组合未通过，可先续存'
                  : '有改动，请先比较方案'}
            </span>
            {trial && !trial.synced && (
              <button
                className="task-open"
                disabled={busy}
                type="button"
                onClick={() => save(task.title)}
              >
                保存任务新版
              </button>
            )}
          </div>
        </>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            save(name.trim())
          }}
        >
          <input
            aria-label="任务名称"
            placeholder="任务名称，条件未齐也能存"
            disabled={busy}
            value={name}
            maxLength={48}
            required
            onChange={(e) => setName(e.currentTarget.value)}
          />
          <button disabled={busy || !name.trim()} type="submit">
            保存为任务
          </button>
        </form>
      )}
    </div>
  )
}
