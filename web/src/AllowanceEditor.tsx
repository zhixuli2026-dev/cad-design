import { useEffect, useRef } from 'react'
import type { AxialPose, Input, Term } from './AxialPanel'
import './allowances.css'

const keys = ['edge', 'travel', 'locate'] as const
type Key = (typeof keys)[number]
const names = { edge: '折边', travel: '实际让位', locate: '端面定位' }
const roles = { edge: '量测组', travel: '控制组', locate: '机械组' }
const gain = (key: Key) => (key === 'locate' ? -1 : 1)
type Draft = { low: string; high: string; owner: string; reference: string; withdraw: boolean }
export type Edits = Partial<Record<Key, Draft>>
type Entry = { key: Key; gain: number } & (
  | { withdraw: true }
  | { low: number; high: number; owner: string; reference: string }
)
export type Changes = { datum: 'end'; direction: '+Y'; links: Entry[] }
export type Amendment = { initial: Input; changes: Changes; from: 'adopted' | 'sample' | 'unknown' }
export type Impact = {
  original: {
    offset: number
    travel: number
    before: AxialPose
    after: AxialPose | null
    target: number
    remaining: number
    difference: number | null
    status: 'unknown' | 'limit' | 'pass' | 'short'
  } | null
  missing: { key: Key; owner: string }[]
}
export function changesFor(edits: Edits): Changes | undefined {
  const links: Entry[] = []
  for (const key of keys) {
    const r = edits[key]
    if (!r) continue
    const term = { key, gain: gain(key) }
    if (r.withdraw) links.push({ ...term, withdraw: true })
    else
      links.push({
        ...term,
        low: Number(r.low),
        high: Number(r.high),
        owner: r.owner.trim(),
        reference: r.reference.trim(),
      })
  }
  return links.length ? { datum: 'end', direction: '+Y', links } : undefined
}
export const origin = (t: Term) =>
  t.source === 'sample' ? '演练' : t.source === 'manual' ? '手改' : t.owner + ' · ' + t.reference
const fmt = (n: number) => String(Number(n.toFixed(4)))
const allowance = (t?: Term) => (t ? fmt(t.low) + ' 至 ' + fmt(t.high) : '待补')
const titles = { low: '下偏差', high: '上偏差', owner: '责任方', reference: '版本或会议编号' }
export function AllowanceEditor({
  seed,
  edits,
  set,
  review,
  busy,
  known,
}: {
  seed?: Input
  edits: Edits
  set: (v: Edits) => void
  review: boolean
  busy: boolean
  known: boolean
}) {
  const detail = useRef<HTMLDetailsElement>(null)
  const count = Object.keys(edits).length
  useEffect(() => {
    if (review && detail.current) detail.current.open = false
  }, [review])
  return (
    <details
      ref={detail}
      className="allowances"
      onInvalidCapture={() => {
        if (detail.current) detail.current.open = true
      }}
    >
      <summary>
        偏差与来源{' '}
        <span>{count ? count + ' 项试改' : known ? '已采用' : seed ? '演练输入' : '分项录入'}</span>
      </summary>
      <p>总装 +Y，单位 mm。符号表示对间隙的贡献方向。只改本次收到的条件。</p>
      {keys.map((key) => {
        const prev = seed?.links.find((t) => t.key === key)
        const row = edits[key]
        const label = names[key]
        function amend(withdraw: boolean) {
          set({
            ...edits,
            [key]: {
              low: prev ? String(prev.low) : '',
              high: prev ? String(prev.high) : '',
              owner: prev?.owner ?? roles[key],
              reference: '',
              withdraw,
            },
          })
        }
        function reset() {
          const next = { ...edits }
          delete next[key]
          set(next)
        }
        return (
          <div className="allowance-item" key={key}>
            <div className="allowance-title">
              <b>
                {label} {gain(key) > 0 ? '＋' : '−'}
              </b>
              <span>{allowance(prev)}</span>
              {row ? (
                <button type="button" disabled={busy} onClick={reset}>
                  取消{label}试改
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => amend(false)}
                    disabled={busy}
                    aria-label={(prev ? '修订' : '录入') + label}
                  >
                    {prev ? '修订' : '录入'}
                  </button>
                  {prev && (
                    <button
                      type="button"
                      onClick={() => amend(true)}
                      disabled={busy}
                      aria-label={'撤回' + label}
                    >
                      撤回
                    </button>
                  )}
                </>
              )}
            </div>
            <small>{prev ? origin(prev) : roles[key] + ' · 未给条件'}</small>
            {row &&
              (row.withdraw ? (
                <p className="out">试查时撤回此项，采用版保持原样。</p>
              ) : (
                <div className="allowance-fields">
                  {(['low', 'high', 'owner', 'reference'] as const).map((field) => {
                    const number = field === 'low' || field === 'high'
                    return (
                      <label key={field}>
                        {titles[field]}
                        <input
                          aria-label={label + titles[field]}
                          value={row[field]}
                          disabled={busy}
                          required
                          {...(number
                            ? { type: 'number', min: -2, max: 2, step: 0.001 }
                            : {
                                type: 'text',
                                maxLength: field === 'owner' ? 24 : 56,
                                pattern: '.*\\S.*',
                                placeholder: field === 'reference' ? '如 R02' : roles[key],
                              })}
                          onChange={(e) =>
                            set({ ...edits, [key]: { ...row, [field]: e.currentTarget.value } })
                          }
                        />
                      </label>
                    )
                  })}
                </div>
              ))}
          </div>
        )
      })}
      <p>偏差限 ±2，最多三位小数。版本仅作追溯，尚未核实签署。</p>
    </details>
  )
}

export type CompareView = 'before' | 'after'
export function Effects({
  amendment,
  impact,
  inputs,
  active,
  adopted,
  show,
  busy,
}: {
  amendment: Amendment
  impact: Impact
  inputs: Input
  active?: CompareView
  adopted?: number
  show?: (view?: CompareView) => void
  busy?: boolean
}) {
  const orig = impact.original
  return (
    <div className="change-impact">
      <b>{show ? '本次试改' : '采用时的改版依据'}</b>
      {adopted != null && <p className="adopted-margin">已采用方案 · 最小额外余量 {fmt(adopted)} mm</p>}
      {amendment.changes.links.map(({ key }) => {
        const a = amendment.initial.links.find((t) => t.key === key)
        const b = inputs.links.find((t) => t.key === key)
        return (
          <p key={key}>
            {names[key]}　{allowance(a)} → {allowance(b)}
            <br />
            <span>
              {a ? origin(a) : '未给条件'} → {b ? origin(b) : '本次撤回'}
            </span>
          </p>
        )
      })}
      {impact.missing.length > 0 && (
        <p>待补 {impact.missing.map((m) => m.owner + '的' + names[m.key]).join('、')}。</p>
      )}
      {orig && (
        <>
          <p className={show && orig.status === 'short' ? 'out' : ''}>
            {show ? '原动作' : '改版前动作'}让位 {orig.offset}，折边极限 {fmt(orig.before.gap)} →{' '}
            {orig.after ? fmt(orig.after.gap) : '未知'} mm。
            {orig.status === 'unknown'
              ? orig.remaining < 0
                ? '已知项已超出 ' + fmt(-orig.remaining)
                : '还可分配 ' + fmt(orig.remaining)
              : orig.status === 'limit'
                ? '刚好达标，余量为零'
                : orig.status === 'short'
                  ? '距目标还差 ' + fmt(-orig.remaining)
                  : '多出 ' + fmt(orig.remaining)}
            {orig.remaining !== 0 || orig.status === 'unknown' ? ' mm' : ''}。
          </p>
          {show && (
            <div className="seat-switch">
              <button
                type="button"
                aria-pressed={active === 'before'}
                disabled={busy}
                onClick={() => show('before')}
              >
                原动作改前
              </button>
              <button
                type="button"
                aria-pressed={active === 'after'}
                disabled={busy || !orig.after}
                onClick={() => show('after')}
              >
                原动作改后
              </button>
              <button type="button" aria-pressed={!active} disabled={busy} onClick={() => show()}>
                所选方案
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}
