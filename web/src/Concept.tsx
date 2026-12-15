import { useState, useEffect, useRef, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, ArrowUpRight, Download, FolderOpen, RotateCcw } from 'lucide-react'
import { api } from './practiceData'
import { recordURL } from './recordStudy'
import { FileControl, samples } from './Batch'
import { readLocalPart, type LocalPart } from './localStep'
import {
  check,
  send,
  delivery,
  standard,
  example,
  empty,
  type Facts,
  type Page,
  type Request,
  type Result,
  type Save,
} from './conceptStudy'
import { mm, span, checkRecord, checkView, uid, type RecordItem } from './batchStudy'
import ShaftScene from './ShaftScene'
import './concept.css'

const link = (id = '') => recordURL() + '&concept=' + encodeURIComponent(id)
const batch = (id: string) => recordURL() + '&batches=' + encodeURIComponent(id)
const change = <T,>(values: T[], index: number, next: T) =>
  values.map((v, j) => (j === index ? next : v))
const object = { axis: '轴心', top: '上母线', read: '从委托识别', missing: '待确认' }
const cycle = { batch: '停机换型', continuous: '不停机', read: '从委托识别', missing: '待确认' }
const heading = {
  exchange: '按批更换定位座',
  investigate: '先评估闭环调高',
  clarify: '先核对影响选型的条件',
}
const partLabels = ['测 Ø20 的 L1，左端定位', '测 Ø32 的 L2，左端定位']
const initialId = new URLSearchParams(location.search).get('concept') || ''
const fieldNames = { height: '目标高度 Z', tolerance: '高度偏差 ±', diameterTolerance: '直径偏差 ±' }

function Conditions({ facts: f, update }: { facts: Facts; update: (f: Facts) => void }) {
  const set = (v: Partial<Facts>) => update({ ...f, ...v })
  return (
    <>
      <div className="cn-fields">
        <label>
          高度对象
          <select value={f.target} onChange={(e) => set({ target: e.target.value as Facts['target'] })}>
            {Object.entries(object).map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          来料与换型
          <select value={f.cycle} onChange={(e) => set({ cycle: e.target.value as Facts['cycle'] })}>
            {Object.entries(cycle).map(([k, v]) => (
              <option value={k} key={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="cn-fields cn-nums">
        {(Object.keys(fieldNames) as (keyof typeof fieldNames)[]).map((k) => (
          <label key={k}>
            {fieldNames[k]}
            <input
              type="number"
              min={k === 'diameterTolerance' ? 0 : 0.000001}
              max={k === 'height' ? 500 : k === 'tolerance' ? 5 : 1}
              step="any"
              placeholder="未知"
              value={f[k] ?? ''}
              onChange={(e) => set({ [k]: e.target.value === '' ? null : e.target.valueAsNumber })}
            />
          </label>
        ))}
      </div>
      <div className="cn-fields">
        <label>
          装入交线总偏差
          <select
            value={f.microns ?? ''}
            onChange={(e) => set({ microns: Number(e.target.value) || null })}
          >
            <option value="">待工艺确认</option>
            <option value={30}>±30 μm</option>
            <option value={32}>±32 μm</option>
          </select>
        </label>
        <label>
          基座安装孔距
          <select value={f.pitch ?? ''} onChange={(e) => set({ pitch: Number(e.target.value) || null })}>
            <option value="">待确认</option>
            <option value={22}>22 mm</option>
            <option value={21}>21 mm</option>
          </select>
        </label>
      </div>
      <label className="cn-check">
        <input
          type="checkbox"
          checked={f.protected}
          onChange={(e) => set({ protected: e.target.checked })}
        />
        保留工件、测头、基座及他组接口，顶部留空
      </label>
      <label className="cn-check">
        <input
          type="checkbox"
          checked={f.oneStop}
          onChange={(e) => set({ oneStop: e.target.checked })}
        />
        两批必须共用同一止挡
      </label>
    </>
  )
}

function Evidence({ result }: { result: Result }) {
  const r = result.record,
    f = r.request.facts,
    t = r.intent
  return (
    <>
      <p className="cn-tag">设计依据</p>
      <h2>
        {object[t.target]} · {cycle[t.cycle]}
      </h2>
      {t.corrected && (
        <p className="cn-note">
          已按人工选择改用{object[t.target]}。原委托识别出
          {t.words.map((k) => object[k as Facts['target']]).join('、')}，原文保留在下方。
        </p>
      )}
      <p>
        总装 +Y 沿轴，+Z 向上，Y = 0 控制截面。{object[t.target]} Z {f.height ?? '待定'} ±{' '}
        {f.tolerance ?? '待定'} mm。直径 ±{f.diameterTolerance ?? '待定'} mm。
      </p>
      <p>
        图纸与工艺栏给定安装孔距 {f.pitch ?? '待定'} mm、交线装入总偏差 ±{f.microns ?? '待定'} μm。
        {f.oneStop ? '只准共用止挡。' : '允许按批更换止挡。'}
      </p>
      <p>机械组保留原件、测头、基座和其他组接口，顶部供装卸与检测。上方完整运动仍待验。</p>
      <div className="cn-sources">
        {r.inputs.map((a, i) => (
          <div key={a.sha256}>
            <b>
              Ø{a.diameter} · {a.length} mm
            </b>
            　+{a.axis} → +Y<p>{r.request.parts[i].brief || '测段和定位端待指明'}</p>
            <small>
              STEP　{a.sha256.slice(0, 12)} · 可选 {a.lands.join(' / ')}
            </small>
          </div>
        ))}
      </div>
      <details>
        <summary>原委托与解释来源</summary>
        <p>{r.request.brief}</p>
        <p>
          本机规则读取高度对象和换型方式。
          {f.target === 'read' ? '高度对象来自原话。' : '高度对象以人工栏位为准。'}
          {f.cycle === 'read' ? '节拍来自原话。' : '节拍由人指定。'} STEP
          提供外形，图纸数值由人给定。未调用大模型。
        </p>
      </details>
      <details>
        <summary>从来料到退出 · 六项分工</summary>
        {r.functions.map(([name, v]) => (
          <p key={name}>
            <b>{name}　</b>
            {v}
          </p>
        ))}
      </details>
      <details>
        <summary>高度误差与接触带 · {r.study.options.length} 组截面</summary>
        <p>
          刚性正圆自重落座，暂不计挠曲和磨损。半角 β 偏差 ±0.020°，接触 |X| = r cos β 限 5.50 至 12.00
          mm。交线 H 按 0.01 mm 取整，装入误差已含重复性。
        </p>
        <p>轴心 Z = H + r / sin β。上母线再加同一极限半径 r。空区间、没有可用档位、接触越界分别判定。</p>
        {r.study.options.map((o) => (
          <div className="cn-calc" key={o.angle + '-' + o.diameter}>
            <b>
              Ø{o.diameter} · {o.angle}°　
              {o.possible
                ? '截面可行'
                : !o.flank
                  ? '接触越界'
                  : o.interval[0] > o.interval[1]
                    ? '高度带无交集'
                    : '无可用档位'}
            </b>
            <p>
              交线 {o.interval[0] > o.interval[1] ? '下限高于上限' : span(o.interval)} · {o.grid} 个档位
              <br />
              接触 {span(o.contact)}
            </p>
            {o.possible && (
              <p>
                取 {o.height}，Z {span(o.extremes)}，余量 {mm(o.margin! * 1000, 3)} μm
              </p>
            )}
          </div>
        ))}
      </details>
    </>
  )
}

function Plans({ result }: { result: Result }) {
  const { record: r, preview: p } = result,
    d = p?.report.decision
  return (
    <>
      <p className="cn-tag">{result.edition ? '首版选择' : r.ready ? '建议进入三维' : '原理比较'}</p>
      <h1>
        {r.ready
          ? heading.exchange
          : heading[r.study.recommendation === 'exchange' ? 'clarify' : r.study.recommendation]}
      </h1>
      {r.issues.length > 0 && (
        <div className="cn-note" role="alert">
          {r.issues.map((v) => (
            <p key={v}>{v}</p>
          ))}
        </div>
      )}
      {d && d.range.currentMargin < 0 && (
        <p className="cn-note">
          原测头量程还差 {mm(-d.range.currentMargin, 3)} mm · Ø{d.range.diameter} {d.range.ray}
          。仅可继续设计，需量测组确认。
        </p>
      )}
      {r.study.plans.map((a, i) => (
        <article key={a.id} className={r.ready && a.id === 'exchange' ? 'cn-recommend' : ''}>
          <h3>
            <span>{'ABC'[i]}</span>
            {a.name}
          </h3>
          <p>{a.finding}</p>
          <p>{a.process}</p>
          <p className="cn-muted">{a.reverse}</p>
        </article>
      ))}
      <small>工艺、材料和维护成本为初步建议。仅换座方案可接入这套三维工位。</small>
    </>
  )
}
export default function Concept({ brand }: { brand: ReactNode }) {
  const [brief, write] = useState(''),
    [facts, update] = useState<Facts>(empty),
    [parts, load] = useState<(LocalPart | null)[]>([null, null]),
    [labels, describe] = useState(['', ''])
  const [busy, wait] = useState(''),
    [error, warn] = useState(''),
    [page, list] = useState<Page>(),
    [result, show] = useState<Result>()
  const [index, move] = useState(0),
    [beam, ray] = useState(0),
    [scene, inspect] = useState(false),
    [checked, sign] = useState(false),
    [title, rename] = useState('双规格轴件检测工位')
  const work = useRef<AbortController | null>(null),
    operation = useRef<Save | null>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const edition = result?.edition,
    preview = result?.preview
  const disabled = !!busy
  async function run(note: string, task: (signal: AbortSignal) => Promise<void>) {
    if (work.current) return
    const c = new AbortController()
    work.current = c
    wait(note)
    warn('')
    try {
      await task(c.signal)
    } catch (e) {
      if (!c.signal.aborted) warn(e instanceof Error ? e.message : '暂时无法完成，请重试。')
    } finally {
      if (work.current === c) {
        work.current = null
        wait('')
      }
    }
  }
  async function refresh(signal: AbortSignal, before?: string) {
    const next = await api<Page>(
      '/concepts' + (before ? '?before=' + encodeURIComponent(before) : ''),
      signal
    )
    list((v) => (before && v ? { items: v.items.concat(next.items), more: next.more } : next))
  }
  useEffect(() => {
    void run(initialId ? '正在核对首版和两份 STEP…' : '正在读取委托…', async (s) => {
      if (initialId) {
        if (!uid(initialId)) throw Error('项目编号不正确。')
        const v = await api<Result>('/concepts/' + initialId, s)
        check(v, v.record.request, initialId)
        show(v)
      } else await refresh(s)
    })
    return () => {
      work.current?.abort()
      work.current = null
    }
  }, [])
  function reset() {
    operation.current = null
    sign(false)
    warn('')
    scroll.current?.scrollTo(0, 0)
  }
  function fill() {
    void run('正在读取合成 STEP…', async (s) => {
      const files = await samples(s)
      load(files)
      update(standard)
      write(example)
      describe(partLabels)
    })
  }
  function input(j: number, file: File) {
    void run('正在核对本机文件…', async (s) => {
      const f = await readLocalPart(file, s)
      load(change(parts, j, f))
      describe(change(labels, j, ''))
    })
  }
  function compare(next = labels) {
    if (parts.some((v) => !v) || !brief.trim()) {
      warn('请先说明任务，并带入两份 STEP。')
      return
    }
    const files = parts as LocalPart[]
    const request: Request = {
      brief: brief.trim(),
      parts: files.map((f, j) => ({
        sha256: f.sha256,
        size: f.raw.size,
        brief: next[j].trim(),
        pick: null,
        requiredPitch: null,
      })),
      facts,
    }
    void run('识别工件、比较原理并核对截面…', async (s) => {
      const value = await send<Result>(files, request, s)
      check(value, request)
      reset()
      show(value)
      describe(next)
      if (!value.preview) inspect(false)
    })
  }
  function choose(face: number) {
    if (disabled || !preview || edition) return
    const v = preview.views[index].part
    const land = v.part.lands.find((l) => l.face === face && l.diameter === v.diameter)
    const end = v.part.planes.find((e) => e.face === face && e.side !== 'shoulder')
    if (!land && !end) {
      warn('请选择同径外圆或最外端面。')
      return
    }
    const current = preview.report.states[index]
    const name = land?.name ?? current.land?.name,
      side = end?.side ?? current.terms.side
    const next = [
      name ? '测 ' + name : '',
      side ? (side === 'left' ? '左' : '右') + '端定位' : '',
      current.terms.reach !== undefined ? '固定外伸 ' + current.terms.reach : '',
    ]
      .filter(Boolean)
      .join('，')
    compare(change(labels, index, next))
  }
  function save() {
    if (!checked || !preview || !result?.record.ready || edition || !title.trim()) return
    const cmd = operation.current ?? {
      request: result.record.request,
      operation: crypto.randomUUID(),
      choice: 'exchange',
      title: title.trim(),
      expected: result.seal,
      confirm: preview.confirm,
    }
    operation.current = cmd
    void run('重新核对两件并建立首版…', async (s) => {
      const { edition: a } = await send<{ edition: RecordItem }>(parts as LocalPart[], cmd, s)
      checkRecord(a, cmd.operation)
      checkView(preview, a.form.query, a)
      if (a.title !== cmd.title || a.revision !== 1) throw Error('保存结果不符，请从委托重新打开。')
      show({ ...result, edition: a })
      history.replaceState(null, '', link(a.ref.id))
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>总体方案</b>
      <span className="pr-sub">{edition?.title ?? 'M12 · 双规格检测工位'}</span>
      <div className="pr-actions">
        {result || initialId ? (
          <a href={link()}>
            <FolderOpen size={16} />
            全部委托
          </a>
        ) : (
          <a href={recordURL()}>
            <ArrowLeft size={16} />
            工位方案
          </a>
        )}
      </div>
    </header>
  )
  const status = (
    <>
      {error && (
        <p role="alert" className="cn-note">
          {error}
        </p>
      )}
      {busy && (
        <p role="status" className="cn-muted">
          {busy}
        </p>
      )}
    </>
  )
  const shell = 'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell cn-shell'
  if (!result) {
    const last = page?.items.at(-1)
    return (
      <div className={shell}>
        {header}
        <main className="cn-desk" ref={scroll}>
          <div className="cn-layout">
            <section>
              <p className="cn-tag">M12　/　新委托</p>
              <h1>这台工位要解决什么问题？</h1>
              <p className="cn-muted">从两份阶梯轴和检测要求开始。先比较定位原理，确认后再建立项目。</p>
              <fieldset disabled={disabled}>
                <textarea
                  aria-label="设计委托"
                  maxLength={320}
                  rows={4}
                  placeholder="例如，两种轴按批检测，允许停机。控制轴心高度，保留检测头与基座。"
                  value={brief}
                  onChange={(e) => write(e.target.value)}
                />
                <div className="cn-line">
                  <button className="cn-link" onClick={fill} disabled={!!(brief || parts.some(Boolean))}>
                    带入样件和图纸条件
                  </button>
                  {brief || parts.some(Boolean) ? (
                    <button
                      className="cn-link"
                      onClick={() => {
                        write('')
                        describe(['', ''])
                        load([null, null])
                        update(empty)
                        warn('')
                      }}
                    >
                      <RotateCcw size={14} />
                      清空草稿
                    </button>
                  ) : (
                    <small>仅本机 · 不调用大模型</small>
                  )}
                </div>
                <div className="cn-parts">
                  {parts.map((f, j) => (
                    <div key={j}>
                      <div className="cn-line">
                        <b>工件 {j + 1}</b>
                        <FileControl
                          i={j}
                          name={f ? '更换文件' : '选择 STEP'}
                          load={(file) => input(j, file)}
                        />
                      </div>
                      {f && (
                        <small>
                          {f.name} · {f.sha256.slice(0, 8)}
                        </small>
                      )}
                      <input
                        aria-label={'工件 ' + (j + 1) + ' 测段和定位端'}
                        maxLength={96}
                        placeholder="测 L1，左端定位"
                        value={labels[j]}
                        onChange={(e) => describe(change(labels, j, e.target.value))}
                      />
                    </div>
                  ))}
                </div>
                <p className="cn-muted">
                  各一份 Ø20 和 Ø32，总长 72 mm，每件最多 2 MiB。测段不明可进三维选面。
                </p>
              </fieldset>
              <aside className="cn-history">
                <h2>已建项目</h2>
                {page && !page.items.length && (
                  <p className="cn-muted">暂无已选方案。首版委托、比较依据和工件将保存在这里。</p>
                )}
                {page?.items.map((v) =>
                  'unavailable' in v ? (
                    <p key={v.unavailable}>首版依据缺失</p>
                  ) : (
                    <a className="cn-line" key={v.ref.id} href={link(v.ref.id)}>
                      <span>
                        {v.title} · {new Date(v.created).toLocaleDateString('zh-CN')}
                      </span>
                      <ArrowUpRight size={17} />
                    </a>
                  )
                )}
                {page?.more && last && (
                  <button
                    className="cn-link"
                    disabled={disabled}
                    onClick={() =>
                      void run('正在查找…', (s) =>
                        refresh(s, 'unavailable' in last ? last.unavailable : last.ref.id)
                      )
                    }
                  >
                    更早的委托
                  </button>
                )}
              </aside>
            </section>
            <section className="cn-drawing">
              <p className="cn-tag">工程输入　/　mm</p>
              <h2>图纸与边界</h2>
              <p className="cn-muted">
                总装坐标沿 Y 进深，Z 向上。未给的数据留空，明确选择的高度对象优先于文字识别。
              </p>
              <fieldset disabled={disabled}>
                <Conditions facts={facts} update={update} />
              </fieldset>
              <details>
                <summary>这次比较采用的工艺条件</summary>
                <p>
                  按自重落座的刚性正圆计算，接触横距 5.50 至 12.00 mm。若选双平面支承，先试共角
                  90°、100°、110°、120°，半角偏差 ±0.020°，交线高度步距 0.01 mm。
                </p>
              </details>
              {status}
              <button className="cn-action" disabled={disabled} onClick={() => compare()}>
                比较总体方案
                <ArrowRight size={17} />
              </button>
            </section>
          </div>
        </main>
      </div>
    )
  }
  const r = result.record
  const edit = (
    <button
      className="cn-link"
      disabled={disabled}
      onClick={() => {
        reset()
        show(undefined)
        inspect(false)
        move(0)
      }}
    >
      <ArrowLeft size={15} />
      修改委托
    </button>
  )
  if (!scene || !preview) {
    return (
      <div className={shell}>
        {header}
        <main className="cn-desk" key="plans" ref={scroll}>
          <div className="cn-layout cn-assess">
            <section>
              <Plans result={result} />
            </section>
            <section className="cn-drawing">
              <div className="cn-line">{!edition ? edit : <b>第 1 版 · 已建立项目</b>}</div>
              {preview && (
                <button className="cn-action" onClick={() => inspect(true)}>
                  {edition ? '查看首版三维' : r.ready ? '选换座方案，核对三维' : '在三维中核对选面'}
                  <ArrowRight size={17} />
                </button>
              )}
              {edition && (
                <div className="cn-line">
                  <a href={batch(edition.latest.id)}>继续编辑第 {edition.latest.revision} 版</a>
                  <button
                    disabled={disabled}
                    className="cn-link"
                    onClick={() => void run('复算并打包…', (s) => delivery(edition.ref, s))}
                  >
                    <Download size={16} />
                    下载首版依据
                  </button>
                </div>
              )}
              {status}
              <Evidence result={result} />
            </section>
          </div>
        </main>
      </div>
    )
  }
  const {
    report: { states, decision },
    views,
  } = preview
  const s = states[index],
    v = views[index],
    fixed = !!edition || disabled
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene">
          <div className="wc-switch" aria-label="切换工件">
            {states.map((a, j) => (
              <button
                key={a.source}
                aria-pressed={j === index}
                disabled={disabled}
                onClick={() => {
                  move(j)
                  ray(0)
                }}
              >
                Ø{a.diameter} · {a.land?.name ?? '选段'}
              </button>
            ))}
          </div>
          <ShaftScene
            data={preview.data}
            result={v.result}
            study={v.scene}
            shaft={v.part}
            choose={ray}
            select={choose}
            index={beam}
            compare={{
              old: fixed,
              first: true,
              stop: v.stop,
              label: 'Ø' + s.diameter + ' · ' + (s.midY === null ? '尚未定位' : '中点 Y ' + s.midY),
            }}
          />
        </section>
        <aside className="wc-panel" aria-label="方案核对">
          <div className="wc-scroll">
            <button disabled={disabled} className="cn-link" onClick={() => inspect(false)}>
              <ArrowLeft size={16} />
              返回原理比较
            </button>
            <h1>{edition ? '已建立项目' : '核对两批的定位'}</h1>
            <p>
              按批更换 {r.study.angle}° 支承。
              {decision.stop === 'shared'
                ? '共用止挡，外伸 ' + decision.shared + ' mm。'
                : decision.stop === 'separate'
                  ? '止挡随批更换。'
                  : '轴向位置待定。'}
            </p>
            {r.intent.corrected && (
              <p className="cn-note">已按人工选择改为轴心控制，原委托保留在首版。</p>
            )}
            <div className="cn-sources">
              {states.map((a) => (
                <div key={a.source}>
                  <b>
                    Ø{a.diameter} · +{a.axis} → +Y
                  </b>
                  <p>
                    {a.land?.name ?? '待选外圆'} ·{' '}
                    {!a.terms.side ? '定位端待选' : a.end.side === 'left' ? '左端定位' : '右端定位'} ·
                    交线高 {a.cut.height} mm
                  </p>
                  <small>
                    轴心余量 {mm(a.cut.margin * 1000, 3)} μm ·{' '}
                    {a.geometry?.ok ? '实体接触已核对' : '未核实接触'}
                  </small>
                </div>
              ))}
            </div>
            {!edition && (
              <>
                <p>可点三维外圆或端面修正 Ø{s.diameter}，重新计算后再确认。</p>
                <div className="ba-face">
                  {v.part.part.lands
                    .filter((l) => l.diameter === s.diameter)
                    .map((l) => (
                      <button
                        key={l.key}
                        disabled={fixed}
                        aria-pressed={l.key === s.land?.key}
                        onClick={() => choose(l.face)}
                      >
                        测 {l.name}
                      </button>
                    ))}
                  {v.part.part.planes
                    .filter((e) => e.side !== 'shoulder')
                    .map((e) => (
                      <button
                        key={e.key}
                        disabled={fixed}
                        aria-pressed={e.side === s.terms.side}
                        onClick={() => choose(e.face)}
                      >
                        {e.side === 'left' ? '左端' : '右端'}
                      </button>
                    ))}
                </div>
              </>
            )}
            {r.issues.map((v) => (
              <p key={v} className="cn-note">
                {v}
              </p>
            ))}
            <div className="ba-face">
              {s.beams.map((b, j) => (
                <button key={b.code} aria-pressed={j === beam} onClick={() => ray(j)}>
                  {b.code} · {mm(b.coverage.margin, 3)} mm
                </button>
              ))}
            </div>
            <p className="cn-note">
              两批最小余量（Ø{decision.range.diameter} · {decision.range.ray}）{' '}
              {mm(decision.range.currentMargin, 3)} mm。
              {decision.range.currentMargin <= 0 ? '量程待协调，不能用于判废。' : '仍需量测组确认。'}
              未改动测头和公共接口。
            </p>
            {edition ? (
              <p>委托对应首版。后续修改另存到双规格评审，当前最新第 {edition.latest.revision} 版。</p>
            ) : (
              r.ready && (
                <>
                  <label className="cn-title">
                    项目名称
                    <input
                      disabled={disabled}
                      value={title}
                      maxLength={48}
                      onChange={(e) => {
                        operation.current = null
                        rename(e.target.value)
                      }}
                    />
                  </label>
                  <label className="cn-check">
                    <input
                      type="checkbox"
                      disabled={disabled}
                      checked={checked}
                      onChange={(e) => sign(e.target.checked)}
                    />
                    已核对两批的轴向、测段、定位端与量程缺口
                  </label>
                </>
              )
            )}
          </div>
          <footer>
            {status}
            {edition ? (
              <>
                <a className="cn-link" href={batch(edition.ref.id) + '&mechanism='}>
                  首版机构
                </a>
                <a className="cn-action" href={batch(edition.latest.id)}>
                  继续编辑第 {edition.latest.revision} 版<ArrowRight size={16} />
                </a>
              </>
            ) : (
              <>
                {edit}
                <button
                  className="cn-action"
                  disabled={!r.ready || !checked || disabled || !title.trim()}
                  onClick={save}
                >
                  建立项目
                  <ArrowRight size={16} />
                </button>
              </>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
}
