import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowDownToLine, ArrowUpRight, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { mm } from './batchStudy'
import type { Edition as Mount, Result as BaseResult } from './mountingStudy'
import {
  focus,
  releaseKey,
  initial,
  match,
  numbers,
  proposed,
  same,
  verifyEdition,
  verifyRead,
  type Data,
  type Edition,
  type Input,
  type Mode,
  type Save,
} from './holdingStudy'
import Metrology from './Metrology'
import HoldingScene from './HoldingScene'
import './holding.css'

type Base = {
  source: Mount
  detail: BaseResult
  identity: string
  link: string
  brand: ReactNode
  back: () => void
}
const section = '/holds/'
const strategies = { end: '只推端面', top: '只压外圆', both: '端推＋上压' }
const messages = {
  axial: '缺少轴向保持',
  lift: '上方仍能抬起',
  land: '上压头没有贴住工件',
  fit: '保持件未能正确贴合',
  beam: '新增件进入测线',
  driver: '拆桥工具会碰测头',
  bridge: '只松上压杆，轴仍抬不出',
  end: '取件时工件会碰端杆',
  margin: '端杆退让余量不足',
  sweep: '取件通道余量不足',
}

export default function Holding({ source, detail, identity, link, brand, back }: Base) {
  const [meter, setMeter] = useState<string | null>(() =>
    identity ? new URLSearchParams(location.search).get('meter') : null
  )
  const [data, show] = useState<Data>(),
    [draft, update] = useState<Input>(initial(source.ref))
  const [small, setSmall] = useState('8'),
    [large, setLarge] = useState('8')
  const [busy, wait] = useState(''),
    [problem, warn] = useState(''),
    [info, tell] = useState('')
  const [active, select] = useState(0),
    [mode, camera] = useState<Mode>('work'),
    [travel, step] = useState(0),
    [picked, pick] = useState('')
  const [confirm, ask] = useState(false),
    [note, write] = useState('先退端杆，移走桥板再取件。复核压痕、保持力和原压架紧固。')
  const operation = useRef<Save | null>(null),
    request = useRef<AbortController | null>(null)
  const scroll = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null)
  function focusTop() {
    scroll.current?.scrollTo({ top: 0 })
  }
  function point(m: Mode, x = 0) {
    pick('')
    camera(m)
    step(x)
    if (window.innerWidth <= 820) stage.current?.scrollIntoView({ block: 'start' })
  }
  function change(q: Input) {
    update(q)
    setSmall(String(q.release20))
    setLarge(String(q.release32))
  }
  function address(id = '') {
    history.replaceState(
      null,
      '',
      link +
        '&hold=' +
        encodeURIComponent(id) +
        (id && meter !== null ? '&meter=' + encodeURIComponent(meter) : '')
    )
  }
  async function run(message: string, fn: (signal: AbortSignal) => Promise<void>) {
    request.current?.abort()
    const ctrl = new AbortController()
    request.current = ctrl
    wait(message)
    warn('')
    tell('')
    try {
      await fn(ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted)
        warn(
          e instanceof TypeError
            ? '连接中断或资料不全，请重开核对。'
            : e instanceof Error
              ? e.message
              : '工件保持核对未完成。'
        )
    } finally {
      if (!ctrl.signal.aborted) wait('')
    }
  }
  function read(id: string, spec?: Input, seal?: string) {
    const body = spec
      ? { spec, base: data?.record?.ref ?? null }
      : { mount: source.ref, identity: id || null }
    void run(
      spec ? '核对两批保持和取件空间…' : '读取安装实体，核对工件端面、测线和退出空间…',
      async (signal) => {
        const answer = await api<Data>(section + (spec ? 'preview' : 'open'), signal, body)
        signal.throwIfAborted()
        verifyRead(answer, source, detail, body)
        if (seal && answer.record?.ref.seal !== seal) throw Error('指定版本已变化，请重开。')
        show(answer)
        const r = answer.preview.report
        change(r.spec)
        ask(false)
        operation.current = null
        if (!spec && answer.record) write(answer.record.form.note)
        const problemAt = r.states.findIndex((v) => v.issues.length)
        const index = problemAt < 0 ? active : problemAt
        select(index)
        const target = focus(r.states[index])
        point(target.mode, target.travel)
        focusTop()
        address(answer.record?.ref.id)
        if (spec)
          tell(
            answer.preview.reused.length === 2
              ? '两批输入未变，已核对原件。'
              : answer.preview.reused.length
                ? 'Ø' + answer.preview.reused[0] + ' 沿用上次结果，已重算另一批。'
                : '已重新核对两批工件。'
          )
      }
    )
  }
  useEffect(() => {
    read(identity)
    return () => request.current?.abort()
  }, [])
  const r = data?.preview.report,
    item = data?.record
  const oldParent =
    source.ref.id !== source.latest.id ||
    (!!data &&
      (!match(data.parent.ref, data.parent.latest) ||
        !match(data.mechanical.ref, data.mechanical.latest)))
  const historical = oldParent || (!!item && !match(item.ref, item.latest))
  const input = numbers(draft, small, large)
  const dirty = !!r && (typeof input === 'string' || !same(input, r.spec))
  const fixed = historical || !!busy || !!problem
  const saved = !!item && item.form.expected === data?.preview.fingerprint
  function save() {
    if (!data || fixed || !confirm || dirty || data.preview.report.issues.length || !note.trim()) return
    const cmd = operation.current ?? {
      operation: crypto.randomUUID(),
      spec: data.preview.report.spec,
      expected: data.preview.fingerprint,
      base: item?.ref ?? null,
      note: note.trim(),
    }
    operation.current = cmd
    void run('复算安装与保持，生成四个位置的 STEP…', async (signal) => {
      const res = await api<{ record: Edition }>(section + 'save', signal, cmd)
      signal.throwIfAborted()
      verifyEdition(res.record, cmd)
      show({ ...data, record: res.record })
      address(res.record.ref.id)
      ask(false)
      operation.current = null
      tell('已保存保持第 ' + res.record.revision + ' 版。')
      focusTop()
    })
  }
  function download() {
    if (!item || !saved || dirty || busy) return
    void run('核对原件、装配及交接文件…', async (signal) => {
      const res = await fetch('/api/practice/holds/handover', {
        method: 'POST',
        signal,
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(item.ref),
      })
      if (!res.ok) throw Error((await res.json()).detail || '原包无法取回。')
      const blob = await res.blob()
      const hash = Array.from(
        new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())),
        (b) => b.toString(16).padStart(2, '0')
      ).join('')
      signal.throwIfAborted()
      if (hash !== item.sha256) throw Error('文件摘要与保存版本不一致。')
      const url = URL.createObjectURL(blob),
        a = document.createElement('a')
      a.href = url
      a.download = 'M12-mount-' + source.revision + '-hold-' + item.revision + '.zip'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 30000)
      tell('工作位和取件终位已核对并下载。')
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>工件保持</b>
      <span className="pr-sub">
        安装 {source.revision}
        {item ? ' · 保持 ' + item.revision : ''}
      </span>
      <div className="pr-actions">
        <button disabled={!!busy && confirm} onClick={back}>
          <ArrowLeft size={16} />
          返回安装版
        </button>
      </div>
    </header>
  )
  const shell =
    'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell mt-shell hd-shell'
  const status = (
    <>
      {problem && (
        <div role="alert" className="ba-warn">
          {problem}
          <button className="ba-link" onClick={() => read('')}>
            重开保持版
          </button>
        </div>
      )}
      <div role="status" className="ba-status">
        {busy || info}
      </div>
    </>
  )
  if (!data || !r)
    return (
      <div className={shell}>
        {header}
        <div className="mt-wait">{status}</div>
      </div>
    )
  if (meter !== null && saved && item && !dirty) {
    const url = link + '&hold=' + encodeURIComponent(item.ref.id)
    return (
      <Metrology
        brand={brand}
        parent={item}
        assembly={data.preview}
        link={url}
        identity={meter}
        back={() => {
          setMeter(null)
          history.replaceState(null, '', url)
        }}
      />
    )
  }
  const q = r.spec,
    s = r.states[active],
    spot = s.interface,
    t = s.path
  const blocker = r.states.find((v) => v.issues.length)
  const issue = blocker?.issues[0],
    target = issue && blocker ? proposed(q, issue, blocker) : q
  const accept = typeof input !== 'string' && !fixed && dirty
  function build() {
    if (accept && typeof input !== 'string') read('', input)
  }
  function action() {
    tell('')
    ask(true)
    focusTop()
  }
  function choose(i: number) {
    select(i)
    const phase = r!.states[i]
    point(mode, mode === 'path' ? (phase.path.at ?? 1) : 0)
  }
  const other = !!blocker && blocker !== s
  const fixLabel =
    issue === 'land'
      ? '试压 Ø30 台阶'
      : issue === 'driver'
        ? '改用 Ø10 工具'
        : issue === 'bridge'
          ? '移走桥板再试'
          : issue === 'end' || issue === 'margin'
            ? '只改 Ø' + blocker?.diameter + ' 退距至 ' + target[releaseKey(blocker!.diameter)] + ' mm'
            : '改为端推＋上压'
  const explain =
    issue === 'axial'
      ? '上压限制抬起。没有确定的摩擦力，工件仍可能沿轴离挡。'
      : issue === 'lift'
        ? '端推只能保持靠挡。需要另查抬离 V 面的风险。'
        : issue === 'fit'
          ? '检查端架、上压杆与两批的实际接触。'
          : issue === 'land'
            ? spot.step
              ? '压头下方是 Ø30 台阶，按 Ø32 定位会悬空 1 mm。可以试用细端长 2 mm 的压头，先确认台阶允许受压。'
              : '此处缺少完整外圆，上压位置需要重新设计。'
            : issue === 'beam'
              ? '保持件会妨碍原有测线。'
              : issue === 'sweep'
                ? '保守扫掠空间不足，需改取件路径。'
                : issue === 'driver'
                  ? '右侧拆桥工具与检测头重叠 ' + mm(s.work.tool?.volume ?? 0, 4) + ' mm³。'
                  : issue === 'bridge'
                    ? '上压杆仅退 1 mm。轴抬高 1 mm 就再次接触，抬到 2 mm 时重叠 ' +
                      mm(t.witness?.volume ?? 0, 4) +
                      ' mm³。'
                    : issue === 'end'
                      ? (t.freeEnds ? '起点和终点都有间隙。' : '') +
                        '离挡 ' +
                        t.first +
                        ' mm 首次接触。离挡 ' +
                        t.at +
                        ' mm 时重叠 ' +
                        mm(t.witness?.volume ?? 0, 4) +
                        ' mm³。'
                      : issue === 'margin'
                        ? (t.gap === 0 ? '转向前刚好接触。' : '相隔 ' + mm(t.gap ?? 0) + ' mm。') +
                          '取件预留需达到 0.5 mm。'
                        : ''
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          <div className="wc-switch" aria-label="保持工况">
            {r.states.map((v, i) => (
              <button key={v.diameter} aria-pressed={active === i} onClick={() => choose(i)}>
                Ø{v.diameter} · {v.interface.land}
                {v.issues.length ? ' · 待改' : ''}
              </button>
            ))}
          </div>
          <HoldingScene
            p={data.preview}
            state={s}
            mode={mode}
            change={(v) => point(v, v === 'path' ? (t.at ?? 1) : 0)}
            travel={travel}
            step={step}
            picked={picked}
            pick={pick}
          />
        </section>
        <aside className="wc-panel" aria-label="工件保持方案" aria-busy={!!busy}>
          <div className="wc-scroll" ref={scroll}>
            {confirm ? (
              <section className="ba-confirm">
                <h1>保存保持第 {(item?.revision ?? 0) + 1} 版</h1>
                <p>
                  保留安装第 {source.revision}{' '}
                  版。两套工作位各换下两枚原紧固件，用加长件装端架。先复核原压架的预紧。
                </p>
                <p>
                  端杆 Ø{q.size}，Ø20 退 {q.release20} mm，Ø32 退 {q.release32} mm。移走桥板后沿轴离挡至{' '}
                  {q.draw} mm 再上提。
                </p>
                {q.step32 && (
                  <p>Ø32 选用 Ø30 台阶，压头细端长 2 mm。待确认受压面、倒角、台肩公差和压痕。</p>
                )}
                <label>
                  保持交接说明
                  <input
                    maxLength={160}
                    value={note}
                    disabled={!!busy}
                    onChange={(e) => {
                      write(e.target.value)
                      operation.current = null
                    }}
                  />
                </label>
                <p>包含原安装、上游归档、工作和取件终位。保持力与量测条件未确认，限研究。</p>
              </section>
            ) : (
              <>
                <h1>{issue ? messages[issue] : '贴住止挡，再核对取件'}</h1>
                <div className="me-version">
                  <span>
                    {item ? '保持第 ' + item.revision + ' 版' : '保持提案'}
                    {historical ? ' · 只读' : dirty || !saved ? ' · 未保存' : ''}
                  </span>
                  {item?.form.base && saved && !dirty && (
                    <button
                      className="ba-link"
                      disabled={!!busy}
                      onClick={() => read(item.form.base!.id, undefined, item.form.base!.seal)}
                    >
                      上一保持版
                    </button>
                  )}
                  {item && !match(item.ref, item.latest) && (
                    <button
                      className="ba-link"
                      disabled={!!busy}
                      onClick={() => read(item.latest.id, undefined, item.latest.seal)}
                    >
                      最新保持版 {item.latest.revision}
                    </button>
                  )}
                </div>
                {oldParent && (
                  <p className="ba-warn">上游已有新版。这里保留原件和历史结果，请从最新安装继续。</p>
                )}
                {blocker && issue && (
                  <div className="me-conflict">
                    {other ? (
                      <button
                        className="ba-link"
                        onClick={() => {
                          const pos = focus(blocker)
                          select(r.states.indexOf(blocker))
                          point(pos.mode, pos.travel)
                        }}
                      >
                        去看 Ø{blocker.diameter} 的问题
                      </button>
                    ) : (
                      <>
                        <p>{explain}</p>
                        {['end', 'margin', 'bridge'].includes(issue) && (
                          <div className="ba-wrap">
                            {t.first !== null && (
                              <button className="ba-link" onClick={() => point('path', t.first!)}>
                                看首次接触
                              </button>
                            )}
                            <button className="ba-link" onClick={() => point('path', t.at ?? 1)}>
                              看检查位置
                            </button>
                          </div>
                        )}
                        {!same(target, q) && (
                          <button
                            className="ba-link"
                            disabled={fixed || dirty}
                            onClick={() => read('', target)}
                          >
                            {fixLabel}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                )}
                {spot.step && q.step32 && (
                  <section className="mt-entry">
                    <h2>Ø32 改压 Ø30 台阶</h2>
                    <p>
                      压头下移 1 mm，细端长 2 mm。距大径段 {mm(s.work.shoulderGap!, 3)}{' '}
                      mm。台阶受压和压痕待确认。
                    </p>
                    {!fixed && (
                      <button
                        className="ba-link"
                        disabled={dirty}
                        onClick={() => {
                          const base = { ...q }
                          delete base.step32
                          read('', base)
                        }}
                      >
                        恢复按 Ø32 定位
                      </button>
                    )}
                  </section>
                )}
                <section className="mt-entry">
                  <div className="mt-inline">
                    <h2>两批退让余量</h2>
                    <button className="ba-link" onClick={() => point('path', t.at ?? 1)}>
                      查看装卸
                    </button>
                  </div>
                  <div className="mt-track">
                    {r.states.map((v, i) => (
                      <button
                        key={v.diameter}
                        onClick={() => choose(i)}
                        aria-pressed={active === i}
                        className={v.path.gap !== null && v.path.gap < 0.5 ? 'mt-danger' : ''}
                      >
                        Ø{v.diameter} · 退 {v.path.release} mm
                        <b>
                          {v.path.gap === null ? '待核对' : mm(v.path.gap)}
                          {v.path.gap !== null && <small> mm</small>}
                        </b>
                      </button>
                    ))}
                  </div>
                  <p>
                    端杆退距减去沿轴离挡量。先抬高 2 mm，离挡至 {q.draw} mm 再上提。演练预留 0.5 mm。
                  </p>
                  <form
                    className="mt-input"
                    onSubmit={(e) => {
                      e.preventDefault()
                      build()
                    }}
                  >
                    <fieldset disabled={fixed}>
                      <div className="hd-row">
                        <label>
                          Ø20 退距
                          <input
                            aria-label="小轴退距"
                            inputMode="decimal"
                            value={small}
                            onChange={(e) => {
                              setSmall(e.target.value)
                              tell('')
                            }}
                          />
                        </label>
                        <label>
                          Ø32 退距
                          <input
                            aria-label="大轴退距"
                            inputMode="decimal"
                            value={large}
                            onChange={(e) => {
                              setLarge(e.target.value)
                              tell('')
                            }}
                          />
                        </label>
                      </div>
                      <div className="mt-line">
                        <label>
                          沿轴离挡 mm
                          <select
                            aria-label="沿轴离挡"
                            value={draft.draw}
                            onChange={(e) => {
                              update({ ...draft, draw: +e.target.value })
                              tell('')
                            }}
                          >
                            {[3, 4, 5, 6, 7, 8].map((n) => (
                              <option key={n}>{n}</option>
                            ))}
                          </select>
                        </label>
                        <button className="primary" disabled={!accept}>
                          重建保持
                        </button>
                      </div>
                      <div className="mt-help">
                        <span>退距 2 至 10 mm，按批调整</span>
                        {dirty ? (
                          <button type="button" className="ba-link" onClick={() => change(q)}>
                            取消输入
                          </button>
                        ) : (
                          !issue &&
                          !fixed && (
                            <button
                              type="button"
                              className="ba-link"
                              onClick={() => read('', { ...q, [releaseKey(s.diameter)]: 3 })}
                            >
                              试退 3 mm
                            </button>
                          )
                        )}
                      </div>
                      {dirty && (
                        <p className="ba-warn">
                          {typeof input === 'string' ? input : '读数和图形仍为上次核对结果。'}
                        </p>
                      )}
                      <div className="mt-divider" />
                      <h2>保持方式</h2>
                      <div className="mt-group">
                        {(Object.keys(strategies) as Input['style'][]).map((k) => (
                          <button
                            type="button"
                            key={k}
                            aria-pressed={draft.style === k}
                            onClick={() => {
                              const next = { ...draft, style: k }
                              if (k === 'end') delete next.step32
                              update(next)
                              tell('')
                            }}
                          >
                            {strategies[k]}
                          </button>
                        ))}
                      </div>
                      <div className="hd-row">
                        <label>
                          端杆直径
                          <select
                            aria-label="端杆直径"
                            value={draft.size}
                            onChange={(e) => {
                              update({ ...draft, size: +e.target.value })
                              tell('')
                            }}
                          >
                            {[6, 8].map((n) => (
                              <option key={n} value={n}>
                                Ø{n}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label>
                          拆桥工具
                          <select
                            aria-label="拆桥工具"
                            value={draft.driver}
                            onChange={(e) => {
                              update({ ...draft, driver: +e.target.value })
                              tell('')
                            }}
                          >
                            {[10, 14].map((n) => (
                              <option key={n} value={n}>
                                Ø{n}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                      <div className="mt-inline">
                        <h2>取件前</h2>
                        <div className="mt-group">
                          {(['loosen', 'off'] as const).map((k) => (
                            <button
                              type="button"
                              key={k}
                              aria-pressed={draft.bar === k}
                              onClick={() => {
                                update({ ...draft, bar: k })
                                tell('')
                              }}
                            >
                              {k === 'off' ? '移走桥板' : '只松上压杆'}
                            </button>
                          ))}
                        </div>
                      </div>
                      {dirty && (
                        <button className="primary hd-submit" disabled={!accept}>
                          应用输入并重建
                        </button>
                      )}
                    </fieldset>
                  </form>
                </section>
                <section className="mt-more">
                  <div className="mt-inline">
                    <h2>
                      Ø{s.diameter} · {spot.datum} 靠挡
                    </h2>
                    <button className="ba-link" onClick={() => point('beam')}>
                      看两条测线
                    </button>
                  </div>
                  <p>
                    止挡 Y {mm(spot.stop, 3)}，自由端 Y {mm(spot.free, 3)}。
                    {q.style !== 'top' && '沿 Y' + (spot.side > 0 ? '−' : '+') + ' 向止挡推。'}
                    {q.style !== 'end' &&
                      '上压位置 Y ' +
                        spot.side * 12 +
                        (spot.pad
                          ? '，接触高度 Z ' +
                            mm(q.step32 && spot.step ? spot.step.height : spot.top, 4) +
                            '。'
                          : '，未形成预期接触。')}
                  </p>
                  <p>
                    {s.work.beams.map((b) => b.code + ' 净距 ' + mm(b.gap) + ' mm').join('，')}
                    。只核对新增件到原测线的空间。
                  </p>
                  <details>
                    <summary>哪些运动还没有限制</summary>
                    <p>
                      原 V
                      面承托，止挡只挡一侧。端杆推向止挡，桥板上的压杆向下保持贴合。只靠端推无法限制抬起，只靠上压不能保证轴向位置。绕轴自转没有机械限位，检测是否要求定相待确认。
                    </p>
                    <p>
                      端架借用自由侧两处安装孔，换长两枚紧固件，反力回到压架和下爪。端面接触和上压接触均为名义几何。缺载荷、材料与公差，需复核螺纹、压痕、预紧和变形。
                    </p>
                  </details>
                  <details>
                    <summary>取件范围与未验证动作</summary>
                    <p>
                      端杆后退，上压杆松开 1 mm。拆下桥板后，从已抬高 2、离挡 1 起算。沿轴离挡至 {t.draw}
                      ，再竖直提到相对高度 {t.out}。两段对固定件的保守间隙分别为 {mm(t.sweep[0].gap, 4)}{' '}
                      和 {mm(t.sweep[1].gap, 4)} mm，端杆另算。
                    </p>
                    <p>
                      桥板不拆时只观察最初上抬。工具按逐枚操作的固定姿态核对。未证明起吊、拆桥、端杆旋转、手部空间或整机换型过程。
                    </p>
                  </details>
                  <p className="me-meter">
                    原量程余量 {mm(r.meter.currentMargin, 6)} mm，量测组待确认。限研究。
                  </p>
                </section>
              </>
            )}
          </div>
          <footer>
            {status}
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
                <button className="primary" disabled={fixed || !note.trim()} onClick={save}>
                  确认保存
                </button>
              </>
            ) : (
              <>
                {!saved || dirty ? (
                  <button
                    disabled={!!busy}
                    onClick={() => (item ? read(item.ref.id, undefined, item.ref.seal) : read(''))}
                  >
                    <RefreshCw size={14} />
                    撤销试改
                  </button>
                ) : null}
                {saved && !dirty ? (
                  <>
                    <button disabled={!!busy || !!problem} onClick={download}>
                      <ArrowDownToLine size={16} />
                      下载保持包
                    </button>
                    <button
                      className="primary"
                      disabled={!!busy || !!problem}
                      onClick={() => setMeter('')}
                    >
                      量程评审 <ArrowUpRight size={15} />
                    </button>
                  </>
                ) : (
                  <button className="primary" disabled={fixed || dirty || !!issue} onClick={action}>
                    保存保持版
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
