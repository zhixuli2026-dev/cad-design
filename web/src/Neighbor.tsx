import { useEffect, useRef, useState } from 'react'
import { LockKeyhole, Plus } from 'lucide-react'
import { version } from './model'
import type { MeshData, Relation, XYZ } from './model'
import type { Report } from './Incoming'
import { get, service } from './ReviewPanel'
import type { Historical, Item } from './ReviewPanel'
import type { RecordPair } from './Compare'
import './neighbor.css'

export type Guard = { ref: Item['ref']; clearance: string; source: string; confirmed: boolean }
export type Identity = Pick<Item, 'ref' | 'title' | 'source' | 'issue' | 'placement' | 'proof'>
export type NeighborDraft = {
  item?: Identity
  mesh?: MeshData
  bounds?: number[]
  clearance: string
  source: string
  confirmed: boolean
}
export type Contact = Relation & {
  id: string
  passed: boolean
  exactGap: number
  closest?: [XYZ, XYZ]
  zone?: number[]
}
export type Preflight = {
  item: Identity
  bounds?: number[]
  clearance: number
  limit: string
  issues: string[]
  minimum: number
}
export type FixedPart = Preflight & { report: Omit<Report, 'mesh'>; gaps: Record<string, number> }
type Listing = { head: number; next: string | null; items: (Item | { broken: true; id: string })[] }
export const fixedColor = 0xd69a46
export function include(a: number[], b?: number[]) {
  return !b ? a : a.map((v, i) => (i < 3 ? Math.min(v, b[i]) : Math.max(v, b[i])))
}
export function marker(pair?: Pick<Contact, 'zone' | 'closest'>): XYZ[] | undefined {
  if (!pair?.zone) return pair?.closest
  const b = pair.zone
  return Array.from(
    { length: 8 },
    (_, i) => [b[i & 1 ? 3 : 0], b[i & 2 ? 4 : 1], b[i & 4 ? 5 : 2]] as XYZ
  )
}
export function identity(item: Identity) {
  const p = item.placement
  return (
    <>
      <p>
        {item.source} · {item.issue} · {version(p.base)} · 实例 {item.ref.id.slice(0, 8)}
      </p>
      <p>
        原点 ({[p.x, p.y, p.z].join(', ')}) mm · 旋转 ({[p.rx, p.ry, p.rz].join(', ')})°
      </p>
    </>
  )
}
export function NeighborPicker({
  record,
  value,
  onChange,
  busy,
}: {
  record: RecordPair
  value?: NeighborDraft
  onChange: (next?: NeighborDraft) => void
  busy: boolean
}) {
  const [options, setOptions] = useState<Item[]>([])
  const [next, more] = useState<string | null>(null)
  const [loading, wait] = useState(false)
  const [err, error] = useState('')
  const ctl = useRef<AbortController | null>(null)
  const revision = record.state.revision
  const enabled = !!value
  const id = value?.item?.ref.id
  const loaded = !!value?.mesh
  async function list(cursor?: string) {
    ctl.current?.abort()
    const c = new AbortController()
    ctl.current = c
    wait(true)
    error('')
    try {
      const page = await get<Listing>(service + (cursor ? '?before=' + cursor : ''), c.signal)
      if (c.signal.aborted) return
      if (page.head !== revision) throw Error('工位已更新，请重新比对。')
      const rows = page.items.filter(
        (i): i is Item =>
          'ref' in i && i.ref.id !== record.before.ref.id && i.ref.id !== record.after.ref.id
      )
      setOptions((prev) => (cursor ? [...prev, ...rows] : rows))
      more(page.next)
    } catch (e) {
      if (!c.signal.aborted) error(e instanceof Error ? e.message : '记录读取失败')
    } finally {
      if (!c.signal.aborted) wait(false)
    }
  }
  useEffect(() => {
    if (enabled) void list()
    return () => ctl.current?.abort()
  }, [enabled])
  useEffect(() => {
    if (!value?.item || loaded) return
    const start = value,
      item = value.item
    const c = new AbortController()
    if (item.placement.base !== revision) {
      error('该固定件属于旧工位。请先按现版复查另存，再重新选择。')
      return
    }
    get<Historical>(service + '/' + item.ref.id, c.signal)
      .then((data) => {
        if (c.signal.aborted) return
        if (
          data.head !== revision ||
          data.state.revision !== revision ||
          data.item.ref.seal !== item.ref.seal ||
          data.item.ref.id !== item.ref.id ||
          data.report.sha256 !== item.placement.sha256
        )
          throw Error('邻件或工位已变，请重新比对。')
        onChange({ ...start, mesh: data.report.mesh, bounds: data.report.bounds, confirmed: false })
      })
      .catch((e) => {
        if (!c.signal.aborted) error(e instanceof Error ? e.message : '无法读取固定件')
      })
    return () => c.abort()
  }, [id, loaded])
  if (!value)
    return (
      <section className="nb-empty">
        <button
          className="incoming-text"
          disabled={busy}
          onClick={() => onChange({ source: '', clearance: '', confirmed: false })}
        >
          <Plus size={15} />
          加入固定邻件
        </button>
        <small>仅检查工位本体与新件</small>
      </section>
    )
  const items = value.item && !options.some((o) => o.ref.id === id) ? [value.item, ...options] : options
  return (
    <section className="adj-fields nb-edit">
      <div className="incoming-inline">
        <h3>
          <LockKeyhole size={15} />
          固定邻件
        </h3>
        <button
          className="incoming-text"
          disabled={busy}
          onClick={() => {
            onChange()
            error('')
          }}
        >
          移除邻件
        </button>
      </div>
      <label>
        固定件评估
        <select
          disabled={busy || loading}
          value={id ?? ''}
          onChange={(e) => {
            const item = items.find((i) => i.ref.id === e.target.value)
            error('')
            onChange({ item, confirmed: false, source: '', clearance: '' })
          }}
        >
          <option value="">选择一条独立记录</option>
          {items.map((i) => (
            <option key={i.ref.id} value={i.ref.id} disabled={i.placement.base !== revision}>
              {i.title} · {i.ref.id.slice(0, 8)} · {version(i.placement.base)}
              {i.placement.base !== revision ? ' 需复查' : ''}
            </option>
          ))}
        </select>
      </label>
      {loading && <small>读取评估…</small>}
      {next && (
        <button className="incoming-text" disabled={loading || busy} onClick={() => void list(next)}>
          更多评估
        </button>
      )}
      {!loading && !options.length && !next && (
        <p>需要另一条现版 STEP 评估。原件相同也可独立试放另存。</p>
      )}
      {err && <p role="alert">{err}</p>}
      {value.item && (
        <>
          {identity(value.item)}
          {value.item.placement.sha256 === record.after.placement.sha256 && (
            <p>与新件共用原件，按独立实例固定。</p>
          )}
          {!loaded && !err && <p role="status">正在重算邻件原评估…</p>}
          <div className="nb-inputs">
            <label>
              两件净空 mm
              <input
                value={value.clearance}
                placeholder="如 1"
                inputMode="decimal"
                maxLength={12}
                disabled={busy || !loaded}
                onChange={(e) => onChange({ ...value, clearance: e.target.value, confirmed: false })}
              />
            </label>
            <label>
              邻件净空来源
              <input
                value={value.source}
                placeholder="如 边界 K03"
                maxLength={64}
                disabled={busy || !loaded}
                onChange={(e) => onChange({ ...value, source: e.target.value, confirmed: false })}
              />
            </label>
          </div>
          <label className="cmp-confirm">
            <input
              type="checkbox"
              disabled={busy || !loaded || !value.clearance.trim() || !value.source.trim()}
              checked={value.confirmed}
              onChange={(e) => onChange({ ...value, confirmed: e.target.checked })}
            />
            已确认邻件位姿固定及净空依据
          </label>
        </>
      )}
    </section>
  )
}
export function PairInfo({ pair, required }: { pair: Contact; required: number }) {
  return (
    <div className="nb-info">
      <p className={pair.passed ? 'adj-pass' : 'adj-fail'}>
        两件
        {pair.status === 'interference'
          ? '交叠 ' + pair.volume + ' mm³'
          : pair.status === 'contact'
            ? '接触'
            : '净空 ' + Number(pair.exactGap.toFixed(7)) + ' mm'}{' '}
        · 要求 ≥ {required} mm
      </p>
      {pair.status === 'separate' && !pair.passed && Number(pair.exactGap.toFixed(7)) >= required && (
        <p className="adj-fail">临界值待复核。舍入前为 {pair.exactGap} mm，低于下限，已排除。</p>
      )}
      {pair.boxOverlap && pair.status === 'separate' && <p>包围盒重叠，实体仍分离。</p>}
      {pair.closest && (
        <small>
          最近点 ({pair.closest[0].join(', ')}) 至 ({pair.closest[1].join(', ')}) mm
        </small>
      )}
      {pair.zone && (
        <small>
          交叠包围盒{' '}
          {['X', 'Y', 'Z']
            .map((axis, i) => axis + ' ' + pair.zone![i] + ' 至 ' + pair.zone![i + 3])
            .join(' · ')}{' '}
          mm
        </small>
      )}
    </div>
  )
}
