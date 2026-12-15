import { useEffect, useState, useRef, type ReactNode } from 'react'
import { ArrowDownToLine, ArrowLeft, ArrowUp, ArrowUpRight, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { recordURL } from './recordStudy'
import { address as resumeLink } from './takeoverStudy'
import { mm } from './batchStudy'
import type { Edition as Holding, Result as Assembly } from './holdingStudy'
import {
  checked,
  labels,
  parse,
  raw,
  same,
  saved,
  fields,
  names,
  type Field,
  type Data,
  type Save,
  type Draft,
  type RecordItem,
  type Choice,
  type Code,
  type End,
} from './metrologyStudy'
import MetrologyScene from './MetrologyScene'
import './metrology.css'

const path = '/metrology/'
const side = { near: '近端', far: '远端' }
const show = (s: number[]) => s.join(' – ')
const signed = (x: number) => (x > 0 ? '+' : '') + mm(x, 6)
const status = { inside: '覆盖', outside: '不足', edge: '临界' }
const shell = 'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell mt-shell mr-shell'
const examples = ['按两批反求量程', '试名义量程', '只平移量程', '恢复上游条件']
type Props = {
  parent: Holding
  assembly: Assembly
  identity: string
  link: string
  brand: ReactNode
  back: () => void
}
export default function Metrology({ parent, assembly, identity, link, brand, back }: Props) {
  const [data, set] = useState<Data>(),
    [inputs, update] = useState<ReturnType<typeof raw>>()
  const [pick, select] = useState<Choice>(),
    [text, write] = useState(''),
    [note, reason] = useState('保留测头和基座位置。按两批极限核对量程，待量测组确认。')
  const [busy, wait] = useState(''),
    [problem, warn] = useState(''),
    [info, tell] = useState(''),
    [confirm, ask] = useState(false)
  const request = useRef<AbortController | null>(null),
    operation = useRef<Save | null>(null),
    scroll = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null)
  const r = data?.preview.report,
    item = data?.record
  const old = !!item && item.ref.id !== item.latest.id
  const locked = !!data?.outdated || old || !!busy || !!problem
  const value = inputs ? parse(inputs, parent.ref) : ''
  const dirty = !!r && (typeof value === 'string' || !same(value, r.spec))
  const stored = !!item && item.form.expected === data?.preview.fingerprint
  function address(id = '') {
    history.replaceState(null, '', link + '&meter=' + encodeURIComponent(id))
  }
  function top() {
    scroll.current?.scrollTo({ top: 0 })
  }
  async function run(msg: string, fn: (signal: AbortSignal) => Promise<void>) {
    request.current?.abort()
    const ctrl = new AbortController()
    request.current = ctrl
    wait(msg)
    tell('')
    warn('')
    try {
      await fn(ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted)
        warn(e instanceof Error && !(e instanceof TypeError) ? e.message : '连接或回执不完整，请重开。')
    } finally {
      if (!ctrl.signal.aborted) wait('')
    }
  }
  function read(id = '', spec?: Draft, intent = '', seal?: string) {
    const body = spec
      ? { spec, base: item?.ref ?? null, intent }
      : { hold: parent.ref, identity: id || null }
    void run(spec ? '按两批极限复算…' : '核对保持版、原件和量程决定…', async (signal) => {
      const res = await api<Data>(path + (spec ? 'preview' : 'open'), signal, body)
      signal.throwIfAborted()
      checked(res, parent, assembly, body)
      if (seal && res.record?.ref.seal !== seal) throw Error('版本不符，请重开。')
      set(res)
      update(raw(res.preview.report.spec))
      select(res.preview.report.selected)
      if (!spec && res.record) reason(res.record.form.note)
      if (!['clarify', 'guard'].includes(res.advice.kind)) write('')
      ask(false)
      operation.current = null
      address(res.record?.ref.id)
      top()
      if (spec) tell(res.advice.reply)
    })
  }
  useEffect(() => {
    read(identity)
    return () => request.current?.abort()
  }, [])
  function preview(intent = '') {
    if (!locked && typeof value !== 'string' && (!intent || !dirty)) read('', value, intent)
  }
  function save() {
    if (!data || locked || dirty || stored || !confirm || !note.trim()) return
    const cmd: Save = operation.current ?? {
      operation: crypto.randomUUID(),
      spec: data.preview.report.spec,
      base: item?.ref ?? null,
      expected: data.preview.fingerprint,
      note: note.trim(),
    }
    operation.current = cmd
    void run('复核原件与尺寸链，保存协调条件…', async (signal) => {
      const res = await api<{ record: RecordItem }>(path + 'save', signal, cmd)
      signal.throwIfAborted()
      saved(res.record, cmd)
      set({ ...data, record: res.record })
      address(res.record.ref.id)
      ask(false)
      operation.current = null
      tell('已保存量程第 ' + res.record.revision + ' 版，仍待量测组确认。')
      top()
    })
  }
  function download() {
    if (!item || busy || !stored || dirty) return
    void run('核对交接文件…', async (signal) => {
      const res = await fetch('/api/practice/metrology/handover', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(item.ref),
      })
      if (!res.ok) throw Error((await res.json()).detail || '原包无法取回。')
      const blob = await res.blob()
      const digest = Array.from(
        new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())),
        (n) => n.toString(16).padStart(2, '0')
      ).join('')
      signal.throwIfAborted()
      if (digest !== item.sha256) throw Error('量程包与保存时不一致。')
      const url = URL.createObjectURL(blob),
        a = document.createElement('a')
      a.href = url
      a.download = 'M12-hold-' + parent.revision + '-range-' + item.revision + '.zip'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 30000)
      tell('已核对并下载本版交接包。')
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>量程评审</b>
      <span className="pr-sub">
        保持 {parent.revision}
        {item ? ' · 量程 ' + item.revision : ''}
      </span>
      <div className="pr-actions">
        {item && stored && !dirty && !confirm && (
          <a className="ba-link" href={resumeLink(recordURL(), item.ref)}>
            接手工位
          </a>
        )}
        <button disabled={!!busy && confirm} onClick={back}>
          <ArrowLeft size={16} />
          返回保持版
        </button>
      </div>
    </header>
  )
  const message = (
    <>
      {problem && (
        <div role="alert" className="ba-warn">
          {problem}
          <button className="ba-link" onClick={() => read()}>
            重开量程版
          </button>
        </div>
      )}
      <div role="status" className="ba-status">
        {busy || info}
      </div>
    </>
  )
  if (!data || !r || !inputs || !pick)
    return (
      <div className={shell}>
        {header}
        <div className="mt-wait">{message}</div>
      </div>
    )
  const q = r.spec,
    b = r.states.find((v) => v.diameter === pick.diameter)!,
    l = b.lines.find((v) => v.code === pick.code)!,
    t = b.chain.poses[pick.pose],
    limit = r.selected
  const suggestion = r.recommend.find((v) => v.code === l.code)!
  const title = !r.axisOk
    ? 'Ø' + limit.diameter + ' 轴心高度越界'
    : r.distanceOnly
      ? '两批距离均覆盖'
      : 'Ø' +
        limit.diameter +
        ' · ' +
        limit.code +
        ' ' +
        (limit.pose === 'near' ? '近端' : '远端') +
        status[r.coverage]
  const desc = !r.axisOk
    ? '放宽量程也无法解决支承超差。请先复核交线和支承。'
    : r.coverage === 'edge'
      ? '距边界不超过 0.000001 mm，需再留余量。'
      : '两端各留 ' + q.reserve + ' mm 后，最小余量 ' + signed(r.margin) + ' mm。'
  const batch = (d: 20 | 32, k: Code, pose: End, jump = false) => {
    select({ diameter: d, code: k, pose, kind: 'distance' })
    if (jump && innerWidth <= 820) stage.current?.scrollIntoView({ block: 'start' })
  }
  function input(k: Field) {
    return (
      <label key={k}>
        {names[k]}
        <input
          aria-label={names[k]}
          inputMode={k.startsWith('root') ? 'numeric' : 'decimal'}
          disabled={locked}
          value={inputs![k]}
          onChange={(e) => {
            update({ ...inputs!, [k]: e.target.value })
            tell('')
          }}
        />
      </label>
    )
  }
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
                onClick={() => batch(v.diameter, l.code, pick.pose)}
              >
                Ø{v.diameter} · {v.land}
              </button>
            ))}
          </div>
          <MetrologyScene
            assembly={assembly}
            b={b}
            line={l}
            pose={pick.pose}
            reserve={q.reserve}
            choose={(code, k) => batch(b.diameter, code, k)}
          />
        </section>
        <aside className="wc-panel" aria-label="量程试算" aria-busy={!!busy}>
          <div className="wc-scroll" ref={scroll}>
            {confirm ? (
              <section className="ba-confirm">
                <h1>保存量程第 {(item?.revision ?? 0) + 1} 版</h1>
                <p>
                  {title}。{desc}
                </p>
                <p>
                  保持第 {parent.revision} 版，P01 {show(b.lines[0].test)}，P02 {show(b.lines[1].test)}{' '}
                  mm。两批交线总偏差分别为 ±{q.root20}、±{q.root32} μm。
                </p>
                <label>
                  量程交接说明
                  <input
                    value={note}
                    disabled={!!busy}
                    maxLength={160}
                    onChange={(e) => {
                      reason(e.target.value)
                      operation.current = null
                    }}
                  />
                </label>
                <p>保存本次分析和原始依据。不会替换测头、改写上游决定或确认测量能力。</p>
              </section>
            ) : (
              <>
                <h1>{title}</h1>
                <div className="me-version">
                  <span>
                    两批总评 · {item ? '量程第 ' + item.revision + ' 版' : '协调草案'}
                    {old || data.outdated ? ' · 只读' : dirty || !stored ? ' · 未保存' : ''}
                  </span>
                  {stored && !dirty && item?.form.base && (
                    <button
                      disabled={!!busy}
                      className="ba-link"
                      onClick={() => read(item.form.base!.id, undefined, '', item.form.base!.seal)}
                    >
                      上一量程版
                    </button>
                  )}
                  {old && item && (
                    <button
                      disabled={!!busy}
                      className="ba-link"
                      onClick={() => read(item.latest.id, undefined, '', item.latest.seal)}
                    >
                      最新量程版 {item.latest.revision}
                    </button>
                  )}
                </div>
                {data.outdated && <p className="ba-warn">上游已有新版本，请回到对应版本重新核对。</p>}
                <p className="me-note">{desc}测头和基座位置固定。</p>
                {!old && !data.outdated && (
                  <>
                    <form
                      className="mr-chat"
                      onSubmit={(e) => {
                        e.preventDefault()
                        if (text.trim()) preview(text.trim())
                      }}
                    >
                      <input
                        aria-label="试算意图"
                        disabled={locked || dirty}
                        maxLength={120}
                        value={text}
                        onChange={(e) => write(e.target.value)}
                        placeholder="两批各留 0.2 mm"
                      />
                      <button
                        type="submit"
                        className="primary"
                        aria-label="执行试算"
                        disabled={locked || dirty || !text.trim()}
                      >
                        <ArrowUp size={17} />
                      </button>
                    </form>
                    <div className="mr-quick">
                      {examples.map((k) => (
                        <button key={k} disabled={locked || dirty} onClick={() => preview(k)}>
                          {k}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                <section className="mr-card">
                  <div className="mr-heading">
                    <h2>逐线净余量</h2>
                    <span>单位 mm</span>
                  </div>
                  <div className="mr-cells">
                    <span>规格</span>
                    <span>P01</span>
                    <span>P02</span>
                    {r.states.map((v) => (
                      <div key={v.diameter}>
                        <b>Ø{v.diameter}</b>
                        {v.lines.map((o) => (
                          <button
                            key={o.code}
                            aria-label={'核对 Ø' + v.diameter + ' ' + o.code}
                            data-state={o.candidate.net.state}
                            aria-pressed={v === b && l === o}
                            onClick={() => batch(v.diameter, o.code, o.candidate.net.side, true)}
                          >
                            <strong>{signed(o.candidate.net.margin)}</strong>
                            <small>
                              {side[o.candidate.net.side]} · {status[o.candidate.net.state]}
                            </small>
                          </button>
                        ))}
                      </div>
                    ))}
                  </div>
                  {data.advice.affected.length > 0 && (
                    <p className="mr-micro">
                      涉及 {data.advice.affected.map((x) => 'Ø' + x.replace('-', ' ')).join('、')}
                    </p>
                  )}
                </section>
                <section className="mr-card">
                  <div className="mr-heading">
                    <h2>
                      Ø{b.diameter} · {l.code}
                    </h2>
                    <span>测线 Y {l.origin[1]} · Z 63</span>
                  </div>
                  <p>
                    名义 {mm(l.length, 6)}，{status[l.candidate.nominal.state]}。极限{' '}
                    {show(b.chain.interval.map((x) => +mm(x, 6)))}，{status[l.candidate.full.state]}。
                  </p>
                  <div className="mr-compare">
                    <span>条件</span>
                    <span>距离范围</span>
                    <span>余量</span>
                    <span>原测头</span>
                    <span>{show(l.window)}</span>
                    <span>{signed(l.fixed.full.margin)}</span>
                    <span>上游</span>
                    <span>{show(l.trial)}</span>
                    <span>{signed(l.upstream.full.margin)}</span>
                    <b>试案</b>
                    <b>{show(l.test)}</b>
                    <b>{signed(l.candidate.net.margin)}</b>
                    <span>反求</span>
                    <span>{show(suggestion.span)}</span>
                    <span>待协调</span>
                  </div>
                  <p className="mr-micro">
                    原测头和上游按原公差、不扣新增预留。试案和反求按本次输入。上游
                    {r.source.meter.status === 'declined'
                      ? '已拒绝扩程'
                      : r.source.meter.status === 'trial'
                        ? '仅试算扩程'
                        : '保留原条件'}
                    。
                  </p>
                  {!r.shiftFits && (
                    <p>
                      只平移原量程无法兼顾两批。至少要加 {mm(r.shift[0], 6)}，但大轴近端最多允许加{' '}
                      {mm(r.shift[1], 6)} mm。
                    </p>
                  )}
                </section>
                <section className="mr-card">
                  <div className="mr-heading">
                    <h2>尺寸链 · {labels[pick.pose]}</h2>
                    <span>{b.chain.corners} 组极限</span>
                  </div>
                  <p>
                    Ø{mm(t.d, 2)}，V 面半角 {mm(t.beta, 2)}°，交线高 {mm(t.root, 3)}。轴心 Z {mm(t.z, 6)}
                    ，接触点 |X| {mm(t.x, 6)}。
                  </p>
                  <p>
                    测头 X 22 沿 −X，命中 X {mm(t.hitX, 6)}。几何距离 {mm(t.physical, 6)}，计入安装偏移{' '}
                    {signed(t.offset)} 后读数 {mm(t.reading, 6)} mm。
                  </p>
                  {t.contributions && (
                    <div className="mr-effect">
                      {['直径', '半角', '交线', '安装'].map((k, i) => (
                        <span key={k}>
                          {k}
                          <b>{signed(t.contributions![i])}</b>
                        </span>
                      ))}
                    </div>
                  )}
                  <p className="mr-micro">
                    从名义值依次替换，直径同时影响半径和轴心。交线总偏差已含加工与重复装入。每个来源只计一次。
                  </p>
                  <p>
                    轴心 {b.chain.heights.map((x) => mm(x, 6)).join(' – ')}，要求 59.9 – 60.1。余量{' '}
                    {signed(b.chain.axisMargin)} mm。交线总偏差最多取 ±{b.chain.limitUm} μm。
                  </p>
                  <p>
                    {b.land} · {b.datum} 靠挡。名义测线距新增保持件 {mm(l.gap, 3)}，至测量段边缘最小余量{' '}
                    {mm(l.edgeMargin, 3)} mm。
                  </p>
                </section>
                <section className="mr-card">
                  <div className="mr-heading">
                    <h2>直接试改</h2>
                    <span>距离 mm · 总偏差 μm</span>
                  </div>
                  <div className="mr-form">
                    {fields.map(input)}
                    <button
                      disabled={locked || !dirty || typeof value === 'string'}
                      onClick={() => preview()}
                    >
                      复算两批
                    </button>
                  </div>
                  {dirty && (
                    <p className="me-meter">
                      {typeof value === 'string' ? value : '显示的仍是上次结果，请复算两批。'}
                    </p>
                  )}
                  {r.modified.length > 0 && (
                    <p>
                      试用新交线条件的规格为 {r.modified.map((d) => 'Ø' + d).join('、')}。保持原 ±
                      {r.source.root} μm 时，当前量程{r.originalFits ? '可以' : '无法'}
                      覆盖两批距离和预留。原条件下 {l.code} 建议 {show(suggestion.unchanged)} mm。
                    </p>
                  )}
                  <p className="mr-micro">
                    支持本地短句，也可输入「P01 远端改到 12.5 mm」「大轴交线总偏差 ±32
                    μm」「恢复原量程」。
                  </p>
                </section>
                {item && (
                  <p className="me-note">
                    第 {item.revision} 版说明 · {item.form.note}
                  </p>
                )}
                <p className="me-meter">
                  仅评审距离需求。被测量、校准、重复性、不确定度、表面与受压变形、判废规则仍待量测组确认，不作生产放行。
                </p>
              </>
            )}
          </div>
          <footer>
            {message}
            {confirm ? (
              <>
                <button
                  disabled={!!busy}
                  onClick={() => {
                    ask(false)
                    operation.current = null
                  }}
                >
                  返回核对
                </button>
                <button className="primary" disabled={locked || !note.trim()} onClick={save}>
                  确认保存
                </button>
              </>
            ) : (
              <>
                {(!stored || dirty) && (
                  <button
                    disabled={!!busy}
                    onClick={() => read(item?.ref.id, undefined, '', item?.ref.seal)}
                  >
                    <RefreshCw size={14} />
                    撤销试改
                  </button>
                )}
                {stored && !dirty ? (
                  <button disabled={!!busy || !!problem} className="primary" onClick={download}>
                    <ArrowDownToLine size={16} />
                    下载量程包
                  </button>
                ) : (
                  <button
                    disabled={locked || dirty}
                    className="primary"
                    onClick={() => {
                      tell('')
                      ask(true)
                      top()
                    }}
                  >
                    保存量程版 <ArrowUpRight size={15} />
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
