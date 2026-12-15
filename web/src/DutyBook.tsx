import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Plus, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { assertEdition, recordURL } from './recordStudy'
import { ExportPanel } from './ExportPanel'
import { labels, sameRef, verifyBoard, type Board, type Page, type Summary } from './dutyStudy'
import DutyEditor, { Evidence } from './DutyEditor'
import './duties.css'
import { verifyChange, names } from './dutyChangeStudy'
import { DecisionDelta } from './Precedent'
import DutyChange from './DutyChange'
import PartList from './PartList'

const address = (id = '') => recordURL() + '&duties=' + encodeURIComponent(id)
const brief = (s: Summary) => s.targets.map((t, i) => t + ' / ' + (s.owners[i] ?? '待分配')).join('　')
const id = new URLSearchParams(location.search).get('duties') ?? ''
const message = (err: unknown) => (err instanceof Error ? err.message : '无法读取分工，请刷新。')

function Overview({
  b,
  edit,
  visit,
  change,
}: {
  b: Board
  edit: () => void
  visit: (s: string) => void
  change: () => void
}) {
  const old = !sameRef(b.ref, b.latest)
  const count = b.stations.filter((s) => s && sameRef(s.item.ref, s.latest)).length
  const a = b.proof.report
  return (
    <>
      <div className="rs-heading">
        <h1>{b.title}</h1>
        <span>分工第 {b.revision} 版</span>
      </div>
      <p className="du-meta">
        {b.form.query.brief || '按模型选面'} · {b.source.slice(0, 12)} ·{' '}
        {new Date(b.created).toLocaleString('zh-CN')}
      </p>
      <p>{b.form.reason}</p>
      <div className="du-state">
        <b>
          {labels[b.decision]} · {old ? '历史记录' : '设计已匹配 ' + count + ' / 2'}
        </b>
        {old ? (
          <button onClick={() => visit(b.latest.id)}>查看最新分工第 {b.latest.revision} 版</button>
        ) : (
          <>
            <button onClick={edit}>调整分工或换件</button>
            {b.stations.every((s) => !s || sameRef(s.item.ref, s.latest)) && (
              <button className="dc-enter" onClick={change}>
                复核两项换件
              </button>
            )}
          </>
        )}
      </div>
      {b.change && <PartList key={b.ref.id} origin={b} />}
      {b.change && (
        <p className="du-meta">
          换件 · 原件 {b.change.review.report.source.slice(0, 12)} → {b.source.slice(0, 12)} ·
          已保存的工位按新件重新出件。
        </p>
      )}
      {b.change?.review.report.objective && (
        <section className="du-meta" aria-label="已采用的定位委托">
          <b>定位委托　{b.change.command.query.goal?.text}</b>
          <p>
            工位 {b.change.review.report.objective.owner} · {b.change.review.report.objective.land} 外伸{' '}
            {b.change.review.report.objective.reach} mm · 定位余量要求 ≥{' '}
            {b.change.review.report.objective.minimum} mm · {b.change.review.report.objective.protected}{' '}
            保持原挡
          </p>
          <p>
            工件中点 Y 允许 {b.change.review.report.objective.allowedY?.join(' 至 ')} mm · 最坏{' '}
            {b.change.review.report.objective.worst?.ray} 距边{' '}
            {b.change.review.report.objective.worst?.distance} mm
          </p>
        </section>
      )}
      {b.change?.review.report.comparison && b.change.review.report.objective && (
        <DecisionDelta
          entry={b.change.review.report.comparison}
          minimum={b.change.review.report.objective.minimum}
        />
      )}
      {old && <p className="du-caution">这里只列出当时关联的版本。历史文件不可按最新分工交付。</p>}
      {b.decision === 'relocate' && <p className="du-caution">两次摆放，换挡机构和重复定位尚未验证。</p>}
      {b.stations.map((s, i) => {
        const newer = s && !sameRef(s.item.ref, s.latest)
        const task = a.tasks[i].report
        const action = b.change?.command.actions[i],
          slot = b.change?.review.report.slots[i]
        return (
          <section className="du-station" key={i} aria-label={'职责 ' + b.targets[i]}>
            <div className="du-line">
              <h2>
                {a.intent.ordered ? (i ? '再测 ' : '先测 ') : ''}
                {b.targets[i]} · {b.owners[i] ? '工位 ' + b.owners[i] : '待分配'}
              </h2>
              {s && (
                <a href={recordURL(s.item.ref.id)} target="_blank" rel="noreferrer">
                  打开设计第 {s.item.revision} 版
                </a>
              )}
            </div>
            {action && slot && (
              <div className="dc-note">
                <b>
                  {names[action.decision]} · {slot.old.name} → {b.targets[i]}
                </b>
                {slot.check && (
                  <p>
                    原工位 {slot.owner} 外伸 {slot.check.report.reach} mm · 原位余量{' '}
                    {slot.check.report.limits?.slack ?? '不可用'}{' '}
                    {slot.check.report.limits?.slack != null && 'mm'}
                    {action.prior && (
                      <>
                        {' '}
                        · <a href={recordURL(action.prior.id)}>查原设计</a>
                      </>
                    )}
                  </p>
                )}
                {slot.worst && (
                  <p>
                    {slot.worst.ray} 最坏距边 {slot.worst.distance} mm · 要求 ≥ {slot.worst.reserve} mm
                  </p>
                )}
                {action.amendment && (
                  <p>
                    硬点 {action.amendment.before} → {action.amendment.after} mm ·{' '}
                    {action.amendment.reason}
                  </p>
                )}
              </div>
            )}
            {(!action || s) && (
              <p>
                Ø{task.diameter} · {task.chosen?.end.name} 定位 · 中点 Y {task.chosen?.y} mm · 轴向余量{' '}
                {task.chosen?.slack} mm
              </p>
            )}
            {!s ? (
              <p className="du-caution">尚无工位承担 {b.targets[i]}，这项没有交付件。</p>
            ) : (
              <>
                {newer && (
                  <p className="du-caution">
                    工位已有{' '}
                    <a href={recordURL(s.latest.id)} target="_blank" rel="noreferrer">
                      第 {s.latest.revision} 版
                    </a>
                    。当前分工仍引用第 {s.item.revision} 版，需复核后重新关联。
                  </p>
                )}
                {s.item.control && <p>沿用外伸约束 · {s.item.control.reason}</p>}
                {old || newer ? (
                  <p>从原设计查看历史出件，当前分工不自动换版。</p>
                ) : (
                  <ExportPanel key={s.item.ref.id} item={s.item} showLand />
                )}
              </>
            )}
          </section>
        )
      })}
      <details className="du-extra">
        <summary>查看区间与工艺取舍</summary>
        <Evidence report={a} />
      </details>
      <p className="du-meta">
        匹配数按所选工位有无后续版本统计。出件状态按版本单独核对，仍需审核实际测量能力。
      </p>
      {b.form.base && (
        <button className="du-prior" onClick={() => visit(b.form.base!.id)}>
          查看上一版分工
        </button>
      )}
    </>
  )
}

export default function DutyBook({ brand }: { brand: ReactNode }) {
  const [editing, edit] = useState<{ base?: Board; change?: boolean }>()
  const [board, set] = useState<Board>()
  const [list, put] = useState<Page>({ items: [], more: false })
  const [busy, wait] = useState(false),
    [error, warn] = useState('')
  const anchor = useRef<HTMLDivElement>(null)
  const active = useRef<AbortController | null>(null)
  const current = useRef(id)
  async function load(selected = '', append = false, quiet = false) {
    if (quiet && active.current) return
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    if (!quiet) wait(true)
    warn('')
    try {
      const last = append ? list.items.at(-1) : undefined
      const cursor = last && ('ref' in last ? last.ref.id : last.unavailable)
      if (!quiet && !selected) {
        const next = await api<Page>(
          '/duties' + (cursor ? '?before=' + encodeURIComponent(cursor) : ''),
          c.signal
        )
        if (c.signal.aborted) return
        put(append ? { items: [...list.items, ...next.items], more: next.more } : next)
        if (append) return
        const first = next.items.find((row) => 'ref' in row)
        selected = current.current || (first && 'ref' in first ? first.ref.id : '')
      }
      if (!selected) return
      if (!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(selected))
        throw Error('请从左侧选择一份有效分工。')
      const b = await api<Board>('/duties/' + selected, c.signal)
      if (c.signal.aborted) return
      verifyBoard(b, selected)
      verifyChange(b)
      for (const row of b.stations) if (row) assertEdition(row.item, row.item.ref.id)
      current.current = selected
      set(b)
      if (!quiet) {
        history.replaceState(null, '', address(selected))
        anchor.current?.scrollTo(0, 0)
        if (window.innerWidth <= 720) anchor.current?.scrollIntoView({ block: 'start' })
      }
    } catch (e) {
      if (!c.signal.aborted) {
        warn(message(e))
        set(undefined)
      }
    } finally {
      if (!c.signal.aborted) {
        wait(false)
        active.current = null
      }
    }
  }
  useEffect(() => {
    if (editing) return
    void load()
    const refresh = () => {
      if (!document.hidden && current.current) void load(current.current, false, true)
    }
    const timer = window.setInterval(refresh, 12000)
    window.addEventListener('focus', refresh)
    return () => {
      window.clearInterval(timer)
      window.removeEventListener('focus', refresh)
      active.current?.abort()
      active.current = null
    }
  }, [editing])
  if (editing?.change && editing.base)
    return (
      <DutyChange
        brand={brand}
        base={editing.base}
        close={(b) => {
          if (b) {
            current.current = b.ref.id
            set(b)
          }
          edit(undefined)
        }}
      />
    )
  if (editing)
    return (
      <DutyEditor
        brand={brand}
        base={editing.base}
        close={(b) => {
          if (b) {
            current.current = b.ref.id
            set(b)
          }
          edit(undefined)
        }}
      />
    )
  return (
    <div className="pr-shell rs-book du-book">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>测量分工</b>
        <span className="pr-sub">M12 · 两段外圆</span>
        <div className="pr-actions">
          <button className="st-new" onClick={() => edit({})}>
            <Plus size={16} />
            新建分工
          </button>
          <a href={recordURL()}>
            <ArrowLeft size={16} />
            工位方案
          </a>
        </div>
      </header>
      <div className="rs-pages">
        <aside aria-label="分工记录">
          <div className="rs-heading">
            <h2>分工记录</h2>
            <button aria-label="刷新分工" disabled={busy} onClick={() => void load()}>
              <RefreshCw size={16} />
            </button>
          </div>
          {list.items.map((s) =>
            'unavailable' in s ? (
              <p key={s.unavailable} className="rs-error">
                有一版分工无法核对
              </p>
            ) : (
              <button
                className="rs-choice"
                key={s.ref.id}
                aria-current={s.ref.id === board?.ref.id}
                onClick={() => void load(s.ref.id)}
              >
                <span>
                  <b>{s.title}</b>
                  <small>第 {s.revision} 版</small>
                </span>
                <span>
                  <small>{brief(s)}</small>
                  <small>{labels[s.decision]}</small>
                </span>
                <span className="rs-number">
                  任务 {s.series.slice(0, 8)} · 原件 {s.source.slice(0, 8)}
                </span>
              </button>
            )
          )}
          {list.more && (
            <button className="rs-more" disabled={busy} onClick={() => void load('', true)}>
              更早的分工
            </button>
          )}
          {!list.items.length && !busy && !error && (
            <p className="du-meta">确认分工后在这里按版查阅。</p>
          )}
        </aside>
        <main>
          <div className="rs-reader" ref={anchor}>
            {error ? (
              <p className="rs-error" role="alert">
                {error}
              </p>
            ) : busy ? (
              <p role="status">读取分工与设计版本…</p>
            ) : board ? (
              <Overview
                b={board}
                edit={() => edit({ base: board })}
                change={() => edit({ base: board, change: true })}
                visit={(s) => void load(s)}
              />
            ) : (
              <div className="du-empty">
                <h1>两段外圆，各由哪个工位测量？</h1>
                <p>
                  选择一份阶梯轴
                  STEP，在模型上核对两个被测段。工作台会计算能否一次摆放、两次靠挡的位置和各自的定位余量。
                </p>
                <button className="primary st-start" onClick={() => edit({})}>
                  从工件开始
                </button>
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  )
}
