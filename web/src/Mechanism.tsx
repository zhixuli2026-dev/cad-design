import { holdParam, withHold } from './holdingStudy'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, ArrowUpRight, ArrowDownToLine, RotateCcw, RefreshCw } from 'lucide-react'
import { follow, receipt } from './mechanismProgress'
import { api } from './practiceData'
import { recordURL } from './recordStudy'
import RetainerScene, { objects, type Part } from './RetainerScene'
import ShaftScene from './ShaftScene'
import {
  axialImpact,
  checkDetail,
  checkDetailRecord,
  equal,
  mm,
  span,
  type Detail,
  type DetailRecord,
  type DetailSave,
  type DetailSpec,
  type Preview,
  type RecordItem,
} from './batchStudy'
import { titles, type Report as Joint } from './retainerStudy'
import Mounting from './Mounting'
import './retainer.css'
import './mechanism.css'

const prefix = '/mechanisms/'
const start = (source: RecordItem): DetailSpec => ({
  review: source.ref,
  drives: {},
  mode: 'separate',
  tool: 13,
})
function limits(j: Joint) {
  return j.checks.find((v) => v.id === 'adjacent')!
}
const fmt = (n: number) => mm(n, 4)
const suggest = (s: string) => /^\d{1,2}(?:\.\d{1,3})?$/.test(s)
type Base = { source: RecordItem; review: Preview; identity: string; brand: ReactNode; back: () => void }
type Checking = 'read' | 'edit' | null

export default function Mechanism({ source, review, identity, brand, back }: Base) {
  const [x, set] = useState<Detail>(),
    [record, keep] = useState<DetailRecord | null>(null)
  const [active, select] = useState(0),
    [step, jump] = useState(0),
    [reverse, flip] = useState(false),
    [mode, camera] = useState(1),
    [picked, pick] = useState<Part>()
  const [draft, edit] = useState<Record<string, string>>({}),
    [busy, wait] = useState(''),
    [error, warn] = useState(''),
    [info, tell] = useState('')
  const [mount, setMount] = useState<string | null>(() =>
    identity ? new URLSearchParams(location.search).get('mount') : null
  )
  const [ray, choose] = useState(0)
  const [checking, track] = useState<Checking>(null)
  const [reuse, explain] = useState('')
  const [uncertain, hold] = useState(false)
  const retry = useRef<(() => void) | null>(null)
  const [confirm, ask] = useState(false),
    [note, write] = useState('请核对支承换型和工具规格，量测能力仍需确认。')
  const task = useRef<AbortController | null>(null),
    scroll = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null),
    command = useRef<DetailSave | null>(null)
  const prior = !!record && record.latest.id !== record.ref.id
  const url = (id: string) => recordURL() + '&batches=' + source.ref.id + '&mechanism=' + id
  function goTop() {
    scroll.current?.scrollTo({ top: 0 })
  }
  function showModel() {
    if (window.innerWidth <= 820) stage.current?.scrollIntoView({ block: 'start' })
  }
  function stop() {
    task.current?.abort()
    task.current = null
    track(null)
    wait('')
    tell(x ? '已停止等待，保留上次结果。' : '已停止等待，原评审未改变。')
  }
  async function run(
    message: string,
    fn: (signal: AbortSignal) => Promise<void>,
    action: Checking = null
  ) {
    task.current?.abort()
    const c = new AbortController()
    task.current = c
    track(action)
    wait(message)
    warn('')
    tell('')
    try {
      await fn(c.signal)
    } catch (e) {
      if (!c.signal.aborted) {
        if (action) hold(true)
        warn(
          e instanceof TypeError
            ? '连接中断，请检查工作台后重试。'
            : e instanceof Error
              ? e.message
              : '计算失败，请重新载入该版。'
        )
      }
    } finally {
      if (!c.signal.aborted) {
        track(null)
        wait('')
      }
    }
  }
  function display(candidate: Detail, expected: DetailSpec, signal: AbortSignal, preserve = false) {
    signal.throwIfAborted()
    checkDetail(candidate, expected, source)
    if (
      candidate.views.length !== 2 ||
      candidate.views.some((v) => !v.shaft || !v.meshes.jaw || !v.meshes.screw)
    )
      throw Error('装配视图不完整。')
    const t = candidate.report.states[0].joint
    const conflict = candidate.report.mechanical === 'blocked'
    set(candidate)
    hold(false)
    retry.current = null
    edit(
      Object.fromEntries(Object.entries(candidate.report.groups).map(([k, g]) => [k, String(g.value)]))
    )
    ask(false)
    command.current = null
    if (
      preserve &&
      !conflict &&
      x?.report.mechanical === 'checked' &&
      candidate.report.spec.mode === x.report.spec.mode
    )
      return
    flip(false)
    pick(undefined)
    camera(conflict ? 2 : 1)
    jump(conflict ? t.path.findIndex((p) => p.stage === 'turn') : t.path.length - 1)
    goTop()
  }
  function load(id: string, seal?: string, fresh = false) {
    retry.current = () => load(id, seal, fresh)
    void run(
      '读取指定评审与两份工件…',
      async (signal) => {
        const a = await follow({ review: source.ref, identity: id || null }, fresh, source, signal, wait)
        const v = a.record
        if ((id && v?.ref.id !== id) || (seal && v?.ref.seal !== seal))
          throw Error('找不到指定的机械版本。')
        if (v) checkDetailRecord(v, a.preview.fingerprint)
        display(a.preview, v?.form.spec ?? start(source), signal)
        explain(receipt(a.positions))
        keep(v)
        if (v) write(v.form.note)
        history.replaceState(
          null,
          '',
          url(v?.ref.id ?? '') +
            (v && mount !== null ? withHold('&mount=' + encodeURIComponent(mount), holdParam()) : '')
        )
      },
      'read'
    )
  }
  useEffect(() => {
    load(identity)
    return () => task.current?.abort()
  }, [])
  function save() {
    if (!x || prior || !confirm || !note.trim() || busy || uncertain) return
    const cmd = command.current ?? {
      operation: crypto.randomUUID(),
      spec: x.report.spec,
      expected: x.fingerprint,
      base: record?.ref ?? null,
      note: note.trim(),
    }
    command.current = cmd
    void run('复算接触和安装空间，生成两套总装 STEP…', async (signal) => {
      const res = await api<{ record: DetailRecord }>(prefix + 'save', signal, cmd)
      signal.throwIfAborted()
      checkDetailRecord(res.record, x.fingerprint, cmd)
      keep(res.record)
      ask(false)
      command.current = null
      history.replaceState(null, '', url(res.record.ref.id))
      tell('已保存机械第 ' + res.record.revision + ' 版。量测结论保持原样。')
      goTop()
    })
  }
  function download() {
    if (!record) return
    void run('重查输入、几何和已存交接包…', async (signal) => {
      const res = await fetch('/api/practice' + prefix + 'handover', {
        method: 'POST',
        headers: { 'X-Cad-Intent': 'local-workbench', 'Content-Type': 'application/json' },
        body: JSON.stringify(record.ref),
        signal,
      })
      if (!res.ok) throw Error((await res.json()).detail || '交接包不可用。')
      const blob = await res.blob()
      const hash = Array.from(
        new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())),
        (b) => b.toString(16).padStart(2, '0')
      ).join('')
      signal.throwIfAborted()
      if (hash !== record.sha256) throw Error('交接内容与该版记录不符。')
      const href = URL.createObjectURL(blob),
        a = document.createElement('a')
      a.href = href
      a.download = 'M12-review-' + source.revision + '-assembly-' + record.revision + '.zip'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(href), 30000)
      tell('已核对并下载两套总装与可编辑止挡。')
    })
  }
  const disabled = !!busy
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>机械详设</b>
      <span className="pr-sub">
        {source.title} · 评审 {source.revision}
        {source.latest.id !== source.ref.id ? '（历史）' : ''}
        {record ? ' · 机械 ' + record.revision : ''}
      </span>
      <div className="pr-actions">
        <button onClick={back} disabled={!!busy && confirm}>
          <ArrowLeft size={16} />
          返回评审
        </button>
      </div>
    </header>
  )
  const shell = 'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell'
  const flags = (
    <>
      {error && (
        <p role="alert" className="ba-warn">
          {error}
        </p>
      )}
      {checking ? (
        <div className="me-running">
          <span role="status">{busy}</span>
          <button className="ba-link" onClick={stop}>
            停止等待
          </button>
        </div>
      ) : (
        <div role="status" className="ba-status">
          {info || busy}
        </div>
      )}
      {error && !uncertain && !busy && x && (
        <button className="ba-link" onClick={() => load('')}>
          重开最新机械版
        </button>
      )}
      {uncertain && !busy && (
        <div className="me-retry">
          {retry.current && (
            <button className="ba-link" onClick={() => retry.current?.()}>
              重试核对
            </button>
          )}
          <button className="ba-link" onClick={() => load('')}>
            重开最新机械版
          </button>
        </div>
      )}
    </>
  )
  if (!x) {
    const orig = review.report.states[active]
    const probe = orig.beams[ray]
    return (
      <div className={shell}>
        {header}
        <div className="pr-body">
          <section className="wc-scene">
            <div className="wc-switch" aria-label="原评审工况">
              {review.report.states.map((r, i) => (
                <button key={r.diameter} aria-pressed={i === active} onClick={() => select(i)}>
                  原评审 · Ø{r.diameter}
                </button>
              ))}
            </div>
            <ShaftScene
              data={review.data}
              result={review.views[active].result}
              study={review.views[active].scene}
              shaft={review.views[active].part}
              choose={choose}
              select={() => {}}
              index={ray}
              compare={{
                old: true,
                first: true,
                stop: review.views[active].stop,
                focusEvent: 0,
                focus: '',
                label: '原评审装配',
              }}
            />
          </section>
          <aside className="wc-panel">
            <div className="wc-scroll">
              <h1>从评审第 {source.revision} 版继续</h1>
              <p>沿用选定的工件、端面和安装边界。这里显示原评审，装配核对完成后切换到机械详设。</p>
              {flags}
              {!busy && !uncertain && (
                <button className="ba-link" onClick={() => load(identity)}>
                  <RefreshCw size={15} />
                  重新载入
                </button>
              )}
              <section className="me-section me-prior">
                <h2>
                  Ø{orig.diameter} · {orig.land?.name} · {orig.end.name}{' '}
                  {orig.end.side === 'left' ? '左端' : '右端'}
                </h2>
                <p>
                  外伸 {orig.reach} mm，中点 Y {orig.midY} mm。轴向定位余量 {orig.slack} mm。
                </p>
                <div className="me-beams">
                  <div>
                    <span>测线</span>
                    <span>名义测距 mm</span>
                    <span>原量程 mm</span>
                  </div>
                  {orig.beams.map((v, i) => (
                    <button
                      key={v.code}
                      onClick={() => choose(i)}
                      aria-pressed={i === ray}
                      aria-label={'原评审测线 ' + v.code}
                    >
                      <b>{v.code}</b>
                      <span>{v.length === null ? '待查' : mm(v.length, 4)}</span>
                      <span>{span(v.window)}</span>
                    </button>
                  ))}
                </div>
                <p className="me-reading">
                  {probe.code} 极限测距 {span(probe.distance)} mm。
                </p>
                <p className="me-meter">
                  {review.report.query.extension
                    ? '仅试扩远端 ' + review.report.query.extension + ' mm。'
                    : '保留原量程。'}
                  两批最小量程余量 {mm(review.report.decision.range.currentMargin)} mm，量测组待确认。
                </p>
              </section>
            </div>
          </aside>
        </div>
      </div>
    )
  }
  if (mount !== null && record && record.form.expected === x.fingerprint)
    return (
      <Mounting
        source={record}
        detail={x}
        identity={mount}
        brand={brand}
        link={url(record.ref.id)}
        back={() => {
          setMount(null)
          history.replaceState(null, '', url(record.ref.id))
        }}
      />
    )
  const report = x.report,
    q = report.spec,
    states = report.states,
    s = states[active],
    v = x.views[active],
    j = s.joint,
    g = report.groups[s.group],
    input = draft[s.group],
    blocked = report.mechanical === 'blocked',
    shared = !!report.groups.common,
    margin = limits(j),
    end = j.path.length - 1
  const digits = Object.entries(draft)
  const dirty = digits.some(([k, value]) => !suggest(value) || +value !== report.groups[k].value)
  const bad = digits.find(
    ([k, value]) =>
      !suggest(value) || +value < report.groups[k].limits[0] || +value > report.groups[k].limits[1]
  )
  const saved = !!record && record.form.expected === x.fingerprint
  const fixed = disabled || prior || confirm
  const changed = Object.values(report.groups).some((item) => item.start !== item.value)
  const drives = Object.fromEntries(digits.map(([k, n]) => [k, +n]))
  function rebuild(next: DetailSpec, fresh = false) {
    if (fixed || (!fresh && equal(next, q))) return
    retry.current = () => rebuild(next, fresh)
    void run(
      '读取两份原件与当前版本…',
      async (signal) => {
        const result = await follow(
          { spec: next, base: record?.ref ?? null },
          fresh,
          source,
          signal,
          wait
        )
        if (!equal(record, result.record)) throw Error('当前版本已经改变，请重开最新机械版。')
        display(result.preview, next, signal, true)
        explain(receipt(result.positions))
      },
      'edit'
    )
  }
  function replace(key: string, n: string) {
    if (checking === 'edit') stop()
    retry.current = null
    edit({ ...draft, [key]: n })
    warn('')
    tell('')
  }
  function frame(index: number, m: number, part?: Part) {
    camera(m)
    pick(part)
    jump(index)
    showModel()
  }
  function turn(dir: boolean) {
    flip(dir)
    frame(dir ? end : 0, dir ? 1 : 0)
  }
  function locate(k: number) {
    select(k)
    flip(false)
    frame(end, 1, 'shaft')
  }
  const changedTip =
    record && !saved
      ? '上版为机械 ' + record.revision
      : record
        ? '机械第 ' + record.revision + ' 版'
        : '首次设计'
  const activeFrame = j.path[step]
  const impact = bad ? null : axialImpact(report, drives)
  const cause = impact
    ? (({ stroke: '轴向行程', entry: '工件装入', clip: '止挡外伸' } as Record<string, string>)[
        impact.cause
      ] ?? impact.cause.replace('shoulder-', '台肩 '))
    : ''
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          <div className="wc-switch" aria-label="装配工况">
            {states.map((r, k) => (
              <button
                key={r.diameter}
                aria-pressed={active === k}
                onClick={() => {
                  select(k)
                  pick(undefined)
                }}
              >
                Ø{r.diameter} · {r.joint.land}
              </button>
            ))}
          </div>
          <RetainerScene
            data={review.data}
            result={review.views[active].result}
            parent={{ report: s.axial, meshes: [{ shaft: v.shaft }] }}
            design={{ report: j, meshes: v.meshes }}
            identity={
              'Ø' + s.diameter + ' · ' + j.land + ' · ' + j.datum + '　Y ' + s.axial.position + ' mm'
            }
            index={step}
            mode={mode}
            reverse={reverse}
            picked={picked}
            pick={pick}
            jump={(n) => {
              jump(n)
              pick(undefined)
            }}
            change={(n) => {
              camera(n)
              pick(undefined)
            }}
          />
        </section>
        <aside className="wc-panel" aria-busy={disabled} aria-label="机械装配">
          <div className="wc-scroll" ref={scroll}>
            {confirm ? (
              <section className="ba-confirm">
                <h1>保存机械第 {(record?.revision ?? 0) + 1} 版</h1>
                <p>
                  保留评审第 {source.revision} 版，交接两种工作位置、原件、可编辑止挡与螺钉。
                  {report.head.outcome === 'range' ? '原量程问题仍在。' : '扩程仅为试算。'}
                  未取得量测或生产批准。
                </p>
                {states.map((t) => (
                  <p key={t.diameter}>
                    Ø{t.diameter} · {t.joint.land} · {t.joint.datum}　外伸 {t.joint.reach} mm
                  </p>
                ))}
                <label>
                  交接说明
                  <input
                    maxLength={160}
                    value={note}
                    onChange={(e) => {
                      write(e.target.value)
                      command.current = null
                    }}
                    disabled={disabled}
                  />
                </label>
                <p className="ba-muted">下载的交接包包含两份原始 STEP。请核对资料的使用范围。</p>
              </section>
            ) : (
              <>
                <h1>
                  {blocked ? '两把套筒会相撞' : shared ? '换支承，保留共用止挡' : '分批更换支承和止挡'}
                </h1>
                <div className="me-version">
                  <span>
                    {changedTip}
                    {prior ? ' · 只读' : !saved || dirty ? ' · 未保存' : ''}
                  </span>
                  {record?.form.base && !dirty && saved && (
                    <button
                      className="ba-link"
                      disabled={disabled}
                      onClick={() => load(record.form.base!.id, record.form.base!.seal)}
                    >
                      上一机械版
                    </button>
                  )}
                  {prior && record && (
                    <button
                      className="ba-link"
                      disabled={disabled}
                      onClick={() => load(record.latest.id, record.latest.seal)}
                    >
                      最新机械版 {record.latest.revision}
                    </button>
                  )}
                </div>
                {record && saved && <p className="me-note">{record.form.note}</p>}
                {source.latest.id !== source.ref.id && (
                  <p className="ba-warn">
                    按历史评审 {source.revision} 继续，不会改动评审 {source.latest.revision}。
                  </p>
                )}
                {blocked ? (
                  <div className="me-conflict" role="alert">
                    <p>
                      两轴相距 12 mm。两把 Ø13 套筒同时旋进，重叠 1 mm，距 0.5 mm 要求还差{' '}
                      {fmt(-margin.slack)} mm。
                    </p>
                    <button
                      className="ba-link"
                      onClick={() =>
                        frame(
                          j.path.findIndex((p) => p.stage === 'turn'),
                          2
                        )
                      }
                    >
                      定位干涉 · {fmt(s.checks.tools.volume)} mm³
                    </button>
                    <div className="ba-wrap">
                      <button
                        disabled={fixed || dirty}
                        className="primary"
                        onClick={() => rebuild({ ...q, mode: 'separate' })}
                      >
                        改为依次操作
                      </button>
                      <button
                        disabled={fixed || dirty}
                        className="ba-link"
                        onClick={() => rebuild({ ...q, tool: 11.5 })}
                      >
                        试用 Ø11.5
                      </button>
                    </div>
                  </div>
                ) : null}
                <p className="me-meter">
                  {report.head.outcome === 'range'
                    ? (report.head.range.status === 'declined' ? '已保留原量程。' : '量程仍需协调。') +
                      '最小余量 ' +
                      mm(report.head.range.currentMargin) +
                      ' mm。'
                    : '仅试扩远端 ' +
                      review.report.query.extension +
                      ' mm，余量 ' +
                      fmt(report.head.range.currentMargin * 1000) +
                      ' μm。'}
                  量测组待确认。
                </p>
                <div className="me-rows" aria-label="两批的联动结果">
                  <div>
                    <span>工况</span>
                    <span>外伸</span>
                    <span>中点 Y</span>
                    <span>定位余量 mm</span>
                  </div>
                  {states.map((row, k) => (
                    <button
                      key={row.diameter}
                      onClick={() => locate(k)}
                      aria-pressed={active === k}
                      aria-label={'核对 Ø' + row.diameter + ' 的定位'}
                    >
                      <b>Ø{row.diameter}</b>
                      <span>{row.joint.reach}</span>
                      <span>{row.axial.position}</span>
                      <span>
                        {row.startSlack !== row.axial.slack && <>{row.startSlack} → </>}
                        {row.axial.slack}
                      </span>
                    </button>
                  ))}
                </div>
                <section className="me-section">
                  <div className="me-proof">
                    <span>
                      {uncertain ? '仅供回看，请重新核对' : dirty || checking ? '图中为上次结果' : reuse}
                    </span>
                    {!prior && (
                      <button
                        className="ba-link"
                        disabled={fixed || !!bad}
                        onClick={() => rebuild(dirty ? { ...q, drives } : q, true)}
                        title="重算评审和两个工作位置"
                      >
                        <RefreshCw size={14} />
                        全部复算
                      </button>
                    )}
                  </div>
                  <h2>
                    {shared ? '共用止挡' : 'Ø' + s.diameter + ' 止挡'} · {j.datum}{' '}
                    {j.sign < 0 ? '左端' : '右端'}
                  </h2>
                  <div className="me-control">
                    <label>
                      外伸 mm
                      <input
                        value={input}
                        aria-label="止挡外伸"
                        inputMode="decimal"
                        disabled={(fixed && checking !== 'edit') || g.frozen}
                        onChange={(e) => replace(s.group, e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' && !e.nativeEvent.isComposing && dirty && !bad && !fixed)
                            rebuild({ ...q, drives })
                        }}
                      />
                    </label>
                    <button
                      className="primary"
                      disabled={fixed || !dirty || !!bad}
                      onClick={() => rebuild({ ...q, drives })}
                    >
                      重建装配
                    </button>
                  </div>
                  <p className="ba-muted">
                    {g.frozen ? '原委托已锁定。' : '可用 ' + span(g.limits) + ' mm。'}
                    {shared ? '改动同时影响两批。' : '另一套按自己的外伸定位。'}
                  </p>
                  {impact && (changed || dirty) && (
                    <div className="me-impact">
                      <p>
                        {dirty
                          ? '按轴向尺寸链预估'
                          : reuse.startsWith('两批沿用')
                            ? '沿用核对结果'
                            : '重建复核'}
                        ，{shared ? '两批中' : ''}Ø{impact.diameter} 受{cause}限制，定位余量{' '}
                        {impact.slack} mm。
                        {impact.slack < impact.before
                          ? (shared ? '比评审时两批的最小值少 ' : '比该批原余量少 ') +
                            mm(impact.before - impact.slack) +
                            ' mm。'
                          : ''}
                      </p>
                      {!dirty && (
                        <button className="ba-link" onClick={() => locate(impact.index)}>
                          查看 Ø{impact.diameter} 两条测线
                          <ArrowUpRight size={14} />
                        </button>
                      )}
                    </div>
                  )}
                  {dirty && (!checking || bad) && (
                    <p className="ba-warn">
                      {bad
                        ? (bad[0] === 'common' ? '共用挡' : 'Ø' + bad[0]) +
                          ' 外伸须在 ' +
                          span(report.groups[bad[0]].limits) +
                          ' mm 内，最多三位小数。'
                        : '有待重建的外伸，视图和读数仍为上次结果。'}
                    </p>
                  )}
                  <div className="ba-wrap">
                    {dirty && (
                      <button
                        className="ba-link"
                        disabled={fixed}
                        onClick={() => {
                          edit(
                            Object.fromEntries(
                              Object.entries(report.groups).map(([k, x]) => [k, String(x.value)])
                            )
                          )
                          warn('')
                        }}
                      >
                        取消输入
                      </button>
                    )}
                    {(changed || q.mode !== 'separate' || q.tool !== 13) && !prior && (
                      <button
                        className="ba-link"
                        disabled={fixed}
                        onClick={() => rebuild(start(source))}
                      >
                        <RotateCcw size={14} />
                        恢复评审尺寸与默认工具
                      </button>
                    )}
                  </div>
                </section>
                <section className="me-section">
                  <h2>压紧与工具</h2>
                  <div className="ba-wrap ba-face">
                    {(['separate', 'together'] as const).map((id) => (
                      <button
                        key={id}
                        aria-pressed={q.mode === id}
                        disabled={fixed || dirty}
                        onClick={() => rebuild({ ...q, mode: id })}
                      >
                        {id === 'separate' ? '依次操作' : '同时操作'}
                      </button>
                    ))}
                    <label className="wc-select">
                      套筒
                      <select
                        value={q.tool}
                        disabled={fixed || dirty}
                        onChange={(e) => rebuild({ ...q, tool: +e.target.value })}
                      >
                        <option value="13">Ø13</option>
                        <option value="11.5">Ø11.5</option>
                      </select>
                    </label>
                  </div>
                  <p>
                    邻位间距 {fmt(margin.actual)} mm，要求 ≥ 0.5 mm。
                    {margin.slack === 0
                      ? '恰在界限，未计工具外径偏差。'
                      : margin.slack > 0
                        ? '还余 ' + fmt(margin.slack) + ' mm。'
                        : '空间不足。'}
                  </p>
                  <div className="ba-wrap">
                    <button className="ba-link" onClick={() => turn(false)}>
                      装入
                      <ArrowRight size={14} />
                    </button>
                    <button className="ba-link" onClick={() => turn(true)}>
                      <ArrowLeft size={14} />
                      拆卸
                    </button>
                    <button
                      className="ba-link"
                      onClick={() => {
                        flip(false)
                        frame(
                          j.path.findIndex((p) => p.stage === 'turn'),
                          2
                        )
                      }}
                    >
                      看旋进位置
                    </button>
                    <button
                      className="ba-link"
                      onClick={() => {
                        flip(false)
                        frame(end, 1)
                      }}
                    >
                      回工作位
                    </button>
                  </div>
                  {picked && (
                    <p>
                      选中{objects[picked]}。
                      {picked === 'jaw'
                        ? '外伸驱动轮廓、成品与靠挡面。'
                        : picked === 'A' || picked === 'B'
                          ? '共用杆长 11 mm，螺钉轴距 12 mm。'
                          : picked === 'shaft'
                            ? '测 ' + j.land + '，靠 ' + j.datum + '，保留自转。'
                            : '按评审的安装边界检查。'}
                    </p>
                  )}
                  <details>
                    <summary>逐项核对安装余量</summary>
                    <div className="rt-checks">
                      <div>
                        <span>定位步骤</span>
                        <span>极限值</span>
                        <span>要求</span>
                        <span>余量</span>
                      </div>
                      {j.checks.map((row) => (
                        <button
                          key={row.id}
                          aria-pressed={row.stage === activeFrame.stage}
                          onClick={() =>
                            frame(
                              j.path.findIndex((p) => p.stage === row.stage),
                              0
                            )
                          }
                        >
                          <span>{titles[row.id]}</span>
                          <span>{fmt(row.actual)}</span>
                          <span>{fmt(row.required)}</span>
                          <span>{fmt(row.slack)}</span>
                        </button>
                      ))}
                    </div>
                    <p>按假设偏差求极限，三维显示名义步骤。倒放仅核对离散姿态，完整拆换路径仍待验证。</p>
                  </details>
                </section>
                <details className="me-section">
                  <summary>分件、定位与工艺依据</summary>
                  <p>
                    一套基座、安装架、检测头与邻件保持不动。支承交线高分别为 47.79、40.47 mm。备{' '}
                    {shared ? 1 : 2} 只止挡、共 {report.inventory.screwCount} 颗同定义螺钉，每次装 2 颗。
                  </p>
                  <p>
                    重力经两侧 V 面传至基座。端面靠挡限制单向轴移，绕轴可转。须另查防离挡及支承固定。
                  </p>
                  <p>
                    试按钢件铣出夹口，先做 Ø4.2 底孔，再核 Ø5
                    螺纹。两份工序模型共用外伸参数。图中仅用名义圆柱表示螺纹。
                  </p>
                  <p>
                    贴合面积 · 顶面 {s.checks.pilot.topArea}，侧面 {s.checks.pilot.edgeArea}，端面{' '}
                    {fmt(s.checks.pilot.endArea)} mm²。
                  </p>
                  <p>未验证钢种、刀具、热处理、压紧力、刚度、量具精度或生产节拍。仅供机械接续。</p>
                </details>
              </>
            )}
          </div>
          <footer>
            {flags}
            {confirm ? (
              <>
                <button
                  disabled={disabled}
                  onClick={() => {
                    ask(false)
                    warn('')
                  }}
                >
                  返回装配
                </button>
                <button className="primary" disabled={disabled || !note.trim()} onClick={save}>
                  确认保存
                </button>
              </>
            ) : (
              <>
                {record && (!saved || dirty) && (
                  <button disabled={disabled} onClick={() => load(record.ref.id, record.ref.seal)}>
                    撤销试改
                  </button>
                )}
                {record && saved && !dirty && (
                  <button
                    className="ba-link"
                    disabled={disabled || uncertain}
                    onClick={() => setMount('')}
                  >
                    支承安装
                    <ArrowUpRight size={15} />
                  </button>
                )}
                {record && saved && !dirty ? (
                  <button className="primary" disabled={disabled || uncertain} onClick={download}>
                    <ArrowDownToLine size={16} />
                    下载装配包
                  </button>
                ) : (
                  <button
                    className="primary"
                    disabled={fixed || dirty || blocked || uncertain}
                    onClick={() => {
                      ask(true)
                      goTop()
                      tell('')
                      warn('')
                    }}
                  >
                    保存机械版
                    <ArrowUpRight size={15} />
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
