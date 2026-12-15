import { holdParam, withHold } from './holdingStudy'
import { useState, useEffect, useRef, type ReactNode } from 'react'
import { ArrowLeft, ArrowUpRight, ChevronRight, FileUp, FolderOpen, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { recordURL, type Ref } from './recordStudy'
import { fileHeader, readLocalPart, type LocalPart } from './localStep'
import {
  checkRecord,
  checkView,
  defaults,
  names,
  titles,
  uid,
  type RecordItem,
  type Preview,
  type Query,
  type Row,
  type Save,
} from './batchStudy'
import Mechanism from './Mechanism'
import { Analysis } from './BatchReview'
import ShaftScene from './ShaftScene'
import './batch.css'

type Page = { items: (Row | { unavailable: string })[]; more: boolean }
const address = (id = '') => recordURL() + '&batches=' + encodeURIComponent(id)
const url = '/api/practice/batches/'
const intent = { 'X-Cad-Intent': 'local-workbench' }
const change = <T,>(values: T[], i: number, v: T) => values.map((item, j) => (i === j ? v : item))
const errorText = (e: unknown) => (e instanceof Error ? e.message : '工作台暂不可用。')
const stamp = (s: string) =>
  new Date(s).toLocaleString('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
const info = (f: LocalPart) => ({
  sha256: f.sha256,
  size: f.raw.size,
  brief: '',
  pick: null,
  requiredPitch: null,
})
async function send<T>(raw: LocalPart[], form: Query | Save, signal: AbortSignal) {
  const q = 'query' in form ? form.query : form
  if (
    raw.length !== 2 ||
    raw.some((f, i) => q.parts[i].sha256 !== f.sha256 || q.parts[i].size !== f.raw.size)
  )
    throw Error('工件已变，请重新读取。')
  const res = await fetch(url + ('query' in form ? 'save' : 'plan'), {
    method: 'POST',
    headers: {
      ...intent,
      'X-Cad-Placement': fileHeader(form),
      'Content-Type': 'application/octet-stream',
    },
    signal,
    body: new Blob(raw.map((f) => f.raw)),
  })
  const data = await res.json()
  if (!res.ok) throw Error(data.detail ?? '请检查两件的直径和测量段。')
  return data as T
}
async function blob(action: string, base: Ref, signal: AbortSignal) {
  const res = await fetch(url + action, {
    method: 'POST',
    signal,
    body: JSON.stringify(base),
    headers: { ...intent, 'Content-Type': 'application/json' },
  })
  if (!res.ok) throw Error((await res.json()).detail ?? '无法核对该版原件。')
  return res.blob()
}
export async function samples(signal: AbortSignal) {
  return Promise.all(
    ['20/groove', '32/revision'].map(async (id) => {
      const r = await fetch('/api/practice/shaft/sample/' + id, { signal })
      if (!r.ok) throw Error('样件未就绪，请选择本机文件。')
      return readLocalPart(new File([await r.blob()], 'M12-' + id.slice(0, 2) + '.step'), signal)
    })
  )
}

export function FileControl({
  i,
  name,
  load,
  disabled = false,
}: {
  i: number
  name: string
  load: (file: File) => void
  disabled?: boolean
}) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <>
      <input
        hidden
        type="file"
        ref={ref}
        accept=".step,.stp"
        disabled={disabled}
        aria-label={'工件 ' + (i + 1) + ' STEP'}
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) load(f)
        }}
      />
      <button className="ba-file" disabled={disabled} onClick={() => ref.current?.click()}>
        <FileUp size={16} />
        {name}
      </button>
    </>
  )
}

export default function Batch({ brand }: { brand: ReactNode }) {
  const [detail, setDetail] = useState<string | null>(
    new URLSearchParams(location.search).get('mechanism')
  )
  const [raw, setRaw] = useState<(LocalPart | null)[]>([null, null]),
    [text, write] = useState(['', ''])
  const [x, set] = useState<Preview>(),
    [q, draft] = useState<Query>(),
    [item, saved] = useState<RecordItem>()
  const [title, rename] = useState('两批外圆 · 共用工位'),
    [confirm, ask] = useState(false),
    [signed, sign] = useState(false)
  const [busy, wait] = useState(''),
    [error, warn] = useState(''),
    [note, notify] = useState('')
  const [i, view] = useState(0),
    [beam, ray] = useState(0),
    [focus, light] = useState('')
  const [page, show] = useState<Page>({ items: [], more: false }),
    [editing, edit] = useState(false)
  const active = useRef<AbortController | null>(null),
    panel = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null)
  const [focusEvent, locate] = useState(0)
  const operation = useRef('')
  const frozen = !!item && !editing
  const reset = () => {
    ask(false)
    sign(false)
    operation.current = ''
    notify('')
  }
  function move(j: number, key = '', r = 0) {
    view(j)
    ray(r)
    light(key)
  }
  function jump(d: number | null, key: string, code?: string | null) {
    const j = x?.report.states.findIndex((s) => s.diameter === d) ?? -1
    locate((n) => n + 1)
    move(j < 0 ? i : j, key, code === 'P02' ? 1 : 0)
    if (window.innerWidth <= 820) stage.current?.scrollIntoView({ block: 'start' })
  }
  async function run(label: string, task: (s: AbortSignal) => Promise<void>) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    wait(label)
    warn('')
    notify('')
    try {
      await task(c.signal)
    } catch (e) {
      if (!c.signal.aborted) warn(errorText(e))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  async function evaluate(pair: LocalPart[], query: Query, signal: AbortSignal, base?: RecordItem) {
    const preview = await send<Preview>(pair, query, signal)
    signal.throwIfAborted()
    checkView(preview, query, base)
    reset()
    setRaw(pair)
    set(preview)
    draft(undefined)
    const f = preview.report.decision.first
    const found = preview.report.states.findIndex(
      (s) => s.diameter === (f?.diameter ?? preview.report.decision.range.diameter)
    )
    move(Math.max(0, found), f?.stage === 'select' ? '' : (f?.item ?? 'head'), f?.ray === 'P02' ? 1 : 0)
    panel.current?.scrollTo(0, 0)
  }
  function visit(id: string, expected?: string) {
    void run('核对两个工况和原件…', async (signal) => {
      if (!uid(id)) throw Error('地址无效，请从评审记录选择。')
      const a = await api<RecordItem>('/batches/' + id, signal)
      checkRecord(a, id)
      if (expected && expected !== a.ref.seal) throw Error('列表摘要已变，请刷新。')
      const data = await blob('source', a.ref, signal)
      const query = a.form.query,
        n = query.parts[0].size
      const pair = await Promise.all(
        [data.slice(0, n), data.slice(n)].map((v, k) =>
          readLocalPart(new File([v], 'Ø' + a.proof.report.states[k].diameter + '.step'), signal)
        )
      )
      await evaluate(pair, query, signal, a)
      saved(a)
      rename(a.title)
      edit(false)
      history.replaceState(
        null,
        '',
        address(id) +
          (detail !== null ? '&mechanism=' + encodeURIComponent(detail) : '') +
          (detail && new URLSearchParams(location.search).has('mount')
            ? withHold(
                '&mount=' + encodeURIComponent(new URLSearchParams(location.search).get('mount') ?? ''),
                holdParam()
              )
            : '')
      )
    })
  }
  function list(append = false) {
    void run('读取评审记录…', async (signal) => {
      const last = append ? page.items.at(-1) : undefined
      const before = last && ('ref' in last ? last.ref.id : last.unavailable)
      const data = await api<Page>(
        '/batches' + (before ? '?before=' + encodeURIComponent(before) : ''),
        signal
      )
      if (!signal.aborted) show(append ? { ...data, items: [...page.items, ...data.items] } : data)
    })
  }
  useEffect(() => {
    const id = new URLSearchParams(location.search).get('batches')
    if (id) visit(id)
    else list()
    return () => active.current?.abort()
  }, [])
  function start(demo = false) {
    void run('识别阶梯轴并对齐装配轴向…', async (signal) => {
      const pair = demo ? await samples(signal) : (raw as LocalPart[])
      const parts = pair.map((v, k) => ({ ...info(v), brief: demo ? '' : text[k].trim() }))
      await evaluate(pair, { ...defaults, parts }, signal)
    })
  }
  function load(i: number, file: File) {
    void run('核对文件…', async (signal) => {
      const p = await readLocalPart(file, signal)
      if (!x) {
        setRaw(change(raw, i, p))
        if (raw[i]) write(change(text, i, ''))
        return
      }
      const query = x.report.query
      const pair = change(raw, i, p) as LocalPart[]
      await evaluate(
        pair,
        {
          ...query,
          extension: 0,
          declined: false,
          parts: change(query.parts, i, { ...info(p), requiredPitch: query.parts[i].requiredPitch }),
        },
        signal
      )
    })
  }
  function apply(query: Query) {
    const previous = x?.report.query
    const label =
      previous?.screen !== query.screen
        ? query.screen
          ? '加入试挡片，核对两批首点…'
          : '移除试挡片，核对两批首点…'
        : previous?.extension !== query.extension
          ? '按远端增量 ' + query.extension + ' mm 复算两批…'
          : '正在核对两批，图中仍是上次结果…'
    void run(label, (s) => evaluate(raw as LocalPart[], query, s))
  }
  function choose(face: number) {
    if (busy || !x || frozen || q || confirm) return
    const { part } = x.views[i],
      state = x.report.states[i],
      query = x.report.query,
      partQ = query.parts[i]
    const land = part.part.lands.find((t) => t.face === face && t.diameter === part.diameter)
    const end = part.part.planes.find((t) => t.face === face && t.side !== 'shoulder')
    if (!land && !end) {
      warn('请点选 Ø' + part.diameter + ' 的外圆或最外侧端面。')
      return
    }
    const pick = {
      basis: part.basis,
      target: land?.key ?? state.land?.key ?? null,
      end: end?.key ?? partQ.pick?.end ?? null,
    }
    apply({ ...query, parts: change(query.parts, i, { ...partQ, pick }) })
  }
  function download() {
    if (!item) return
    void run('重新核算并打包两份原件…', async (signal) => {
      const data = await blob('handover', item.ref, signal)
      const href = URL.createObjectURL(data)
      const a = document.createElement('a')
      a.href = href
      a.download = 'M12-batches-v' + item.revision + '.zip'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(href), 30000)
      notify('交接包已生成，含两份 STEP、计算依据和摘要。')
    })
  }
  function save() {
    if (!x || !signed || !title.trim() || q || frozen) return
    const form: Save = {
      operation: operation.current || crypto.randomUUID(),
      decision: 'study',
      base: item?.ref ?? null,
      title: title.trim(),
      expected: x.fingerprint,
      confirm: x.confirm,
      query: x.report.query,
    }
    operation.current = form.operation
    void run('按原件复算并保存评审…', async (signal) => {
      const res = await send<{ record: RecordItem }>(raw as LocalPart[], form, signal)
      signal.throwIfAborted()
      checkRecord(res.record, form.operation, form)
      checkView(x, form.query, res.record)
      saved(res.record)
      rename(res.record.title)
      edit(false)
      reset()
      history.replaceState(null, '', address(form.operation))
      panel.current?.scrollTo(0, 0)
      notify('已保存第 ' + res.record.revision + ' 版评审。原工位不变。')
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>双规格评审</b>
      <span className="pr-sub">
        {item
          ? item.title + ' · 第 ' + item.revision + ' 版' + (editing ? ' · 修订中' : '')
          : 'M12 · 分批检测'}
      </span>
      <div className="pr-actions">
        <a href={x ? address() : recordURL()}>
          <ArrowLeft size={16} />
          {x ? '评审记录' : '工位方案'}
        </a>
      </div>
    </header>
  )
  const flag = (
    <>
      {error && (
        <p role="alert" className="ba-warn">
          {error}
          {x ? ' 仍显示上次结果。' : ''}
        </p>
      )}
      <div role="status" className="ba-status">
        {busy || note}
      </div>
    </>
  )
  const shell = 'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell'
  if (!x)
    return (
      <div className={shell}>
        {header}
        <main className="ba-entry">
          <section>
            <p className="ba-kicker">M12　双测线外圆检测</p>
            <h1>两批轴，能共用一台工位吗？</h1>
            <a className="ba-link" href={recordURL() + '&concept='}>
              从委托比较总体方案 <ArrowUpRight size={16} />
            </a>
            <p>检测头和基座不动，停机换支承。比较两批的止挡、轴高和量程。</p>
            <fieldset disabled={!!busy}>
              {raw.map((f, j) => (
                <div className="ba-input" key={j}>
                  <div className="ba-wrap">
                    <b>工件 {j + 1}</b>
                    <FileControl i={j} name={f ? '更换文件' : '选择 STEP'} load={(f) => load(j, f)} />
                  </div>
                  {f && (
                    <p>
                      {f.name} · {f.sha256.slice(0, 10)}
                    </p>
                  )}
                  <input
                    aria-label={'工件 ' + (j + 1) + ' 委托'}
                    placeholder="可选，例　测 L2，左端定位"
                    value={text[j]}
                    maxLength={96}
                    onChange={(e) => write(change(text, j, e.target.value))}
                  />
                </div>
              ))}
              <div className="ba-actions">
                <button className="primary" disabled={raw.some((f) => !f)} onClick={() => start()}>
                  读入并评审
                  <ChevronRight size={16} />
                </button>
                <button onClick={() => start(true)}>
                  试用两份样件
                  <ArrowUpRight size={16} />
                </button>
                <a className="ba-link" href={recordURL() + '&takeover='}>
                  接手已存工位
                </a>
              </div>
            </fieldset>
            {flag}
            <p className="ba-muted">
              总长 72 mm，Ø20 和 Ø32 实心同轴阶梯轴各一份，每份 ≤ 2
              MiB。顺序不限。读入时原件会传至当前工作台服务，保存评审才会归档。只使用已授权的资料。
            </p>
          </section>
          <section>
            <div className="ba-wrap">
              <h2>评审记录</h2>
              <button className="ba-link" disabled={!!busy} onClick={() => list()}>
                <RefreshCw size={14} />
                刷新
              </button>
            </div>
            {page.items.length === 0 && !busy && (
              <p className="ba-muted">还没有保存的方案。可以先用合成 STEP 比较两个工况。</p>
            )}
            {page.items.map((r) =>
              'ref' in r ? (
                <button
                  className="ba-row"
                  key={r.ref.id}
                  onClick={() => visit(r.ref.id, r.ref.seal)}
                  disabled={!!busy}
                >
                  <span>
                    {r.title} · 第 {r.revision} 版
                  </span>
                  <small>
                    {stamp(r.created)}　{titles[r.outcome]}
                  </small>
                </button>
              ) : (
                <p key={r.unavailable}>该版依据缺失</p>
              )
            )}
            {page.more && (
              <button className="ba-link" disabled={!!busy} onClick={() => list(true)}>
                更早的记录
              </button>
            )}
          </section>
        </main>
      </div>
    )
  if (detail !== null && frozen && item && !busy)
    return (
      <Mechanism
        source={item}
        review={x}
        identity={detail}
        brand={brand}
        back={() => {
          setDetail(null)
          history.replaceState(null, '', address(item.ref.id))
        }}
      />
    )
  const { states, query } = x.report,
    v = x.views[i],
    s = states[i]
  const ready = states.every((t) => t.land)
  const frozenInput = frozen || !!q || confirm
  const disabled = !!busy
  const stopLabel = s.midY === null ? '居中核对 · 未定位' : '工件中点 Y ' + s.midY
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          {busy && (
            <span className="ba-wait" aria-hidden>
              {busy}
            </span>
          )}
          <div className="wc-switch" aria-label="切换上件批次">
            {states.map((t, k) => (
              <button aria-pressed={i === k} key={t.source} onClick={() => move(k)} disabled={disabled}>
                Ø{t.diameter} · {t.land?.name ?? '选段'}
              </button>
            ))}
          </div>
          <ShaftScene
            data={x.data}
            result={v.result}
            study={v.scene}
            shaft={v.part}
            choose={ray}
            select={choose}
            index={beam}
            compare={{
              old: frozenInput,
              first: true,
              stop: v.stop,
              focusEvent,
              focus,
              label: 'Ø' + s.diameter + ' · ' + (focus ? names[focus] + ' · ' : '') + stopLabel,
            }}
          />
        </section>
        <aside className="wc-panel" aria-label="分批检测方案" aria-busy={disabled}>
          <div className="wc-scroll" ref={panel}>
            {frozen && item && (
              <div className="ba-edition">
                <b>第 {item.revision} 版</b>
                {item.outcome !== 'blocked' ? (
                  <button
                    className="ba-link"
                    disabled={disabled}
                    onClick={() => {
                      setDetail('')
                      history.replaceState(null, '', address(item.ref.id) + '&mechanism=')
                    }}
                  >
                    机械详设
                    <ArrowUpRight size={15} />
                  </button>
                ) : (
                  <span className="ba-muted">解决冲突后可做机械详设</span>
                )}
                {item.form.base && (
                  <button
                    className="ba-link"
                    disabled={disabled}
                    onClick={() => visit(item.form.base!.id, item.form.base!.seal)}
                  >
                    上一版
                  </button>
                )}
                {item.latest.id !== item.ref.id && (
                  <button
                    className="ba-link"
                    disabled={disabled}
                    onClick={() => visit(item.latest.id, item.latest.seal)}
                  >
                    最新第 {item.latest.revision} 版
                  </button>
                )}
              </div>
            )}
            <fieldset disabled={disabled}>
              {confirm ? (
                <div className="ba-confirm">
                  <h1>保存这次方案评审</h1>
                  <p>保留两份原始工件、试算、未决项和量程建议。设计仅供评审，现有工位及设备保持原样。</p>
                  <label>
                    评审名称
                    <input
                      maxLength={48}
                      value={title}
                      onChange={(e) => {
                        rename(e.target.value)
                        operation.current = ''
                      }}
                    />
                  </label>
                  {states.map((row, j) => (
                    <button className="ba-row" key={row.source} onClick={() => move(j)}>
                      <b>
                        Ø{row.diameter} · 测 {row.land?.name} · {row.end.name}{' '}
                        {row.end.side === 'left' ? '左' : '右'}端定位
                      </b>
                      <small>
                        局部 +{row.axis} 对齐 +Y · {row.source.slice(0, 10)}
                      </small>
                    </button>
                  ))}
                  <p>
                    量程远端增量 {query.extension} mm · {titles[x.report.decision.outcome]}
                  </p>
                  <label>
                    <input type="checkbox" checked={signed} onChange={(e) => sign(e.target.checked)} />
                    已核对两件的轴向、测量段和定位端
                  </label>
                </div>
              ) : q ? (
                <div className="ba-edit">
                  <h1>修改委托与接口</h1>
                  <p>
                    检测头与基座孔距 {q.pitch} mm
                    保持原位。可以声明安装架要求，核对能否共用。外伸按给定值固定。
                  </p>
                  {q.parts.map((a, j) => (
                    <section className="ba-input" key={a.sha256}>
                      <b>
                        Ø{states[j].diameter} · {states[j].source.slice(0, 10)}
                      </b>
                      <input
                        aria-label={'Ø' + states[j].diameter + ' 委托'}
                        maxLength={96}
                        placeholder="测 L2，左端定位，固定外伸 7"
                        value={a.brief}
                        onChange={(e) =>
                          draft({
                            ...q,
                            parts: change(q.parts, j, { ...a, brief: e.target.value, pick: null }),
                          })
                        }
                      />
                      <label>
                        安装架孔距
                        <select
                          aria-label={'Ø' + states[j].diameter + ' 安装架孔距'}
                          value={a.requiredPitch ?? 0}
                          onChange={(e) =>
                            draft({
                              ...q,
                              parts: change(q.parts, j, {
                                ...a,
                                requiredPitch: +e.target.value || null,
                              }),
                            })
                          }
                        >
                          <option value={0}>随基座</option>
                          <option value={21}>21 mm</option>
                          <option value={22}>22 mm</option>
                        </select>
                      </label>
                    </section>
                  ))}
                  <p>
                    修改文字会清除该件原手选项。留空可重新选面，未指定定位侧时暂按左端。左侧仍显示修改前的方案。
                  </p>
                </div>
              ) : (
                <>
                  <Analysis
                    x={x}
                    i={i}
                    jump={jump}
                    apply={apply}
                    choose={choose}
                    readOnly={frozen}
                    beam={beam}
                  />
                  {!frozen && (
                    <div className="ba-wrap ba-bottom">
                      {editing && (
                        <button
                          className="ba-link"
                          onClick={() => {
                            draft(query)
                            panel.current?.scrollTo(0, 0)
                          }}
                        >
                          改委托或接口
                        </button>
                      )}
                      <FileControl i={i} name={'替换 Ø' + s.diameter} load={(f) => load(i, f)} />
                    </div>
                  )}
                </>
              )}
            </fieldset>
          </div>
          <footer>
            {flag}
            {confirm ? (
              <>
                <button disabled={disabled} onClick={reset}>
                  返回方案
                </button>
                <button
                  disabled={disabled || !signed || !title.trim()}
                  className="primary"
                  onClick={save}
                >
                  保存评审
                </button>
              </>
            ) : q ? (
              <>
                <button
                  disabled={disabled}
                  onClick={() => {
                    draft(undefined)
                    warn('')
                  }}
                >
                  取消修改
                </button>
                <button disabled={disabled} className="primary" onClick={() => apply(q)}>
                  重新评审
                </button>
              </>
            ) : frozen && item ? (
              <>
                {item.ref.id === item.latest.id && (
                  <button
                    disabled={disabled}
                    onClick={() => {
                      edit(true)
                      reset()
                    }}
                  >
                    修订这版
                  </button>
                )}
                <button disabled={disabled} className="primary" onClick={download}>
                  <FolderOpen size={15} />
                  下载交接包
                </button>
              </>
            ) : (
              <>
                {editing && item ? (
                  <button disabled={disabled} onClick={() => visit(item.ref.id, item.ref.seal)}>
                    放弃修订
                  </button>
                ) : (
                  <button
                    disabled={disabled}
                    onClick={() => {
                      draft(query)
                      panel.current?.scrollTo(0, 0)
                    }}
                  >
                    改委托或接口
                  </button>
                )}
                <button
                  className="primary"
                  disabled={!ready || disabled}
                  onClick={() => {
                    ask(true)
                    warn('')
                    panel.current?.scrollTo(0, 0)
                  }}
                >
                  核对并保存
                </button>
              </>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
}
