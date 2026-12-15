import { useEffect, useRef, useState } from 'react'
import { CircleCheck, Download, LoaderCircle, PackagePlus, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { recordURL, type Edition, type Ref } from './recordStudy'
import {
  assertExport,
  checkedFile,
  phases,
  problems,
  running,
  ticket,
  type ExportStatus,
  type Recent,
} from './exportStudy'
import './exports.css'

const time = (iso: string) =>
  new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
const message = (e: unknown) => (e instanceof Error ? e.message : '无法取得出件信息，请刷新。')

export function ExportPanel({ item, showLand = false }: { item: Edition; showLand?: boolean }) {
  const [data, show] = useState<ExportStatus>()
  const [busy, update] = useState('')
  const [error, warn] = useState('')
  const [readError, offline] = useState('')
  const [notice, note] = useState('')
  const [reload, again] = useState(0)
  const action = useRef<AbortController | null>(null)
  const pending = useRef<{ operation: string; previous: string | null } | undefined>(undefined)
  const job = data?.job
  const old = data && data.latest.revision > item.revision
  const runningNow = running(job)
  useEffect(() => () => action.current?.abort(), [])
  useEffect(() => {
    if (busy || item.issues.length) return
    const c = new AbortController()
    let timer = 0,
      loading = false
    const poll = async () => {
      if (c.signal.aborted || loading) return
      clearTimeout(timer)
      loading = true
      let delay = 12000
      try {
        const result = await api<ExportStatus>('/exports/' + item.ref.id, c.signal)
        if (c.signal.aborted || action.current) return
        assertExport(item, result)
        show(result)
        offline('')
        if (pending.current && result.job?.id === pending.current.operation) {
          pending.current = undefined
          warn('')
          note('已从出件记录找回这次请求。')
        }
        if (running(result.job)) delay = 1050
      } catch (e) {
        if (!c.signal.aborted && !action.current) {
          show(undefined)
          offline(message(e))
        }
      } finally {
        loading = false
        if (!c.signal.aborted) timer = window.setTimeout(poll, delay)
      }
    }
    void poll()
    window.addEventListener('focus', poll)
    return () => {
      c.abort()
      clearTimeout(timer)
      window.removeEventListener('focus', poll)
    }
  }, [busy, item, reload])

  async function act(mode: 'request' | 'cancel' | 'download') {
    if (action.current || !data) return
    const c = new AbortController()
    action.current = c
    warn('')
    note('')
    update(mode === 'request' ? '正在提交…' : mode === 'cancel' ? '正在取消…' : '核对原件与文件…')
    try {
      if (mode === 'download') {
        const res = await fetch('/api/practice/exports/download', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          signal: c.signal,
          body: JSON.stringify(ticket(data)),
        })
        if (!res.ok) throw Error((await res.json()).detail || '暂时无法下载，请稍后再试。')
        const { name, bytes } = await checkedFile(item, data, res)
        if (c.signal.aborted) return
        const a = document.createElement('a')
        a.href = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }))
        a.download = name
        a.click()
        window.setTimeout(() => URL.revokeObjectURL(a.href), 30000)
        note('已核对摘要，已发起第 ' + item.revision + ' 版下载。')
        return
      }
      const previous = job?.id ?? null
      if (mode === 'request' && pending.current?.previous !== previous) {
        pending.current = { operation: crypto.randomUUID(), previous }
      }
      const payload =
        mode === 'cancel' ? { base: item.ref, id: job!.id } : { base: item.ref, ...pending.current }
      const result = await api<ExportStatus>(
        mode === 'cancel' ? '/exports/cancel' : '/exports',
        c.signal,
        payload
      )
      if (c.signal.aborted) return
      assertExport(item, result)
      if (
        !result.job ||
        (mode === 'cancel'
          ? result.job.id !== previous || result.job.phase !== 'cancelled'
          : result.job.previous !== previous)
      )
        throw Error('出件尝试已变化，请刷新查看。')
      pending.current = undefined
      show(result)
    } catch (e) {
      if (!c.signal.aborted) warn(message(e))
    } finally {
      if (!c.signal.aborted) {
        update('')
        action.current = null
        again((v) => v + 1)
      }
    }
  }
  if (item.issues.length) return null
  const ready = job?.phase === 'ready'
  const label = ready
    ? (showLand ? '下载 ' + item.land + ' · 第 ' : '下载第 ') + item.revision + ' 版'
    : runningNow
      ? '取消出件'
      : job
        ? '重新出件'
        : '后台出件'
  return (
    <section aria-label="本版出件" className="ex-panel">
      <div className="ex-line">
        <strong
          aria-live="polite"
          className={ready ? 'ex-ok' : job?.phase === 'failed' ? 'ex-error' : ''}
        >
          {runningNow ? (
            <LoaderCircle className="ex-turn" size={16} />
          ) : ready ? (
            <CircleCheck size={16} />
          ) : (
            <PackagePlus size={16} />
          )}
          {job ? phases[job.phase] : '固定件包'}
        </strong>
        {data && (
          <button
            className="ex-action"
            disabled={!!busy}
            onClick={() => act(ready ? 'download' : runningNow ? 'cancel' : 'request')}
          >
            {ready && !busy && <Download size={15} />}
            {busy || label}
          </button>
        )}
      </div>
      <div className="ex-info">
        <span>
          第 {item.revision} 版 · {item.land} / {item.datum} · 外伸 {item.report.reach} mm
        </span>
        {old && (
          <a className="ex-older" href={recordURL(data.latest.id)} target="_blank" rel="noreferrer">
            历史版本 · 查看最新第 {data.latest.revision} 版
          </a>
        )}
      </div>
      {job && (
        <div className="ex-info">
          <span>
            {ready ? '生成于' : '更新于'} {time(job.updated)} · 第 {job.attempt} 次
            {job.runs > 1 ? ' · 中断后恢复' : ''}
          </span>
          {job.file && (
            <span>
              {Math.ceil(job.file.size / 1024)} KB · SHA-256 {job.file.sha256.slice(0, 12)}
            </span>
          )}
        </div>
      )}
      {runningNow && <p>可继续设计或关闭页面，稍后从「出件记录」取回。</p>}
      {job?.failure && <p className="ex-error">{problems[job.failure]}</p>}
      {(readError || error) && (
        <p className="ex-error" role="alert">
          {readError || error}{' '}
          <button
            disabled={!!busy}
            onClick={() => {
              warn('')
              again((v) => v + 1)
            }}
          >
            刷新出件
          </button>
        </p>
      )}
      {notice && (ready || runningNow) && <p role="status">{notice}</p>}
    </section>
  )
}

export function ExportList({ current, visit }: { current?: string; visit: (v: Ref) => void }) {
  const [items, set] = useState<Recent['items']>([])
  const [more, extend] = useState(false)
  const [busy, wait] = useState(false)
  const [error, warn] = useState('')
  const active = useRef<AbortController | null>(null)
  const count = useRef(1)
  async function load(append = false, background = false) {
    if (background && active.current) return
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    if (!background) wait(true)
    try {
      const found = append ? [...items] : []
      const n = append ? 1 : count.current
      let more = false
      for (let i = 0; i < n; i++) {
        const last = found.at(-1)
        const result = await api<Recent>(
          last ? '/exports?before=' + encodeURIComponent(last.id) : '/exports',
          c.signal
        )
        if (c.signal.aborted) return
        found.push(...result.items)
        more = result.more
        if (!more) break
      }
      count.current = Math.max(1, Math.ceil(found.length / 30))
      set(
        found.filter(
          (x, i) =>
            'unavailable' in x || found.findIndex((v) => 'ref' in v && v.ref.id === x.ref.id) === i
        )
      )
      extend(more)
      warn('')
    } catch (e) {
      if (!c.signal.aborted) warn(message(e))
    } finally {
      if (!c.signal.aborted) {
        wait(false)
        active.current = null
      }
    }
  }
  useEffect(() => {
    void load()
    const timer = window.setInterval(() => {
      if (!document.hidden) void load(false, true)
    }, 4500)
    return () => {
      clearInterval(timer)
      active.current?.abort()
    }
  }, [])
  return (
    <>
      <div className="rs-heading ex-caption">
        <small>每版显示最近一次</small>
        <button
          aria-label="刷新出件记录"
          disabled={busy}
          onClick={() => {
            count.current = 1
            void load()
          }}
        >
          <RefreshCw size={16} />
        </button>
      </div>
      {error && (
        <p role="alert" className="rs-error">
          {error}
        </p>
      )}
      {items.map((i) =>
        'unavailable' in i ? (
          <p key={i.id} className="rs-error">
            这一版的依据无法核对
          </p>
        ) : (
          <button
            className="rs-choice"
            key={i.id}
            aria-current={current === i.ref.id}
            onClick={() => visit(i.ref)}
          >
            <span>
              <b>{i.title}</b>
              <small>第 {i.revision} 版</small>
            </span>
            <span>
              <small>
                {i.land} · 外伸 {i.reach} mm
              </small>
              <small className={i.phase === 'ready' ? 'rs-ok' : i.phase === 'failed' ? 'rs-error' : ''}>
                {phases[i.phase]}
              </small>
            </span>
            <span className="rs-number">
              方案 {i.series.slice(0, 8).toUpperCase()} · {time(i.updated)}
            </span>
          </button>
        )
      )}
      {!items.length && !error && <p>{busy ? '读取出件记录…' : '在可试装的版本选择「后台出件」。'}</p>}
      {more && (
        <button className="rs-more" disabled={busy} onClick={() => void load(true)}>
          更早的出件
        </button>
      )}
    </>
  )
}
