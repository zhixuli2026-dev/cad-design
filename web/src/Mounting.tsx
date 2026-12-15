import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowDownToLine, ArrowUpRight, RefreshCw } from 'lucide-react'
import { api } from './practiceData'
import { type DetailRecord, type Detail, mm } from './batchStudy'
import {
  aim,
  initial,
  match,
  numbers,
  proposed,
  same,
  stationNames,
  verifyEdition,
  verifyRead,
  type Data,
  type Edition,
  type Input,
  type Mode,
  type Save,
} from './mountingStudy'
import Holding from './Holding'
import { holdParam, withHold } from './holdingStudy'
import MountingScene from './MountingScene'
import './mounting.css'

type Base = {
  source: DetailRecord
  detail: Detail
  identity: string
  link: string
  brand: ReactNode
  back: () => void
}
const section = '/mounts/'
const locators = { single: '单圆销', rounds: '双圆销', relieved: '圆销＋削边销' }
const modes = { sequential: '逐枚操作', paired: '同侧同时' }
const title = {
  yaw: '还缺一个定向点',
  redundant: '两圆销重复约束孔距',
  pitch: '当前孔距偏差装不下',
  seat: '送入时压架会碰支承',
  head: '抬高过多，会碰检测头',
  drivers: '两把工具无法同时操作',
  work: '工作位缺少间隙',
}

export default function Mounting({ source, detail, identity, link, brand, back }: Base) {
  const [hold, openHold] = useState<string | null>(() => (identity ? holdParam() : null))
  const [data, show] = useState<Data>(),
    [draft, update] = useState<Input>(initial(source.ref))
  const [lift, setLift] = useState('16'),
    [error, setError] = useState('0.06')
  const [busy, wait] = useState(''),
    [problem, warn] = useState(''),
    [info, tell] = useState('')
  const [active, select] = useState(0),
    [mode, camera] = useState<Mode>('work'),
    [travel, step] = useState(0),
    [picked, pick] = useState('')
  const [confirm, ask] = useState(false),
    [note, write] = useState('确认基座边缘精度、定位销配合和压紧力，换型重复性待实测。')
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
    setLift(String(q.lift))
    setError(String(q.error))
  }
  function address(id = '') {
    history.replaceState(null, '', withHold(link + '&mount=' + encodeURIComponent(id), id ? hold : null))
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
              : '支承安装核对未完成。'
        )
    } finally {
      if (!ctrl.signal.aborted) wait('')
    }
  }
  function read(id: string, spec?: Input, seal?: string) {
    const body = spec
      ? { spec, base: data?.record?.ref ?? null }
      : { mechanism: source.ref, identity: id || null }
    void run(
      spec ? '重建压架，检查两批送入与工具…' : '读取原装配，核对底面、孔和夹紧空间…',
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
        const target = aim(r)
        if (r.issues.includes('work'))
          select(
            Math.max(
              0,
              r.states.findIndex((s) => s.work.issues.length)
            )
          )
        if (!spec || r.issues.length || data?.preview.report.issues.length)
          point(target.mode, target.travel)
        focusTop()
        address(answer.record?.ref.id)
        if (spec && !r.issues.length) tell('已按两批工作位重建。')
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
    source.ref.id !== source.latest.id || (!!data && !match(data.parent.ref, data.parent.latest))
  const historical = oldParent || (!!item && !match(item.ref, item.latest))
  const input = numbers(draft, lift, error)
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
    void run('复算原机械版，生成两份总装 STEP…', async (signal) => {
      const res = await api<{ record: Edition }>(section + 'save', signal, cmd)
      signal.throwIfAborted()
      verifyEdition(res.record, cmd)
      show({ ...data, record: res.record })
      address(res.record.ref.id)
      ask(false)
      operation.current = null
      tell('已保存安装第 ' + res.record.revision + ' 版。')
      focusTop()
    })
  }
  function download() {
    if (!item || !saved || dirty || busy) return
    void run('核对原件、装配及交接文件…', async (signal) => {
      const res = await fetch('/api/practice/mounts/handover', {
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
      a.download = 'M12-mechanism-' + source.revision + '-mount-' + item.revision + '.zip'
      a.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 30000)
      tell('两套安装总装已核对并下载。')
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>支承安装</b>
      <span className="pr-sub">
        机械 {source.revision}
        {item ? ' · 安装 ' + item.revision : ''}
      </span>
      <div className="pr-actions">
        <button disabled={!!busy && confirm} onClick={back}>
          <ArrowLeft size={16} />
          返回机械版
        </button>
      </div>
    </header>
  )
  const shell = 'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell mt-shell'
  const status = (
    <>
      {problem && (
        <div role="alert" className="ba-warn">
          {problem}
          <button className="ba-link" onClick={() => read('')}>
            重开安装版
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
  if (hold !== null && item && saved && !dirty) {
    const own = link + '&mount=' + encodeURIComponent(item.ref.id)
    return (
      <Holding
        source={item}
        detail={data.preview}
        identity={hold}
        brand={brand}
        link={own}
        back={() => {
          openHold(null)
          history.replaceState(null, '', own)
        }}
      />
    )
  }
  const s = r.states[active],
    path = s.path,
    checks = path.checks
  const alert = path.first ? checks.find((v) => v.part === path.first) : null
  const issue = r.issues[0],
    q = r.spec,
    pins = r.location,
    target = proposed(q, r.issues)
  const accept = typeof input !== 'string' && !fixed && dirty
  function build() {
    if (accept && typeof input !== 'string') read('', input)
  }
  const action = () => {
    tell('')
    ask(true)
    focusTop()
  }
  const inputForm = (
    <form
      className="mt-input"
      onSubmit={(e) => {
        e.preventDefault()
        build()
      }}
    >
      <fieldset disabled={fixed}>
        <div className="mt-line">
          <label>
            抬高 mm
            <input
              aria-label="压架抬高"
              inputMode="decimal"
              value={lift}
              onChange={(e) => {
                setLift(e.target.value)
                tell('')
              }}
            />
          </label>
          <label>
            板厚 mm
            <select
              aria-label="压架板厚"
              value={draft.thickness}
              onChange={(e) => {
                update({ ...draft, thickness: +e.target.value })
                tell('')
              }}
            >
              {[4, 5, 6, 7, 8, 9, 10].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <button className="primary" disabled={!accept}>
            重建安装
          </button>
        </div>
        <div className="mt-help">
          {path.limits
            ? '当前板厚可抬高 ' + path.limits.join(' 至 ') + ' mm。'
            : '当前板厚没有可用的送入高度。'}
          {!dirty && !fixed && !r.issues.length && (
            <button type="button" className="ba-link" onClick={() => read('', { ...q, lift: 12 })}>
              试低位 12 mm
            </button>
          )}
          {dirty && (
            <button type="button" onClick={() => change(q)} className="ba-link">
              取消输入
            </button>
          )}
        </div>
        {dirty && (
          <p className="ba-warn">{typeof input === 'string' ? input : '图形和读数仍是上次核对结果。'}</p>
        )}
        <div className="mt-divider" />
        <h2>两翼定位</h2>
        <div className="mt-group">
          {(Object.keys(locators) as Input['locators'][]).map((k) => (
            <button
              type="button"
              key={k}
              onClick={() => {
                update({ ...draft, locators: k })
                tell('')
              }}
              aria-pressed={k === draft.locators}
            >
              {locators[k]}
            </button>
          ))}
        </div>
        <div className="mt-inline">
          <label>
            孔距偏差 mm
            <input
              aria-label="孔距偏差"
              value={error}
              inputMode="decimal"
              onChange={(e) => {
                setError(e.target.value)
                tell('')
              }}
            />
          </label>
          <button type="button" className="ba-link" onClick={() => point('datum')}>
            看定位点
          </button>
        </div>
        <p>
          左销居中，孔距偏差 {q.error} mm。
          {q.locators === 'single'
            ? '只用一销，支承还能转动。'
            : q.locators === 'rounds'
              ? '两圆销重复限制 X 向孔距。'
              : '右销沿 X 削边，保留 Y 向定向。'}
        </p>
        <div className="mt-results">
          <div>
            <span>右销形式</span>
            <span>偏差上限 mm</span>
            <span>径向余隙 mm</span>
          </div>
          {(['rounds', 'relieved'] as const).map((k) => (
            <div key={k}>
              <b>{k === 'rounds' ? '圆销' : '削边销'}</b>
              <span>{mm(pins.alternatives[k].limit)}</span>
              <span className={pins.alternatives[k].reserve < 0 ? 'ba-warn' : ''}>
                {mm(pins.alternatives[k].reserve)}
              </span>
            </div>
          ))}
        </div>
        <div className="mt-divider" />
        <h2>上方紧固</h2>
        <div className="mt-inline">
          <div className="mt-group">
            {(['sequential', 'paired'] as const).map((k) => (
              <button
                type="button"
                key={k}
                aria-pressed={draft.drive === k}
                onClick={() => {
                  update({ ...draft, drive: k })
                  tell('')
                }}
              >
                {modes[k]}
              </button>
            ))}
          </div>
          <label>
            手柄
            <select
              aria-label="手柄外径"
              value={draft.handle}
              onChange={(e) => {
                update({ ...draft, handle: +e.target.value as 44 | 48 })
                tell('')
              }}
            >
              <option value="48">Ø48</option>
              <option value="44">Ø44</option>
            </select>
          </label>
        </div>
        <p>
          轴距 46 mm，
          {q.handle === 48 ? '两把 Ø48 手柄同时操作会重叠 2 mm。' : '两把 Ø44 手柄相隔 2 mm。'}
          <button type="button" className="ba-link" onClick={() => point('tools')}>
            看工具
          </button>
        </p>
      </fieldset>
      {dirty && (
        <button type="submit" disabled={!accept} className="primary">
          应用输入并重建
        </button>
      )}
    </form>
  )
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          <div className="wc-switch" aria-label="安装工况">
            {r.states.map((v, i) => (
              <button
                key={v.diameter}
                onClick={() => {
                  select(i)
                  pick('')
                }}
                aria-pressed={i === active}
              >
                Ø{v.diameter} · {v.land}
              </button>
            ))}
          </div>
          <MountingScene
            p={data.preview}
            state={s}
            mode={mode}
            change={(v) => point(v, v === 'path' ? (alert?.witness.travel ?? 0) : 0)}
            travel={travel}
            step={step}
            picked={picked}
            pick={pick}
          />
        </section>
        <aside className="wc-panel" aria-busy={!!busy} aria-label="支承安装方案">
          <div className="wc-scroll" ref={scroll}>
            {confirm ? (
              <section className="ba-confirm">
                <h1>保存安装第 {(item?.revision ?? 0) + 1} 版</h1>
                <p>
                  保留机械第 {source.revision}{' '}
                  版及其原件，交接两套工作位置和可重建的压架参数。未取得量测与生产批准。
                </p>
                <p>
                  {locators[q.locators]}，板厚 {q.thickness} mm，抬高 {q.lift} mm。Ø{q.handle} 手柄，
                  {modes[q.drive]}。
                </p>
                <label>
                  安装交接说明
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
                <p>包内含上游完整装配与原始 STEP。请核对资料使用范围。</p>
              </section>
            ) : (
              <>
                <h1>
                  {issue
                    ? alert && issue === path.first && alert.clearance >= 0
                      ? '送入余隙不足'
                      : title[issue]
                    : r.definitions.reverse
                      ? '按靠挡方向换压架'
                      : '一副压架，两批换座'}
                </h1>
                <div className="me-version">
                  <span>
                    {item ? '安装第 ' + item.revision + ' 版' : '安装提案'}
                    {historical ? ' · 只读' : dirty || !saved ? ' · 未保存' : ''}
                  </span>
                  {item?.form.base && saved && !dirty && (
                    <button
                      className="ba-link"
                      disabled={!!busy}
                      onClick={() => read(item.form.base!.id, undefined, item.form.base!.seal)}
                    >
                      上一安装版
                    </button>
                  )}
                  {item && !match(item.latest, item.ref) && (
                    <button
                      className="ba-link"
                      disabled={!!busy}
                      onClick={() => read(item.latest.id, undefined, item.latest.seal)}
                    >
                      最新安装版 {item.latest.revision}
                    </button>
                  )}
                </div>
                {item && saved && <p className="me-note">{item.form.note}</p>}
                {oldParent && <p className="ba-warn">上游已有新版，请返回机械版查看最新设计。</p>}
                {issue && (
                  <div role="alert" className="me-conflict">
                    {alert && (
                      <>
                        <p>
                          {path.freeEnds ? '两端都有间隙。' : ''}
                          {path.contact !== null
                            ? '送入 ' + path.contact + ' mm 首次接触' + stationNames[alert.part] + '。'
                            : '与' + stationNames[alert.part] + '仅隔 ' + mm(alert.clearance) + ' mm。'}
                          {alert.witness.volume > 0 &&
                            '再送 1 mm，重叠 ' + mm(alert.witness.volume, 4) + ' mm³。'}
                        </p>
                        <div className="ba-wrap">
                          {path.contact !== null && (
                            <button className="ba-link" onClick={() => point('path', path.contact!)}>
                              看首次接触
                            </button>
                          )}
                          <button
                            className="ba-link"
                            onClick={() => point('path', alert.witness.travel)}
                          >
                            看途中位置
                          </button>
                        </div>
                      </>
                    )}
                    {r.issues.includes('work') && <p>工作位的压架与邻件间隙不足。请先减薄再复查。</p>}
                    {issue === 'drivers' && (
                      <p>两把手柄重叠 {mm(r.drivers.volume, 3)} mm³。可改为逐枚操作，或试 Ø44。</p>
                    )}
                    {issue === 'yaw' && <p>支承仍可绕左销转动，建议在右孔增加削边销。</p>}
                    {issue === 'redundant' && <p>两销同时限制 X，建议右销削边释放孔距方向。</p>}
                    {r.issues.includes('pitch') && (
                      <p>当前孔距偏差超过所选方案的容许值。请核实孔距和配合，不能擅自放宽要求。</p>
                    )}
                    {!same(target, q) && (
                      <button
                        className="ba-link"
                        disabled={fixed || dirty}
                        onClick={() => read('', target)}
                      >
                        {target.lift !== q.lift
                          ? '试用' +
                            (target.thickness !== q.thickness ? '板厚 ' + target.thickness + '、' : '') +
                            '抬高 ' +
                            target.lift +
                            ' mm'
                          : target.locators !== q.locators
                            ? '改用削边销'
                            : '改为逐枚操作'}
                      </button>
                    )}
                  </div>
                )}
                <section className="me-section mt-entry">
                  <div className="mt-inline">
                    <h2>压架送入</h2>
                    <button
                      className="ba-link"
                      onClick={() => point('path', alert?.witness.travel ?? 0)}
                    >
                      从 Y{path.sign > 0 ? '+' : '−'} 侧检查
                    </button>
                  </div>
                  <div className="mt-track">
                    {checks.map((c) => (
                      <button
                        key={c.part}
                        className={c.clearance < 0.5 ? 'mt-danger' : ''}
                        onClick={() => point('path', c.witness.travel)}
                      >
                        <span>{c.part === 'seat' ? '跨过支承翼' : '通过测头下方'}</span>
                        <b>
                          {mm(c.clearance)} <small>mm</small>
                        </b>
                      </button>
                    ))}
                  </div>
                  <p>上面是水平送入时的竖向余隙，演练下限 0.5 mm。先卸工件，后装下爪。</p>
                </section>
                {inputForm}
                <section className="me-section mt-more">
                  <details>
                    <summary>为什么不用原孔直接紧固</summary>
                    <p>
                      支承两翼均有 Ø6.6 通孔，轴线 X 为 ±23，孔距 46 mm。基座的孔在 X 为 34，孔距{' '}
                      {mm(s.interface.baseHoles[1][1] - s.interface.baseHoles[0][1])}{' '}
                      mm，已给安装架使用。
                    </p>
                    <p>
                      沿支承孔试穿 Ø6 圆柱，每处与基座相交 {mm(s.interface.direct[0], 3)}{' '}
                      mm³。直接紧固需协调改孔。此方案利用原孔定位，从基座边缘夹紧。
                    </p>
                  </details>
                  <details>
                    <summary>定位、受力和制造待办</summary>
                    <p>
                      支承底面贴基座顶面 Z 30。压架一处贴 X −36，两处贴 Y {s.interface.axis[1]}
                      。保持靠紧，再从上方拧紧四爪，工件自重通过 V 面传给基座。
                    </p>
                    <p>
                      孔与销单边名义间隙 {pins.radial} mm。仅考虑孔销间隙时的转角估计为{' '}
                      {mm(pins.nominalYawDegrees, 4)}°，实际复装精度待测。
                    </p>
                    <p>
                      暂按钢件铣削，复核销根退刀、爪跟贴合和工具可达性。尚缺边缘公差、材料、摩擦系数及载荷，未定扭矩与预紧力。压架只固定支承，工件仍可能离挡。
                    </p>
                  </details>
                  <details>
                    <summary>工作位与路径范围</summary>
                    <p>
                      {s.datum} 靠挡，外伸 {s.reach} mm，定位余量 {s.slack} mm。压架距安装架{' '}
                      {mm(s.work.gaps.carrier, 4)} mm。
                    </p>
                    <p>
                      只分析压架直线送入 74 mm
                      的连续区间。竖直落座、上件、下爪就位与工具装入全过程仍需验证。工具显示为假设包络。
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
                {saved && !dirty && (
                  <button disabled={!!busy || !!problem} onClick={() => openHold('')}>
                    工件保持 <ArrowUpRight size={15} />
                  </button>
                )}
                {saved && !dirty ? (
                  <button className="primary" disabled={!!busy || !!problem} onClick={download}>
                    <ArrowDownToLine size={16} />
                    下载安装包
                  </button>
                ) : (
                  <button className="primary" disabled={fixed || dirty || !!issue} onClick={action}>
                    保存安装版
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
