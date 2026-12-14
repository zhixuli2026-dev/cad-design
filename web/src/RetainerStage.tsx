import { useEffect, useState, useRef, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, Undo2, Save, FolderOpen } from 'lucide-react'
import { api, type Exercise } from './practiceData'
import type { Result } from './windowStudy'
import { fmt, interval, type Design as Parent } from './fenceStudy'
import {
  keys,
  fields,
  values,
  valid,
  belongs,
  initial,
  file,
  focus,
  parse,
  reasons,
  titles,
  option,
  steps,
  type Design,
  type Frame,
  type Proof,
  type Setup,
  type Key,
} from './retainerStudy'
import RetainerScene, { objects, type Part } from './RetainerScene'
import { Impact, SaveEdition } from './RecordControls'
import { ExportPanel } from './ExportPanel'
import { scopes, recordURL, type Opened, type Edition, type Delta } from './recordStudy'
import './retainer.css'

function inspect(id: Part, s: Setup) {
  switch (id) {
    case 'A':
    case 'B':
      return '沿 +Z 旋进，杆长 ' + s.length + ' mm。平端贴基座底面。螺纹用同径圆柱简化，未计算预紧力。'
    case 'toolA':
    case 'toolB':
      return (
        '套筒外径 ' + s.diameter + ' mm，内六角对边 8.2 mm。套准后随头部旋进。退出 5 mm，再从外侧移走。'
      )
    case 'table':
      return '从基座端面向内退让 ' + s.setback + ' mm。假设的工作台占位，需用实际安装界面确认。'
    case 'floor':
      return '从基座底面向下 ' + s.drop + ' mm 的假设边界，限制工具进出。'
    case 'jaw':
      return '顶部贴基座，侧壁靠端面。只在止挡副本提议两处攻丝。原有底孔与工作站都保留。'
    case 'base':
      return '底面 Z 20，接触来自下方两颗平端螺钉。原底板不加孔。'
    case 'shaft':
      return '止挡限制单向移动。工件仍能离挡和转动，夹紧方式未确定。'
  }
}
function digits(n: number) {
  return fmt(+n.toFixed(4))
}

export default function RetainerStage({
  brand,
  data,
  result,
  parent,
  opened,
  onRecord,
  back,
}: {
  brand: ReactNode
  data: Exercise
  result: Result
  parent: Parent
  opened?: Opened
  onRecord?: (edition: Edition) => void
  back: () => void
}) {
  const [design, set] = useState<Design | undefined>(opened?.design)
  const [base, remember] = useState<Edition | undefined>(opened?.record)
  const [delta, compare] = useState<Delta>()
  const [showSave, dialog] = useState(false)
  const [mode, setMode] = useState(opened?.record.view.mode ?? 0)
  const [downloadError, retry] = useState('')
  const [exporting, building] = useState(false)
  const [declined, decline] = useState('')
  const [savedNow, notify] = useState(false)
  const [undo, history] = useState<Setup[]>([])
  const [draft, edit] = useState(() =>
    values(opened?.design.report.request.setup ?? initial(parent).setup)
  )
  const [busy, wait] = useState(opened ? '' : '检查工具与压紧行程…')
  const [error, warn] = useState('')
  const [unknown, refuse] = useState(false)
  const [input, type] = useState('')
  const [proof, save] = useState<Proof>()
  const [picked, pick] = useState<Part | undefined>(opened?.record.view.picked ?? undefined)
  const [index, setIndex] = useState(opened?.record.view.index ?? 0)
  const [reverse, flip] = useState(opened?.record.view.reverse ?? false)
  const active = useRef<AbortController | null>(null),
    answer = useRef<HTMLDivElement>(null)
  const t = design?.report,
    s = t?.request.setup
  const ready = keys.every((k) => valid(k, draft[k]))
  const dirty = !!s && keys.some((k) => String(s[k]) !== draft[k])
  const pending = dirty || !!input
  const cursorChanged =
    base &&
    (base.view.mode !== mode ||
      base.view.index !== index ||
      base.view.reverse !== reverse ||
      base.view.picked !== (picked ?? null))
  const problem = t?.issues[0]
  const proposal = t && option(t)
  const worst = t?.checks.find((r) => r.id === t.critical)
  const pos = t?.path[index]
  function jump(i: number) {
    setIndex(i)
    pick(undefined)
  }
  function show(p?: Part) {
    pick(p)
    answer.current?.scrollTo(0, 0)
  }
  async function act(message: string, job: (c: AbortController) => Promise<void>) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    wait(message)
    warn('')
    retry('')
    refuse(false)
    save(undefined)
    try {
      await job(c)
    } catch (e) {
      if (!c.signal.aborted) warn(e instanceof Error ? e.message : '未完成检查。')
    } finally {
      if (active.current === c) wait('')
    }
  }
  function run(setup: Setup, revert = false) {
    void act('核对止挡、行程与工具…', async (c) => {
      const req = { ...initial(parent), setup }
      const d = base
        ? await api<Design & { delta: Delta }>('/records/revise', c.signal, { base: base.ref, setup })
        : await api<Design>('/retainer/plan', c.signal, req)
      if (c.signal.aborted) return
      if (
        !belongs(d, req) ||
        d.report.reach !== parent.report.reach ||
        d.report.sign !== parent.report.options[parent.report.selected].sign
      )
        throw Error('固定条件与当前止挡不符。')
      if (s) history((old) => (revert ? old.slice(0, -1) : [...old.slice(-15), s]))
      set(d)
      compare(base && 'delta' in d ? (d.delta as Delta) : undefined)
      decline('')
      notify(false)
      type('')
      edit(values(setup))
      jump(focus(d.report))
      flip(false)
      show()
    })
  }
  function change(delta: Partial<Setup>) {
    if (s && !busy) run({ ...s, ...delta })
  }
  function build() {
    if (!design || !t || busy || problem || pending || error) return
    building(true)
    void act('重建止挡副本和螺钉，核对 STEP、接触与工具…', async (c) => {
      try {
        const job = { request: t.request, expected: design.fingerprint }
        const p = base
          ? await api<Proof>('/records/generate', c.signal, { base: base.ref, job })
          : await api<Proof>('/retainer/generate', c.signal, job)
        const download = await file(design, p)
        if (c.signal.aborted) return
        const a = document.createElement('a')
        a.download = 'M12-' + t.datum + '-retainer-' + p.manifest.stem + '.zip'
        a.href = URL.createObjectURL(download)
        a.click()
        setTimeout(() => URL.revokeObjectURL(a.href), 30000)
        save(p)
        show()
      } catch (e) {
        if (!c.signal.aborted) {
          retry(e instanceof Error ? e.message : '导出失败，请重试。')
          answer.current?.scrollTo(0, 0)
        }
      } finally {
        building(false)
      }
    })
  }
  useEffect(() => {
    if (!opened) run(initial(parent).setup)
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [parent, opened])
  function reset() {
    if (!s) return
    if (pending) {
      edit(values(s))
      type('')
      refuse(false)
    } else if (undo.length) run(undo[undo.length - 1], true)
  }
  function stage(name: Frame['stage']) {
    if (!t) return
    const i = t.path.findIndex((p) => p.stage === name)
    if (i >= 0) jump(i)
  }
  function field(k: Key) {
    const [name, min, max] = fields[k]
    return (
      <label key={k}>
        {name}
        <span>
          <input
            aria-label={name}
            aria-invalid={!valid(k, draft[k])}
            value={draft[k]}
            inputMode="decimal"
            maxLength={9}
            disabled={!!input}
            title={min + ' 至 ' + max}
            onChange={(e) => edit({ ...draft, [k]: e.target.value.trim() })}
          />
          {k === 'spread' ? ' μm' : ' mm'}
        </span>
      </label>
    )
  }
  return (
    <div className="pr-shell sr-shell co-shell sh-shell fe-shell rt-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>止挡固定</b>
        <span className="pr-sub">
          {base
            ? base.title + ' · 第 ' + base.revision + ' 版'
            : 'M12 · ' + parent.report.target.name + ' · ' + parent.report.reach + ' mm · 合成工况'}
        </span>
        <div className="pr-actions">
          <a className="rs-open" href={recordURL(base?.ref.id)} target="_blank" rel="noreferrer">
            <FolderOpen size={16} />
            工位方案
          </a>
          <button disabled={!!busy || !!error || !t || pending} onClick={() => dialog(true)}>
            <Save size={16} />
            {base ? '保存新版本' : '保存方案'}
          </button>
          <button disabled={!!busy || !!error || !t || !!problem || pending} onClick={build}>
            <Download size={16} />
            导出固定件
          </button>
          <button onClick={back} disabled={!!busy}>
            <ArrowLeft size={16} />
            {opened ? '返回列表' : '返回止挡'}
          </button>
        </div>
      </header>
      {showSave && design && (
        <SaveEdition
          base={base}
          design={design}
          view={{ index, reverse, picked: picked ?? null, mode }}
          rejected={declined}
          close={() => dialog(false)}
          saved={(e) => {
            dialog(false)
            remember(e)
            compare(undefined)
            notify(true)
            onRecord?.(e)
            answer.current?.scrollTo(0, 0)
          }}
        />
      )}
      {exporting && (
        <div role="status" className="rs-export">
          正在重建并核对 STEP。首次生成可能需要几十秒，请保留此页。
        </div>
      )}
      {error ? (
        <div className="launch">
          <p role="alert">{error} 未保留可导出结果。</p>
          <button
            className="secondary"
            onClick={() => run(base?.report.request.setup ?? initial(parent).setup)}
          >
            {base ? '按保存条件重试' : '恢复初始条件'}
          </button>
        </div>
      ) : design && t && s && worst && pos ? (
        <div className="pr-body" inert={!!busy} aria-busy={!!busy}>
          {busy && !exporting && (
            <div role="status" className="co-wait">
              {busy}
            </div>
          )}
          <RetainerScene
            {...{ data, result, parent, design, index, reverse, jump, picked, mode }}
            change={(n) => {
              setMode(n)
              if (picked === 'shaft' || picked === 'floor') show()
            }}
            pick={show}
          />
          <aside className="sr-panel" aria-label="固定校核">
            <div className="sr-controls">
              <div className="pr-row">
                <div className="pr-options" aria-label="工具次序">
                  {(['separate', 'together'] as const).map((d) => (
                    <button
                      key={d}
                      aria-pressed={s.drive === d}
                      disabled={pending}
                      onClick={() => change({ drive: d })}
                    >
                      {d === 'separate' ? '依次操作' : '同时操作'}
                    </button>
                  ))}
                </div>
                <div className="pr-options" aria-label="装卸方向">
                  {[false, true].map((v) => (
                    <button
                      key={String(v)}
                      aria-pressed={reverse === v}
                      onClick={() => {
                        flip(v)
                        jump(v ? t.path.length - 1 : 0)
                      }}
                    >
                      {v ? '拆卸' : '装入'}
                    </button>
                  ))}
                </div>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const patch = parse(input)
                  if (!patch || dirty) {
                    refuse(true)
                    return
                  }
                  change(patch)
                }}
              >
                <input
                  aria-label="固定试改指令"
                  value={input}
                  maxLength={58}
                  disabled={dirty}
                  placeholder="例如，台面退让改为 10 mm"
                  onChange={(e) => {
                    type(e.target.value)
                    refuse(false)
                  }}
                />
                <button aria-label="执行固定试改" disabled={!input}>
                  <ArrowRight size={17} />
                </button>
              </form>
              {unknown && (
                <small role="alert" className="sr-problem">
                  未执行。请单独试改一项，并注明单位。
                </small>
              )}
            </div>
            <div ref={answer} className="sr-answer" aria-live="polite">
              <h2>{problem ? reasons[problem] : '可试装固定件'}</h2>
              {downloadError && (
                <p role="alert" className="sr-problem">
                  {downloadError}{' '}
                  <button disabled={pending || !!busy} onClick={build}>
                    重试导出
                  </button>
                </p>
              )}
              {base && (
                <div className="rs-baseline">
                  <a target="_blank" rel="noreferrer" href={recordURL(base.ref.id)}>
                    {base.title} · 第 {base.revision} 版
                  </a>
                  <p>
                    {pending || base.fingerprint !== design.fingerprint
                      ? '有未保存的试改'
                      : cursorChanged
                        ? '查看位置有变，原记录未改'
                        : savedNow
                          ? '已保存方案'
                          : '已复核原件和定位'}{' '}
                    · {base.reason}
                  </p>
                  {base.control && (
                    <p>
                      {scopes[base.control.scope]} · 外伸 {base.control.reach} mm · {base.control.reason}
                    </p>
                  )}
                  {!pending && base.fingerprint === design.fingerprint && (
                    <ExportPanel key={base.ref.id} item={base} />
                  )}
                  {base.todo && <p>待确认　{base.todo}</p>}
                  {delta && base.fingerprint !== design.fingerprint && <Impact delta={delta} />}
                </div>
              )}
              {picked && (
                <div className="rt-reason">
                  <b>{objects[picked]} · 接口依据</b>
                  <p>{inspect(picked, s)}</p>
                </div>
              )}
              {proof && !pending && (
                <p className="sr-good">
                  已核对并导出。每处接触 {digits(proof.checks.screws[0].area)} mm²，工具距邻位{' '}
                  {digits(proof.checks.screws[0].toolToNeighbor)} mm。
                </p>
              )}
              <p>
                按 {t.datum} 定位。
                {t.limits.length
                  ? '杆长可取 ' + interval(t.limits.length) + ' mm。'
                  : '杆长上下限没有交集。'}
                {problem === 'thread'
                  ? 'Ø4.2 通孔还缺少配套螺纹。'
                  : titles[worst.id] +
                    '最紧，' +
                    (worst.slack < 0 ? '还差 ' : '余 ') +
                    digits(Math.abs(worst.slack)) +
                    ' mm。'}
              </p>
              {problem === 'adjacent' && s.drive === 'together' && (
                <p className="sr-problem">
                  孔距 12 mm。
                  {s.diameter > 12
                    ? '两套筒重叠 ' + fmt(s.diameter - 12) + ' mm。'
                    : '套筒之间需留 0.5 mm。'}
                  可改为依次操作。
                </p>
              )}
              <div className="rt-checks">
                <div>
                  <span>查看位置</span>
                  <span>可用</span>
                  <span>至少</span>
                  <span>余量 / mm</span>
                </div>
                {t.checks
                  .filter(
                    (r) =>
                      ['neck', 'engagement', 'travel', 'wall', 'adjacent', 'floor'].includes(r.id) ||
                      r.slack < 0
                  )
                  .map((r) => (
                    <button
                      key={r.id}
                      className={r.slack < 0 ? 'sr-problem' : ''}
                      onClick={() => stage(r.stage)}
                      title={'定位到' + steps[r.stage]}
                    >
                      <span>{titles[r.id]}</span>
                      <span>{digits(r.actual)}</span>
                      <span>{digits(r.required)}</span>
                      <span>{digits(r.slack)}</span>
                    </button>
                  ))}
              </div>
              <p>
                套筒{t.limits.maxDiameter ? '外径至多 ' + t.limits.maxDiameter + ' mm' : '没有可用直径'}
                。台面至少退让 {t.limits.minSetback} mm，下方净深至少 {t.limits.minDrop} mm。
              </p>
              <details className="fe-budget">
                <summary>安装条件与误差</summary>
                <p>
                  台面从基座端部向内退让，净深从基座底面向下量。夹口偏差取双向极限。工作台和下界均为合成占位。
                </p>
                {keys.filter((k) => k !== 'length' && k !== 'diameter').map(field)}
                <label>
                  止挡副本
                  <select
                    aria-label="副本孔型"
                    disabled={pending}
                    value={s.thread ? 'thread' : 'pilot'}
                    onChange={(e) => change({ thread: e.target.value === 'thread' })}
                  >
                    <option value="thread">拟攻丝 · Ø5 简化</option>
                    <option value="pilot">保留 Ø4.2 底孔</option>
                  </select>
                </label>
              </details>
              <details>
                <summary>行程、基准与未决项</summary>
                <p>
                  下唇 6 ±0.1 mm，杆长 ±0.1 mm。预伸 0.5 mm，夹口余隙 {interval(t.limits.gap)} mm，需旋进{' '}
                  {interval(t.limits.advance)} mm。假设每转进给 1
                  mm。按名义位置分步显示，工具转动按外包络检查。
                </p>
                <p>
                  原止挡外伸 {t.reach} mm，{t.land}{' '}
                  两束公称及极限仍在目标段。只研究两颗螺钉固定止挡。工件可离挡、自转。未校核预紧、真实螺纹、材料、刚度和工具手柄。
                </p>
                {t.checks.slice(0, 4).map((r) => (
                  <p key={r.id}>
                    {titles[r.id]}余量 {digits(r.slack)} mm
                  </p>
                ))}
              </details>
            </div>
            <div className="sr-foot co-adjust fe-foot">
              <div className="pr-row">
                <b>调整固定件</b>
                <button disabled={!pending && !undo.length} onClick={reset}>
                  <Undo2 size={14} />
                  {pending ? '取消输入' : '撤销试改'}
                </button>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (ready && dirty && !input)
                    change(Object.fromEntries(keys.map((k) => [k, +draft[k]])))
                }}
              >
                {field('length')}
                {field('diameter')}
                <button className="primary" disabled={!ready || !dirty || !!input}>
                  复算
                </button>
              </form>
              {dirty ? (
                <small role="status" className={ready ? '' : 'sr-problem'}>
                  {ready ? '尚未复算，图中为上次结果。' : '请核对范围与单位，尺寸最多三位小数。'}
                </small>
              ) : proposal ? (
                <div className="rs-recommend">
                  {declined ? (
                    <>
                      <small>保留当前条件</small>
                      <button onClick={() => decline('')}>再看建议</button>
                    </>
                  ) : (
                    <>
                      <button
                        disabled={pending}
                        className="fe-mid"
                        onClick={() => change(proposal.patch)}
                      >
                        {proposal.label}
                      </button>
                      <button disabled={pending} onClick={() => decline(proposal.label)}>
                        暂不采用
                      </button>
                    </>
                  )}
                </div>
              ) : (
                <small>
                  {s.thread
                    ? '仅止挡副本拟攻丝。压紧力和工件夹紧待核。'
                    : '保留底孔时仅展示假设位置，不能压紧。'}
                </small>
              )}
            </div>
          </aside>
        </div>
      ) : (
        <div className="launch" role="status">
          {busy}
        </div>
      )}
    </div>
  )
}
