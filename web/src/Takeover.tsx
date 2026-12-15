import { useState, useEffect, useRef, type ReactNode } from 'react'
import { ArrowLeft, ArrowUpRight, ArrowDownToLine, ArrowUp, Undo2 } from 'lucide-react'
import { api } from './practiceData'
import { recordURL, type Ref } from './recordStudy'
import { checked, saved, type Save, type RecordItem } from './metrologyStudy'
import MetrologyScene from './MetrologyScene'
import { Evidence, Consequences } from './ImpactPanel'
import {
  type Station,
  type Reply,
  type Query,
  type Focus,
  type Command,
  type Note,
  type Page,
  type Part,
  verify,
  match,
  validateNote,
  checkAnswer,
  focusParam,
  address,
  parts,
  token,
  uid,
  valid,
} from './takeoverStudy'
import { locationFor } from './insertStudy'
import './takeover.css'

const shell =
  'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell mt-shell mr-shell tk-shell'
const examples = [
  '大轴交线总偏差改为 ±32 μm，哪里受影响？',
  '如果 P01 远端只到 12.5 mm 呢？',
  '沿用原测头还能测吗？',
]
const initial: Focus = { d: 20, part: 'shaft', code: 'P01', pose: 'nominal', mode: 'installed' }
function locate(a: Reply | null) {
  const s = a?.analysis?.report.focus
  if (!s) return initial
  const [d, code, pose, part] = s
  return { d, code, pose, part, mode: 'local' } as Focus
}
const date = (v: string) => new Date(v).toLocaleString('zh-CN', { hour12: false })
export default function Takeover({ brand }: { brand: ReactNode }) {
  const params = new URLSearchParams(location.search),
    id = params.get('takeover') || '',
    seal = params.get('basis')
  const [w, set] = useState<Station>(),
    [page, list] = useState<Page>()
  const [f, focus] = useState<Focus>(initial),
    [text, write] = useState(''),
    [a, answer] = useState<Reply | null>(null),
    [note, pin] = useState<Note>()
  const [busy, wait] = useState(''),
    [problem, warn] = useState(''),
    [info, tell] = useState('')
  const [trial, show] = useState(false),
    [confirm, ask] = useState(false),
    [why, reason] = useState('')
  const request = useRef<AbortController | null>(null),
    scroll = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null)
  const item = w?.data.record,
    detail = a?.analysis?.report
  const locked = !!w?.project.locked || !!problem || !!busy
  function top() {
    scroll.current?.scrollTo({ top: 0 })
    if (window.innerWidth <= 820 && scroll.current && scroll.current.getBoundingClientRect().top < 0)
      scroll.current.scrollIntoView({ block: 'start' })
  }
  function mark(ref: Ref, view: Focus, n?: Note) {
    history.replaceState(null, '', address(recordURL(), ref, view, n?.ref))
    focus(view)
  }
  function jump(v: Partial<Focus>) {
    if (!item || busy) return
    mark(item.ref, { ...f, ...v }, note)
  }
  function reveal(v: Partial<Focus>) {
    jump(v)
    if (window.innerWidth <= 720) stage.current?.scrollIntoView({ block: 'start' })
  }
  async function run(s: string, fn: (signal: AbortSignal) => Promise<void>) {
    request.current?.abort()
    const ctrl = new AbortController()
    request.current = ctrl
    wait(s)
    warn('')
    tell('')
    try {
      await fn(ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted)
        warn(e instanceof Error && !(e instanceof TypeError) ? e.message : '连接或回执不完整，请重开。')
    } finally {
      if (!ctrl.signal.aborted) wait('')
    }
  }
  function browse(cursor?: string | null) {
    void run('核对已保存的双规格工位…', async (signal) => {
      const next = await api<Page>(
        '/takeover' + (cursor ? '?before=' + encodeURIComponent(cursor) : ''),
        signal
      )
      signal.throwIfAborted()
      if (next.items.some((row) => !token(row.ref) || row.versions.length !== 5))
        throw Error('工位列表不完整，请刷新。')
      list({ items: [...(cursor ? (page?.items ?? []) : []), ...next.items], before: next.before })
    })
  }
  async function load(
    signal: AbortSignal,
    identity: string,
    basis: string | null,
    n: Ref | null,
    view?: Focus
  ) {
    if (!uid(identity) || (basis !== null && !valid(basis)) || (n && !token(n)))
      throw Error('工位或通知链接不完整，请从列表重新进入。')
    const v = await api<Station>('/takeover/open', signal, { identity, seal: basis, note: n })
    signal.throwIfAborted()
    checked(v.data, v.data.parent, v.assembly, { identity })
    verify(v, identity, basis, n)
    const selected = v.notes.find((x) => n && match(x.ref, n))
    set(v)
    write('')
    answer(v.selected)
    pin(selected)
    show(false)
    ask(false)
    mark(v.data.record.ref, view ?? locate(v.selected), selected)
    top()
  }
  useEffect(() => {
    if (id)
      void run('核对工位依据，恢复两套工作位…', (signal) =>
        load(
          signal,
          id,
          seal,
          params.has('notice') || params.has('stamp')
            ? { id: params.get('notice') ?? '', seal: params.get('stamp') ?? '' }
            : null,
          focusParam(params, initial)
        )
      )
    else browse()
    return () => request.current?.abort()
  }, [])
  function analyze(apply = false) {
    if (!w || !item || locked || trial || (!apply && !text.trim())) return
    const q: Query = apply
      ? detail!.query
      : { meter: item.ref, target: f.d, line: f.code, intent: text.trim().replace(/[\n\r\t]+/g, ' ') }
    void run(apply ? '复核依据与试算结果…' : '按两种规格复查支承和测线…', async (signal) => {
      const reply = await api<Reply>('/takeover/analyze', signal, q)
      signal.throwIfAborted()
      checkAnswer(w, q, reply)
      if (reply.analysis) {
        const preview = reply.analysis.report.after
        checked({ ...w.data, preview }, w.data.parent, w.assembly, {
          base: item.ref,
          spec: preview.report.spec,
          intent: '',
        })
      }
      if (
        apply &&
        (!reply.analysis?.report.canTry || reply.analysis.fingerprint !== a?.analysis?.fingerprint)
      )
        throw Error('分析内容已变化，未试算。')
      if (reply.analysis) mark(item.ref, locate(reply), apply ? note : undefined)
      else mark(item.ref, f)
      show(apply)
      answer(reply)
      ask(false)
      if (!apply) {
        pin(undefined)
        if (reply.analysis) write('')
      }
      top()
    })
  }
  function remember() {
    if (!item || !a?.analysis || note || locked) return
    const cmd: Command = {
      query: a.analysis.report.query,
      expected: a.analysis.fingerprint,
      operation: crypto.randomUUID(),
    }
    void run('只保存本次分析…', async (signal) => {
      const res = await api<{ note: Note }>('/takeover/save', signal, cmd)
      signal.throwIfAborted()
      validateNote(res.note, item.ref, cmd)
      pin(res.note)
      mark(item.ref, f, res.note)
      set((prev) => (prev ? { ...prev, notes: [res.note, ...prev.notes].slice(0, 20) } : prev))
      tell('已保存分析。原量程版未动。')
    })
  }
  function save() {
    if (!item || !detail || !confirm || !trial || locked || !why.trim()) return
    const cmd: Save = {
      operation: crypto.randomUUID(),
      spec: detail.after.report.spec,
      expected: detail.after.fingerprint,
      base: item.ref,
      note: why.trim(),
    }
    void run('复核版本，另存量程条件…', async (signal) => {
      const res = await api<{ record: RecordItem }>('/metrology/save', signal, cmd)
      signal.throwIfAborted()
      saved(res.record, cmd)
      history.replaceState(null, '', address(recordURL(), res.record.ref, f))
      await load(signal, res.record.ref.id, res.record.ref.seal, null, f)
      tell('已另存第 ' + res.record.revision + ' 版。实体未改，仍待量测组确认。')
    })
  }
  function download(entry: Note | RecordItem) {
    const module = 'revision' in entry ? 'metrology' : 'takeover'
    void run('核对原件和归档摘要…', async (signal) => {
      const res = await fetch('/api/practice/' + module + '/handover', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(entry.ref),
      })
      if (!res.ok) throw Error((await res.json()).detail || '交接文件无法取回。')
      const data = await res.blob()
      const sum = Array.from(
        new Uint8Array(await crypto.subtle.digest('SHA-256', await data.arrayBuffer())),
        (n) => n.toString(16).padStart(2, '0')
      ).join('')
      signal.throwIfAborted()
      if (entry.sha256 !== sum) throw Error('下载文件与保存时不一致。')
      const url = URL.createObjectURL(data),
        link = document.createElement('a')
      link.download = 'M12-' + module + '-' + entry.ref.id.slice(0, 8) + '.zip'
      link.href = url
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 30000)
      tell('已核对并下载交接文件。')
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>工位接手</b>
      <span className="pr-sub">
        {w ? w.project.title + ' · 量程第 ' + item!.revision + ' 版' : '双规格外圆测量'}
      </span>
      <div className="pr-actions">
        <a href={id ? address(recordURL()) : recordURL() + '&batches='}>
          <ArrowLeft size={15} />
          {id ? '工位列表' : '双规格评审'}
        </a>
      </div>
    </header>
  )
  const message = (
    <>
      {problem && (
        <div className="ba-warn" role="alert">
          {problem}{' '}
          <button className="ba-link" onClick={() => location.reload()}>
            重开工位
          </button>
        </div>
      )}
      <div className="ba-status" role="status">
        {busy || info}
      </div>
    </>
  )
  if (!id)
    return (
      <div className={shell}>
        {header}
        <main className="tk-list">
          <div>
            <div className="tk-heading">
              <h1>已存工位</h1>
              <a href={recordURL() + '&batches='}>
                新建双规格评审 <ArrowUpRight size={14} />
              </a>
            </div>
            <p>从已保存的量程版恢复装配和工程依据。历史版可回看和下载。</p>
            {page?.items.map((row) => (
              <a key={row.ref.id} className="tk-card" href={address(recordURL(), row.ref)}>
                <div className="tk-heading">
                  <h2>
                    {row.title} · 量程第 {row.versions[4]} 版
                  </h2>
                  <span>
                    {row.locked ? '历史 · 只读' : '可分析'} <ArrowUpRight size={14} />
                  </span>
                </div>
                <p>{row.note}</p>
                <small>
                  项目 {row.series.slice(0, 8)}　评审 {row.versions[0]} · 详设 {row.versions[1]} · 安装{' '}
                  {row.versions[2]} · 保持 {row.versions[3]}　{date(row.time)}
                </small>
              </a>
            ))}
            {page && !page.items.length && (
              <p className="tk-empty">
                还没有工位。先从双规格评审建立两批工件，完成机械详设、安装与保持，保存一次量程评审后即可在这里接手。
              </p>
            )}
            {message}
            {page?.before && (
              <button className="ba-link" disabled={!!busy} onClick={() => browse(page.before)}>
                查看更早版本
              </button>
            )}
          </div>
        </main>
      </div>
    )
  if (!w || !item)
    return (
      <div className={shell}>
        {header}
        <div className="mt-wait">{message}</div>
      </div>
    )
  const r = (trial ? detail!.after : w.data.preview).report,
    b = r.states.find((t) => t.diameter === f.d)!,
    l = b.lines.find((t) => t.code === f.code)!
  const old = w.project.locked
  const dirty = !!text.trim() && !!detail
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          <div className="wc-switch" aria-label="工件规格">
            {r.states.map((v) => (
              <button
                key={v.diameter}
                aria-pressed={b.diameter === v.diameter}
                onClick={() => jump({ d: v.diameter })}
              >
                Ø{v.diameter} · {v.land}
              </button>
            ))}
          </div>
          <MetrologyScene
            assembly={w.assembly}
            b={b}
            line={l}
            pose={f.pose}
            reserve={r.spec.reserve}
            choose={(code, pose) => jump({ code, pose })}
            station={{
              trial,
              mode: f.mode,
              selected: f.part,
              setMode: (mode) =>
                jump({
                  mode,
                  ...(mode !== 'installed' && !['head', 'shaft', 'seat'].includes(f.part)
                    ? { part: 'shaft' as const }
                    : {}),
                }),
              highlight: (key) => {
                if (Object.hasOwn(parts, key)) jump({ part: key as Part })
              },
            }}
          />
        </section>
        <aside className="wc-panel" aria-busy={!!busy}>
          <div className="wc-scroll" ref={scroll}>
            <div className="tk-heading tk-top">
              <h2>
                Ø{f.d} · {parts[f.part]} · {f.code}
              </h2>
              <span>
                {trial
                  ? '临时试算 · 未保存'
                  : (old ? '历史 · 只读' : '已存工位') + ' · 量程 ' + item.revision}
              </span>
            </div>
            <p>{item.form.note}</p>
            {item.form.base && !trial && (
              <a href={address(recordURL(), item.form.base, f)}>回看上一量程版</a>
            )}
            {old && (
              <p className="tk-risk">
                已有新版。仅显示本版存档，未跟随上游改动。
                {!match(item.ref, item.latest) && (
                  <a href={address(recordURL(), item.latest, f)}>查看最新量程</a>
                )}
              </p>
            )}
            {!old && !trial && (
              <section className="tk-form">
                <div>
                  <textarea
                    aria-label="变更通知"
                    maxLength={200}
                    disabled={locked}
                    rows={2}
                    value={text}
                    onChange={(e) => write(e.target.value)}
                    placeholder="工艺或量测条件变了，想先看哪些影响？"
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                        e.preventDefault()
                        analyze()
                      }
                    }}
                  />
                  <button
                    className="primary"
                    aria-label="分析影响"
                    disabled={locked || !text.trim()}
                    onClick={() => analyze()}
                  >
                    <ArrowUp size={18} />
                  </button>
                </div>
                <div className="tk-objects">
                  {['大轴 ±32 μm', 'P01 远端', '沿用原测头'].map((v, i) => (
                    <button key={v} onClick={() => write(examples[i])} disabled={locked}>
                      {v}
                    </button>
                  ))}
                </div>
                <small>本地核对交线总偏差、测线端点和预留。分析不会修改工位。</small>
              </section>
            )}
            {confirm && (
              <label className="tk-confirm">
                另存为新的量程评审版，已有版本保留。只保存条件，无实体变更。
                <textarea
                  aria-label="另存说明"
                  maxLength={140}
                  rows={3}
                  disabled={locked}
                  value={why}
                  onChange={(e) => reason(e.target.value)}
                />
              </label>
            )}
            {a && !detail && (
              <div className="tk-risk" role="alert">
                {a.reply}
              </div>
            )}
            {detail && (
              <>
                <div className="tk-quote">
                  <small>
                    {note ? '已存分析' : '本次假设'} · {note ? date(note.created) : '未保存'}
                    {dirty ? ' · 新问题尚未提交' : ''}
                  </small>
                  <p>{detail.query.intent}</p>
                  <small>
                    提问时选中 Ø{detail.query.target} / {detail.query.line}，按通知中明确的对象优先核对。
                  </small>
                </div>
                {note &&
                  !dirty &&
                  !trial &&
                  detail.kind === 'root' &&
                  detail.primary === 'height' &&
                  detail.after.report.spec.root32 === 32 &&
                  detail.after.report.spec.root20 === 30 &&
                  w.data.preview.report.spec.root20 === 30 &&
                  w.data.preview.report.spec.root32 === 30 && (
                    <a href={locationFor(note)} className="ri-open">
                      核对大轴支承改型
                      <ArrowUpRight size={16} />
                    </a>
                  )}
                <Consequences r={detail} w={w} jump={reveal} trial={trial} />
              </>
            )}
            <Evidence w={w} f={f} jump={reveal} />
            <button className="ba-link" disabled={!!busy || !!problem} onClick={() => download(item)}>
              下载量程包
            </button>
            <div className="tk-heading">
              <h2>本版的影响记录</h2>
              <span>最近 20 条 · 未采用</span>
            </div>
            {!w.notes.length && <p>暂无已存分析。</p>}
            {w.notes.map((n) => (
              <button
                className="tk-card"
                key={n.ref.id}
                aria-pressed={!!note && match(note.ref, n.ref)}
                disabled={trial || !!busy || !!problem}
                onClick={() =>
                  void run('重新核对本次通知…', (s) => load(s, item.ref.id, item.ref.seal, n.ref))
                }
              >
                <small>
                  {date(n.created)} · 提问时选中 Ø{n.form.query.target} / {n.form.query.line}
                </small>
                {n.form.query.intent}
              </button>
            ))}
          </div>
          <footer>
            {message}
            {confirm ? (
              <>
                <button disabled={!!busy} onClick={() => ask(false)}>
                  返回核对
                </button>
                <button className="primary" disabled={locked || !why.trim()} onClick={save}>
                  确认另存
                </button>
              </>
            ) : trial ? (
              <>
                <button
                  disabled={!!busy}
                  onClick={() => {
                    show(false)
                    tell('已回到保存值。')
                    top()
                  }}
                >
                  <Undo2 size={15} />
                  撤回试算
                </button>
                <button
                  className="primary"
                  disabled={locked}
                  onClick={() => {
                    reason(
                      '试算评审 · ' + detail!.query.intent.slice(0, 95) + ' 仅调整需求条件，实物未改。'
                    )
                    ask(true)
                    top()
                  }}
                >
                  保存试案
                </button>
              </>
            ) : detail ? (
              <>
                {note ? (
                  <button disabled={!!busy || !!problem} onClick={() => download(note)}>
                    <ArrowDownToLine size={14} />
                    下载影响包
                  </button>
                ) : (
                  <button disabled={locked || dirty} onClick={remember}>
                    保存分析
                  </button>
                )}
                {!old && detail.canTry && (
                  <button className="primary" disabled={locked || dirty} onClick={() => analyze(true)}>
                    带入试算 <ArrowUpRight size={15} />
                  </button>
                )}
              </>
            ) : (
              <button disabled={!!busy || !!problem} onClick={() => download(item)}>
                <ArrowDownToLine size={14} />
                下载本版
              </button>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
}
