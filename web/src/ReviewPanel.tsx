import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, FileBox, Save } from 'lucide-react'
import { version } from './model'
import type { Inspection, Stored } from './coverage'
import type { Sight, Reading } from './Sight'
import type { Travel, Trip } from './Travel'
import type { Deviation, RangeResult } from './Deviation'
import type { Contact, Preflight, Guard } from './Neighbor'
import type { MeshData, Relation } from './model'
import type { Report, State } from './Incoming'
import './reviews.css'

export const service = '/api/projects/support/incoming/reviews'
type Reference = { id: string; seal: string }
type Placement = {
  x: number
  y: number
  z: number
  rx: number
  ry: number
  rz: number
  base: number
  sha256: string
}
export type Item = {
  ref: Reference
  title: string
  verdict: string
  source: string
  issue: string
  proof: string
  created: string
  placement: Placement
  parent: Reference | null
  adjustment?: {
    inspection?: Stored
    sight?: Reading
    travel?: Trip
    deviation?: RangeResult
    nominalRecommended?: number | null
    neighbors?: Preflight[]
    pairs?: Contact[]
    withoutNeighbors?: number | null
    request: {
      neighbors?: Guard[]
      inspection?: Inspection
      sight?: Sight
      travel?: Travel
      deviation?: Deviation
      source: string
      permission: string
      direction: string
      limit: string
      step: string
      instruction: string
    }
    offset: number
    minimum: number
    target: number
    recommended: number | null
    selected: number
    receipt: string
  }
}
export type Previous = { item: Item; report: Omit<Report, 'mesh'> }
export type Historical = {
  neighborMeshes?: MeshData[]
  item: Item
  report: Report
  state: State
  head: number
  comparison: Previous | null
}
type Metadata = Pick<Item, 'title' | 'source' | 'issue'>
type Page = { items: (Item | { broken: true; id: string })[]; next: string | null; head: number }

export async function checked(response: Response) {
  if (!response.ok) {
    const reason = await response.json().catch(() => null)
    throw Error(reason?.detail || '未能读取评估，请检查工作台连接。')
  }
  return response
}
export async function get<T>(url: string, signal: AbortSignal): Promise<T> {
  return (await checked(await fetch(url, { signal, cache: 'no-store' }))).json()
}
export const positionOf = (p: Placement) => ({
  x: String(p.x),
  y: String(p.y),
  z: String(p.z),
  rx: String(p.rx),
  ry: String(p.ry),
  rz: String(p.rz),
})
export const shortDate = (i: Item) =>
  new Date(i.created).toLocaleString('zh-CN', {
    hour12: false,
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })

export function ReviewList({ onOpen }: { onOpen: (i: Item) => void }) {
  const [page, setPage] = useState<Page>()
  const [error, setError] = useState('')
  const [cursors, move] = useState<string[]>([])
  const [tick, retry] = useState(0)
  useEffect(() => {
    const ctl = new AbortController()
    setError('')
    setPage(undefined)
    const before = cursors.at(-1)
    get<Page>(service + (before ? '?before=' + before : ''), ctl.signal)
      .then((result) => {
        if (!ctl.signal.aborted) setPage(result)
      })
      .catch((err) => {
        if (!ctl.signal.aborted) setError(err.message)
      })
    return () => ctl.abort()
  }, [cursors, tick])
  return (
    <div className="review-list">
      <h2>本项目评估 {page && <small>现版 {version(page.head)}</small>}</h2>
      {error ? (
        <p role="alert">
          {error}{' '}
          <button className="incoming-text" onClick={() => retry(tick + 1)}>
            重试
          </button>
        </p>
      ) : !page ? (
        <p role="status">正在读取…</p>
      ) : !page.items.length ? (
        <p>还没有评估记录。检查装卸后点「保存评估」，下次可找回原件和工位。</p>
      ) : (
        <>
          <p>按保存时间排列。打开时先核验原件，再按记录版次复算。</p>
          {page.items.map((i) =>
            'broken' in i ? (
              <p role="alert" key={i.id}>
                记录 {i.id.slice(0, 8)} 校验失败，无法打开。
              </p>
            ) : (
              <button className="review-entry" key={i.ref.id} onClick={() => onOpen(i)}>
                <b>{i.title}</b>
                <span className={page.head === i.placement.base ? '' : 'incoming-alert'}>
                  {page.head === i.placement.base ? '' : '历史 '}
                  {version(i.placement.base)}
                </span>
                <span>
                  {i.source} · {i.issue}
                </span>
                <ChevronRight size={16} />
                <small>
                  原点 ({i.placement.x}, {i.placement.y}, {i.placement.z}) mm · 旋转 ({i.placement.rx},{' '}
                  {i.placement.ry}, {i.placement.rz})°
                </small>
                <small>
                  <strong className={i.verdict === '公称分离' ? 'incoming-ok' : 'incoming-alert'}>
                    {i.verdict}
                  </strong>{' '}
                  · {shortDate(i)} · {i.placement.sha256.slice(0, 10)}
                </small>
              </button>
            )
          )}
          {(page.next || !!cursors.length) && (
            <div className="incoming-inline">
              <button
                className="secondary"
                disabled={!cursors.length}
                onClick={() => move(cursors.slice(0, -1))}
              >
                <ChevronLeft size={14} />
                上一页
              </button>
              <button
                className="secondary"
                disabled={!page.next}
                onClick={() => page.next && move([...cursors, page.next])}
              >
                下一页
                <ChevronRight size={14} />
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

export function ReviewForm({
  file,
  report,
  proof,
  draft,
  previous,
  onSaved,
  onDismiss,
  busy,
  setBusy,
}: {
  file: File
  report: Report
  proof: string
  draft: ReturnType<typeof positionOf>
  previous?: Previous
  onSaved: (item: Item) => void
  onDismiss: () => void
  busy: boolean
  setBusy: (saving: boolean) => void
}) {
  const defaults = previous?.item
  const [values, fill] = useState<Metadata>({
    title: defaults?.title || '',
    source: defaults?.placement.sha256 === report.sha256 ? defaults.source : '',
    issue: defaults?.placement.sha256 === report.sha256 ? defaults.issue : '',
  })
  const [error, fail] = useState('')
  const operation = useRef({ key: '', id: '' })
  const keys = ['title', 'source', 'issue'] as const
  const names = ['评估名称', '原件来源', '原件版次']
  const sample = ['如 右侧检测头让位', '如 量测组', '如 H01-B']
  async function save() {
    if (busy) return
    setBusy(true)
    fail('')
    try {
      const meta = { ...values, proof, parent: defaults?.ref ?? null }
      const key = JSON.stringify(meta)
      if (operation.current.key !== key) operation.current = { key, id: crypto.randomUUID() }
      const headers = JSON.stringify({ ...meta, operation: operation.current.id }).replace(
        /[^ -~]/g,
        (c) => '\\u' + c.charCodeAt(0).toString(16).padStart(4, '0')
      )
      const placement = {
        base: report.base,
        sha256: report.sha256,
        ...Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v)])),
      }
      const response = await checked(
        await fetch(service, {
          method: 'POST',
          cache: 'no-store',
          body: file,
          headers: {
            'Content-Type': 'application/octet-stream',
            'X-Cad-Intent': 'local-workbench',
            'X-Cad-Placement': JSON.stringify(placement),
            'X-Cad-Review': headers,
          },
        })
      )
      const data = await response.json()
      if (data.item.proof !== proof || data.item.ref.id !== operation.current.id)
        throw Error('保存回执不符，请打开记录核对。')
      onSaved(data.item)
    } catch (e) {
      fail(e instanceof Error ? e.message : '保存未确认，请查看评估记录或重试。')
    } finally {
      setBusy(false)
    }
  }
  return (
    <form
      className="review-form"
      onSubmit={(e) => {
        e.preventDefault()
        void save()
      }}
    >
      <h2>
        <FileBox size={16} />
        {previous ? '另存对照评估' : '保存评估'}
      </h2>
      <p>将原件、位姿、来源和复核结果保存到本项目。工位 {version(report.base)} 不变。</p>
      {keys.map((k, i) => (
        <label key={k}>
          {names[i]}
          <input
            value={values[k]}
            disabled={busy}
            required
            maxLength={[48, 64, 32][i]}
            placeholder={sample[i]}
            onChange={(e) => fill({ ...values, [k]: e.currentTarget.value })}
          />
        </label>
      ))}
      <small>只填获准保存的来源与版次，不填文件路径。录入信息未经签署。</small>
      {error && <p role="alert">{error}</p>}
      <div className="incoming-inline">
        <button type="button" className="secondary" onClick={onDismiss} disabled={busy}>
          返回检查结果
        </button>
        <button className="primary" type="submit" disabled={busy || keys.some((k) => !values[k].trim())}>
          <Save size={15} />
          {busy ? '复算并保存中…' : '确认保存'}
        </button>
      </div>
    </form>
  )
}

const metric = (row: Relation) =>
  row.status === 'interference'
    ? '干涉 ' + row.volume + ' mm³'
    : row.status === 'contact'
      ? '接触'
      : '分离 ' + row.gap + ' mm'
const format = (r: Report['segments'][number]) =>
  r.meets || r.status !== 'separate' ? metric(r) : metric(r) + ' · 净空不足'
const relationNames: Record<string, string> = {
  shaft: '轴件',
  base: '基座',
  seat: '支承座',
  guide: '导向座',
  pin: '定位销',
  retracted: '退销',
}
export function ReviewDelta({
  previous,
  report,
  draft,
  onOpen,
}: {
  previous: Previous
  report: Report
  draft: ReturnType<typeof positionOf>
  onOpen: () => void
}) {
  const old = previous.report
  const from = previous.item.placement
  const changes = (Object.keys(draft) as (keyof typeof draft)[]).filter(
    (k) => Number(draft[k]) !== from[k]
  )
  const pathSame = JSON.stringify(old.station.points) === JSON.stringify(report.station.points)
  const same = old.sha256 === report.sha256
  const flags = Array.from(
    new Set([...Object.keys(old.installed), ...Object.keys(report.installed)])
  ).filter((k) => {
    const a = old.installed[k],
      b = report.installed[k]
    return !a || !b || metric(a) !== metric(b)
  })
  return (
    <div className="review-delta" aria-label="评估差异">
      <div className="incoming-inline">
        <h3>与「{previous.item.title}」对照</h3>
        <button className="incoming-text" onClick={onOpen}>
          打开起点
        </button>
      </div>
      <p>
        {previous.item.source} · {previous.item.issue} · {shortDate(previous.item)}
      </p>
      <dl>
        <dt>原件</dt>
        <dd>
          {same ? (
            '摘要相同'
          ) : (
            <>
              摘要改变 · {old.sha256.slice(0, 8)} → {report.sha256.slice(0, 8)}
              <br />
              体积 {old.volume} → {report.volume} mm³
            </>
          )}
        </dd>
        <dt>位姿</dt>
        <dd>
          {changes.length
            ? changes
                .map(
                  (k) =>
                    k.toUpperCase() +
                    ' ' +
                    from[k] +
                    ' → ' +
                    Number(draft[k]) +
                    (k.startsWith('r') ? '°' : ' mm')
                )
                .join('，')
            : '输入不变'}
        </dd>
        <dt>工位</dt>
        <dd>
          {old.base === report.base
            ? version(old.base) + ' 不变'
            : version(old.base) + ' → ' + version(report.base)}
          {old.seat !== report.seat && ' · 座体原件改变'}
          {old.station.original !== report.station.original && ' · 原检测头改变'}
          {old.station.shaftZ !== report.station.shaftZ && (
            <>
              <br />
              轴高 {old.station.shaftZ.toFixed(6)} → {report.station.shaftZ.toFixed(6)} mm
            </>
          )}
          {JSON.stringify(old.station.stop) !== JSON.stringify(report.station.stop) && ' · 止挡改变'}
        </dd>
        <dt>路径</dt>
        <dd>
          {pathSame ? '节点相同' : '节点改变，分列两条路径'}
          {old.station.target !== report.station.target &&
            ' · 目标 ' +
              (old.station.target ?? '未设') +
              ' → ' +
              (report.station.target ?? '未设') +
              ' mm'}
        </dd>
      </dl>
      {pathSame
        ? report.segments.map((row, i) => (
            <p className="review-measure" key={i}>
              第 {i + 1} 段 · {format(old.segments[i])} → {format(row)}
              {old.segments[i].witness &&
                row.witness &&
                old.segments[i].status === 'interference' &&
                row.status === 'interference' &&
                old.segments[i].witness?.point.join() !== row.witness.point.join() && (
                  <>
                    <br />
                    复现位移 (Y, Z) · ({old.segments[i].witness?.point.join(', ')}) → (
                    {row.witness.point.join(', ')}) mm
                  </>
                )}
            </p>
          ))
        : [old, report].map((r, k) => (
            <div key={k}>
              <b>{k ? '本次' : '起点'}</b>
              {r.segments.map((row, i) => (
                <p className="review-measure" key={i}>
                  第 {i + 1} 段 · {format(row)}
                </p>
              ))}
            </div>
          ))}
      {!!flags.length && (
        <details>
          <summary>安装关系变化 · {flags.length} 项</summary>
          {flags.map((k) => (
            <p key={k}>
              {relationNames[k]} · {old.installed[k] ? metric(old.installed[k]) : '无'} →{' '}
              {report.installed[k] ? metric(report.installed[k]) : '无'}
            </p>
          ))}
        </details>
      )}
      {!same && <p>摘要仅判断文件字节。请另核局部基准和实际改动区域。</p>}
    </div>
  )
}
