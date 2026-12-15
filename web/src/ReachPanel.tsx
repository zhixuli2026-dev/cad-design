import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowLeft, LockKeyhole, MoveHorizontal } from 'lucide-react'
import { api } from './practiceData'
import { assertDeclared, declaration, scopes, type Edition, type Scope, type Ref } from './recordStudy'
import type { Review } from './replacementStudy'
import './reach.css'

const options: Scope[] = ['trial', 'prefer', 'hard']
const meaning: Record<Scope, string> = {
  trial: '只记录这一版的取值。后续换件按新任务复算。',
  prefer: '能沿用就保留。确需调整时可随换件一起采纳。',
  hard: '改参和另存都保留。换件要改变尺寸时，必须另填变更依据。',
}
export function ReachPanel({
  item,
  saved,
  visit,
}: {
  item: Edition
  saved: (v: Edition) => void
  visit: (ref: Ref) => void
}) {
  const c = item.control,
    value = item.report.reach
  const [editing, edit] = useState(false)
  const [scope, choose] = useState<Scope>(c?.scope ?? 'trial')
  const [reason, note] = useState('')
  const [busy, wait] = useState(false),
    [error, warn] = useState('')
  const [ack, confirm] = useState(false)
  const active = useRef<AbortController | null>(null)
  const attempt = useRef({ key: '', id: '' })
  const release = c?.scope === 'hard' && scope !== 'hard'
  const direction = item.report.sign < 0 ? '−Y' : '＋Y'
  const label = scopes[c?.scope ?? 'trial']
  const plane = +(item.report.sign * (24 + value)).toFixed(6)
  const ready = !busy && scope !== c?.scope && !!reason.trim() && (!release || ack)
  useEffect(() => () => active.current?.abort(), [])
  function reset() {
    warn('')
    note('')
    choose(c?.scope ?? 'trial')
    confirm(false)
    edit(false)
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!ready) return
    const key = JSON.stringify([scope, reason.trim()])
    if (key !== attempt.current.key) attempt.current = { key, id: crypto.randomUUID() }
    const request = declaration(item, scope, reason, attempt.current.id)
    const controller = new AbortController()
    active.current = controller
    wait(true)
    warn('')
    try {
      const res = await api<{ record: Edition }>('/records/reach', controller.signal, request)
      if (controller.signal.aborted) return
      assertDeclared(item, request, res.record)
      saved(res.record)
    } catch (e) {
      if (!controller.signal.aborted)
        warn(e instanceof Error ? e.message : '未收到回执，可按相同内容重试或查阅列表。')
    } finally {
      if (!controller.signal.aborted) wait(false)
    }
  }
  return (
    <section aria-label="外伸约束" className="reach-line">
      <div className="reach-bar">
        <b>
          {c?.scope === 'hard' ? <LockKeyhole size={15} /> : <MoveHorizontal size={16} />}止挡外伸{' '}
          {value} mm · {label}
        </b>
        {!editing && <button onClick={() => edit(true)}>{c ? '变更约束' : '设定外伸约束'}</button>}
      </div>
      {(c || editing) && (
        <p>
          {item.datum} · 沿总装 {direction}，从 Y {item.report.sign * 24} 至定位面 Y {plane} mm。
        </p>
      )}
      {c && (
        <>
          <p>
            {c.origin === c.updated ? '依据' : '初始依据'}　{c.source}
          </p>
          {c.prior && (
            <p>
              {c.event === 'amend' || c.event === 'adjust' ? (
                <>
                  外伸由 {c.prior.reach} 改为 {value} mm。
                  {c.event === 'amend' ? '硬点变更' : '随换件调整'}　{c.reason}
                </>
              ) : (
                <>
                  原为{scopes[c.prior.scope]}。{c.event === 'release' ? '已解除原硬点。' : ''}
                </>
              )}
            </p>
          )}
          <p>{meaning[c.scope]}</p>
          {item.ref.id !== c.updated && (
            <button className="reach-origin" onClick={() => visit(c.base)}>
              <ArrowLeft size={14} />
              查看设定前的版本
            </button>
          )}
        </>
      )}
      {editing && (
        <form onSubmit={submit}>
          <fieldset disabled={busy}>
            <legend>换件时怎样处理这个尺寸？</legend>
            <div className="reach-tabs">
              {options.map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={scope === v}
                  onClick={() => {
                    choose(v)
                    confirm(false)
                    warn('')
                  }}
                >
                  {scopes[v]}
                </button>
              ))}
            </div>
            <p>{meaning[scope]}</p>
            <label>
              {release ? '解除依据' : '约束依据'}
              <input
                type="text"
                value={reason}
                required
                maxLength={180}
                placeholder="接口编号、图样或协商结论"
                onChange={(e) => note(e.target.value)}
              />
            </label>
            {release && (
              <label className="reach-check">
                <input
                  type="checkbox"
                  checked={ack}
                  onChange={(e) => confirm(e.currentTarget.checked)}
                  required
                />
                确认解除 {value} mm 项目硬点，新版改为{scopes[scope]}
              </label>
            )}
          </fieldset>
          {error && (
            <p role="alert" className="rs-error">
              {error}
            </p>
          )}
          <div className="reach-bar">
            <small role="status">{busy ? '重读原件，确认外伸与定位…' : '仅追加一版，几何不变。'}</small>
            <button disabled={busy} type="button" onClick={reset}>
              取消
            </button>
            <button className="primary" disabled={!ready} type="submit">
              {release ? '解除硬点并保存' : '保存外伸约束'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
export function ReachImpact({
  report: r,
  disabled,
  change,
}: {
  report: Review
  disabled: boolean
  change: (near: boolean) => void
}) {
  const rule = r.control,
    i = r.impact,
    p = r.proposal
  if (!rule || !i) return null
  const near = r.query.strategy === 'nearest'
  return (
    <section className="reach-diff" aria-label="外伸影响">
      <b>
        {scopes[rule.scope]} · {rule.reach} mm
      </b>
      <p>当前依据　{rule.reason}</p>
      {r.outcome === 'keep' && <p>沿用原外伸，定位面仍在总装 Y {rule.datumY} mm。</p>}
      {r.outcome === 'rebuild' && p && i.available && (
        <>
          <p>
            原位 {r.current.rays.map((x) => x.code + ' ' + (x.name || '未命中')).join('，')}。图样要求测{' '}
            {r.current.target?.name}。
          </p>
          <p>
            外伸可用 {i.available.join(' 至 ')} mm。试改为 {p.reach} mm，改动 {Math.abs(i.delta!)}{' '}
            mm，定位余量 {p.slack} mm。
            {p.slack === 0 ? '已到窗口边界，未留额外余量。' : ''}
          </p>
          <p>
            定位面 Y {rule.datumY} → {+(p.y + (rule.side === 'left' ? -36 : 36)).toFixed(6)}{' '}
            mm。重建止挡，保留螺钉与孔位。
            {i.requiresChange ? '硬点尚未变更。' : '采纳后按新尺寸优先保留。'}
          </p>
          <div className="reach-tabs">
            <button
              type="button"
              aria-pressed={!near}
              disabled={disabled || !near}
              onClick={() => change(false)}
            >
              优先余量
            </button>
            <button
              type="button"
              aria-pressed={near}
              disabled={disabled || near}
              onClick={() => change(true)}
            >
              最小改动 · {i.nearest} mm
            </button>
          </div>
        </>
      )}
    </section>
  )
}
