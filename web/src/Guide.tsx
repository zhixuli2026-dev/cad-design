import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, FileUp, Undo2, Download, Check, LoaderCircle } from 'lucide-react'
import type { SessionView } from './changeData'
import type { ComparisonLayers } from './scene'
import { View } from './DatumView'
import { fmt, direction } from './datumData'
import GuideView from './GuideView'
import { Options, OptionsResult } from './Options'
import {
  begin,
  eligible as allowed,
  view,
  taskFor,
  choose as selection,
  type Study,
  type Board,
  type Axis,
  type Variant,
} from './guideOptions'
import { fingerprint } from './practiceData'
import { header } from './passageData'
import { download } from './locatorData'
import {
  blank,
  fields,
  sample,
  reasons,
  instruction,
  inspectOnly,
  errors,
  makeTask,
  longest,
  selected,
  type Read,
  type Links,
  type Result,
  type Fields,
  type Restore,
  type Placement,
  type Delivery,
} from './guideData'
import './guide.css'

type Props = {
  session: SessionView
  brand: ReactNode
  practice?: boolean
  saved?: Restore
  back: () => void
}
type Work = { file: File; data: Read }
function Empty({ session }: { session: SessionView }) {
  const mesh = session.initial.base
  const [scene] = useState<ComparisonLayers>({
    local: true,
    chunks: [{ mesh, color: 0x93aacc }],
    outlines: [],
  })
  const [bounds] = useState([-36, -24, 20, session.report.plan.basis.base, 24, 30])
  return (
    <main className="gd-empty">
      <View kind="assembly" underside geometry={scene} bounds={bounds} title="总装 · 基座下方" />
      <div className="dt-caption">基座固定 · 紧固前临时借用一个空孔 · 不改变原工位</div>
    </main>
  )
}
type InputProps = { value: Fields; update: (patch: Partial<Fields>) => void }
function Conditions({ value, update, options }: InputProps & { options?: ReactNode }) {
  function field(k: keyof Fields, name: string, text = false) {
    return (
      <label>
        {name}
        <input
          aria-label={name}
          type="text"
          autoComplete="off"
          maxLength={text ? 64 : 10}
          inputMode={text ? 'text' : 'decimal'}
          value={value[k]}
          onChange={(e) => update({ [k]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <>
      <div className="sd-grid">
        {field('edition', '销版次', true)}
        {field('authority', '任务与许可来源', true)}
      </div>
      {options ?? (
        <>
          {field('instruction', '功能委托', true)}
          <div className="pr-options">
            <button
              aria-pressed={value.instruction === instruction}
              onClick={() => update({ instruction })}
            >
              只许缩短手柄
            </button>
            <button
              aria-pressed={value.instruction === inspectOnly}
              onClick={() => update({ instruction: inspectOnly, manual: '' })}
            >
              只检查
            </button>
          </div>
        </>
      )}
      <h3>功能要求 · mm</h3>
      <div className="sd-grid">
        {field('length', '最短导向')}
        {field('area', '最小止靠面积 mm²')}
        {field('radial', '最小径向间隙')}
        {field('play', '最大直径差')}
        {field('travel', '抽出量')}
        {field('clearance', '通道净空')}
        {field('retain', '最短保留端距')}
        {!options && field('manual', '手调端距 · 可空')}
      </div>
      <p>端距从轴线量到所选手柄端面。留空时在许可内按 0.1 mm 步长试算。</p>
      <details>
        <summary>图样极限 · {value.drawing || '未知'}</summary>
        {field('drawing', '图样来源', true)}
        <div className="sd-grid">
          {field('boreMin', '孔径下限')}
          {field('boreMax', '孔径上限')}
          {field('pinMin', '销径下限')}
          {field('pinMax', '销径上限')}
        </div>
        <button
          className="pr-link"
          onClick={() => update({ drawing: '', boreMin: '', boreMax: '', pinMin: '', pinMax: '' })}
        >
          极限待确认
        </button>
      </details>
      <details>
        <summary>下方横梁 · {value.owner || '未知'}</summary>
        {field('owner', '边界来源', true)}
        <p>总装系下的矩形占用区，单位 mm。需要现场核对。</p>
        <div className="sd-grid">
          {field('xmin', 'X 最小')}
          {field('xmax', 'X 最大')}
          {field('ymin', 'Y 最小')}
          {field('ymax', 'Y 最大')}
          {field('zmin', 'Z 最小')}
          {field('zmax', 'Z 最大')}
        </div>
        <button
          className="pr-link"
          onClick={() =>
            update({ owner: '', xmin: '', xmax: '', ymin: '', ymax: '', zmin: '', zmax: '' })
          }
        >
          边界待确认
        </button>
      </details>
    </>
  )
}
function Outcome({
  value,
  after,
  choose,
  veto,
}: {
  value: Result
  after: boolean
  choose: (v: boolean) => void
  veto: boolean
}) {
  const {
    before,
    after: next,
    plan: { fit },
    request: q,
    state,
  } = value.review
  const item = selected(value, after)
  const changed = next.reach !== before.reach
  const title =
    state === 'check'
      ? '仅检查原件'
      : state === 'review'
        ? '尚不能确认'
        : state === 'keep'
          ? '可保留原件'
          : state === 'manual'
            ? '手调方案可复验'
            : '建议缩短手柄'
  return (
    <>
      <div className="pr-row">
        <h2>{veto ? '已否决，保留原件' : title}</h2>
        <small>{q.edition}</small>
      </div>
      {changed && (
        <>
          <p>只改手柄所选端，销轴与基座固定。体积减少 {fmt(before.volume - next.volume)} mm³。</p>
          {value.review.neighbor && (
            <p>
              若保留到 {value.review.neighbor.reach} mm，净空只有 {value.review.neighbor.gap}{' '}
              mm，低于要求的 {q.clearance} mm。按 0.1 mm 步长，{next.reach} mm 是可保留的最大端距。
            </p>
          )}
          <div className="pr-options">
            <button aria-pressed={!after} onClick={() => choose(false)}>
              原件 {before.reach} mm
            </button>
            <button disabled={veto} aria-pressed={after} onClick={() => choose(true)}>
              试案 {next.reach} mm
            </button>
          </div>
        </>
      )}
      <h3>装卸路径</h3>
      {item.rail ? (
        <>
          <p>
            就位 {fmt(item.rail.start.gap)} mm，抽出末端 {fmt(item.rail.end.gap)} mm。
          </p>
          <strong className={'gd-number' + (item.rail.path.safe ? '' : ' gd-red')}>
            {item.rail.path.safe ? '全程最小净空 ' : '净空不足 '}
            {item.rail.path.gap} mm
          </strong>
          {item.rail.intervals.map((hit, i) => (
            <p className="pr-warn" key={i}>
              {hit.feature === 'handle' ? '手柄' : '销轴'}与横梁相遇。抽出 {hit.exit.join(' 至 ')}{' '}
              mm，反向装入 {hit.entry.join(' 至 ')} mm。
            </p>
          ))}
        </>
      ) : (
        <p>未给出横梁位置。</p>
      )}
      {item.issues.map((code) => (
        <p className="pr-warn" key={code}>
          {errors[code] ?? code}
        </p>
      ))}
      <h3>导向与有限止靠</h3>
      <table className="rv-table">
        <thead>
          <tr>
            <th>项目</th>
            <th>核对值</th>
            <th>要求</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>导向长度</td>
            <td>{fmt(item.length)}</td>
            <td>≥ {q.length}</td>
          </tr>
          <tr>
            <td>搭接 mm²</td>
            <td>{fmt(item.pad)}</td>
            <td>≥ {q.area}</td>
          </tr>
          <tr>
            <td>径向最差</td>
            <td>{fit.radial ?? '未知'}</td>
            <td>≥ {q.radial}</td>
          </tr>
          <tr>
            <td>直径差范围</td>
            <td>{fit.min == null ? '未知' : fit.min + ' ~ ' + fit.max}</td>
            <td>≤ {q.play}</td>
          </tr>
        </tbody>
      </table>
      <p>
        公称直径差 {fit.nominal} mm，轴偏 {fmt(fit.offset)}{' '}
        mm。仅按给定尺寸极限核对，不含形位、受力和磨损。
      </p>
      <details>
        <summary>来源与许可</summary>
        <p>
          {q.authority} · {q.instruction}
        </p>
        <p>
          {q.limits?.drawing ?? '极限未知'} · {q.beam?.owner ?? '边界未知'} ·{' '}
          {q.phase === 'temporary' ? '临时空孔' : '未确认空孔'}
        </p>
        <p>本页限制周向摆放。实际防转与抽销机构待核。</p>
      </details>
    </>
  )
}

export default function Guide({ session, brand, practice, saved, back }: Props) {
  const [work, set] = useState<Work>()
  const [links, put] = useState<Links>(blank)
  const [undo, save] = useState<Links[]>([])
  const [placement, solve] = useState<Placement>()
  const [form, edit] = useState<Fields>(() => fields(saved?.request))
  const [conditions, ready] = useState(false)
  const [phase, grant] = useState(false)
  const [changed, replace] = useState(false)
  const [busy, wait] = useState('')
  const [message, warn] = useState('')
  const [comparing, compare] = useState(!!saved?.last)
  const [draft, write] = useState(() => begin(saved?.last ? (saved.request as Study) : undefined))
  const [board, analyze] = useState<Board>()
  const [focus, look] = useState<Axis>()
  const [denied, deny] = useState<Axis[]>([])
  const [legacy, show] = useState<Result>()
  const current = board?.comparison.rows.find((row) => row.axis === focus)
  const result = board && current ? view(board, current) : legacy
  const [after, choose] = useState(false)
  const [travel, move] = useState(0)
  const [veto, reject] = useState(false)
  const [agree, confirm] = useState(false)
  const [done, deliver] = useState<Delivery>()
  const file = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const task = useRef<AbortController | null>(null)
  const url = practice ? '/api/practice/guide' : '/api/projects/support/incoming/joint/guide'
  const source = session.source
  const data = work?.data
  const directionVector = data?.fixed.directions.find((d) => d.id === links.clock)?.n
  const ref = (directionVector ? direction(directionVector).replace('−', '-') : '+X') as Axis
  const active = !!data && !conditions
  const different = result && result.review.before.reach !== result.review.after.reach
  const eligible =
    (!board || allowed(current, denied)) &&
    !!result &&
    result.review.state !== 'check' &&
    result.review.state !== 'review' &&
    (!different || after) &&
    !veto &&
    phase
  useEffect(() => () => task.current?.abort(), [])
  useEffect(() => {
    if (!data) return
    const c = new AbortController()
    async function refresh() {
      try {
        const res = await fetch(url + '/solve', {
          method: 'POST',
          signal: c.signal,
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({ source, sha256: data!.tool.sha256, links }),
        })
        const p = await res.json()
        if (c.signal.aborted) return
        if (!res.ok) throw Error(typeof p.detail === 'string' ? p.detail : '请检查基准和数值')
        solve(p)
      } catch (e) {
        if (!c.signal.aborted) warn(e instanceof Error ? e.message : '定位失败')
      }
    }
    void refresh()
    return () => c.abort()
  }, [data, links, source, url])
  function clear() {
    deliver(undefined)
    confirm(false)
    show(undefined)
    analyze(undefined)
    look(undefined)
    deny([])
    move(0)
    choose(false)
    reject(false)
    warn('')
  }
  function reset() {
    clear()
    grant(false)
    set(undefined)
    put(blank)
    save([])
    solve(undefined)
    ready(false)
  }
  function change(patch: Partial<Links>, history = true) {
    if (!active || busy) return
    clear()
    solve(undefined)
    if (history) save((v) => [...v.slice(-23), links])
    put({ ...links, ...patch })
  }
  function update(patch: Partial<Fields>) {
    clear()
    edit({ ...form, ...patch })
  }
  function switchTo(row: Variant) {
    if (busy || done) return
    look(row.axis)
    confirm(false)
    warn('')
  }
  function rejectCurrent(a: Axis) {
    confirm(false)
    warn('')
    deny(denied.includes(a) ? denied.filter((k) => k !== a) : [...denied, a])
  }
  function top() {
    panel.current?.scrollTo(0, 0)
  }
  function stop() {
    task.current?.abort()
    task.current = null
    wait('')
    confirm(false)
    warn('已停止等待。原工位保留。')
  }
  async function execute(raw?: File, run = false) {
    const selectedFile = raw ?? work?.file
    if (
      !selectedFile ||
      task.current ||
      (!raw && (!data || placement?.state !== 'located')) ||
      (run && (!agree || !eligible))
    )
      return
    const c = new AbortController()
    task.current = c
    warn('')
    wait(
      raw
        ? '识别外圆与通孔'
        : run
          ? '复验工位、测线与导向副本'
          : comparing
            ? '比较手柄、工具与尺寸极限'
            : '核对轮廓、配合与扫掠'
    )
    try {
      if (raw) reset()
      if (!/\.ste?p$/i.test(selectedFile.name) || selectedFile.size > 2097152 || !selectedFile.size)
        throw Error('请选择 2 MiB 以内的一件 STEP')
      const sha256 = await fingerprint(selectedFile)
      if (c.signal.aborted) return
      if (saved && !changed && sha256 !== saved.request.sha256) throw Error('请选择原销或勾选换件')
      const analyzeOptions = !raw && comparing
      const taskInput = () =>
        makeTask(source, sha256, links, analyzeOptions ? { ...form, manual: '' } : form, phase)
      const request = raw
        ? { source, sha256, reference: saved?.reference }
        : analyzeOptions
          ? {
              ...taskFor(taskInput(), draft, ref),
              run: run && board && current ? selection(board, current, denied) : undefined,
            }
          : {
              ...taskInput(),
              run: run
                ? { preview: result!.review.preview, confirmed: true, remove: true, trial: true }
                : undefined,
            }
      const res = await fetch(url + (raw ? '/read' : analyzeOptions ? '/compare' : ''), {
        method: 'POST',
        signal: c.signal,
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Cad-Intent': 'local-workbench',
          'X-Cad-Placement': header(request),
        },
        body: selectedFile,
      })
      const value = await res.json()
      if (c.signal.aborted) return
      if (!res.ok)
        throw Error(typeof value.detail === 'string' ? value.detail : '请核对原件、数值或工位版次')
      if (raw) {
        if (value.tool?.sha256 !== sha256 || !value.mesh || !value.fixed) throw Error('量测与原件不符')
        set({ file: raw, data: value })
      } else if (run) {
        if (
          value.report?.review?.preview !== result?.review.preview ||
          (board && value.report.proof?.choice !== current?.witness) ||
          !value.archive ||
          value.report.state !== 'conditional'
        )
          throw Error('报告未对应当前试案')
        deliver(value)
      } else if (analyzeOptions) {
        const { comparison: c, models } = value as Board
        if (
          c?.request.sha256 !== sha256 ||
          c.request.source !== source ||
          c.rules.reference !== ref ||
          !c.rows.some((row) => row.axis === ref) ||
          !c.rows.every((row) => models[row.axis]?.candidate && row.review.request.sha256 === sha256)
        )
          throw Error('比选与当前来件或参考方向不符')
        analyze(value)
        look(c.recommended ?? c.rules.reference)
        choose(true)
        const blocked = c.rows.find((row) => row.axis === ref)?.review.before.rail?.intervals[0]
        move(blocked ? (blocked.exit[0] + blocked.exit[1]) / 2 : 0)
      } else {
        if (value.review?.request?.sha256 !== sha256) throw Error('返回的试案与原件不符')
        show(value)
        const event = value.review.before.rail?.intervals[0]
        move(event ? (event.exit[0] + event.exit[1]) / 2 : 0)
      }
      top()
    } catch (e) {
      if (!c.signal.aborted)
        warn(e instanceof Error && !(e instanceof SyntaxError) ? e.message : '试配失败，请重试')
    } finally {
      if (task.current === c) {
        task.current = null
        wait('')
        confirm(false)
      }
    }
  }
  const h = data?.history
  const select = (v: boolean) => {
    confirm(false)
    choose(v)
  }
  const center = placement?.bore
  const keys = ['dx', 'dy', 'slide', 'spin'] as const
  const labels = { dx: '轴偏 X', dy: '轴偏 Y', slide: '肩距 mm', spin: '周向 °' }
  return (
    <div className="pr-shell at-shell pf-shell lc-shell rv-shell sd-shell dt-shell gd-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>临时导向销</b>
        <span className="pr-sub">工位 R{session.report.plan.basis.revision} · 紧固前试配</span>
        <div className="pr-actions">
          <button disabled={!!busy} onClick={back}>
            <ArrowLeft size={16} />
            返回定位
          </button>
        </div>
      </header>
      <div className="pr-body">
        {data ? (
          <GuideView
            base={session.initial.base}
            data={data}
            links={links}
            place={placement}
            active={active}
            change={change}
            warn={warn}
            result={result}
            after={after}
            travel={travel}
            move={move}
          />
        ) : (
          <Empty session={session} />
        )}
        <aside className="pr-panel" aria-label="导向销试配">
          <div className="pr-scroll" ref={panel}>
            <fieldset disabled={!!busy}>
              {!result && !conditions && (
                <>
                  <div className="pr-row">
                    <h2>{data ? '选基准定位' : '借用空孔导向'}</h2>
                    <small>1 / 3</small>
                  </div>
                  {!data && (
                    <>
                      <p>保留两处原孔。选一件矩形手柄直肩销，检查能否靠紧底面并从下方抽出。</p>
                      <p>只试配紧固前的临时状态。销必须在紧固和测量前撤走。</p>
                    </>
                  )}
                  {saved && (
                    <label className="rv-check">
                      <input
                        type="checkbox"
                        checked={changed}
                        onChange={(e) => {
                          reset()
                          replace(e.target.checked)
                          edit(e.target.checked ? fields() : fields(saved.request))
                          write(
                            begin(!e.target.checked && saved.last ? (saved.request as Study) : undefined)
                          )
                          compare(!!saved.last)
                        }}
                      />
                      按新销核对
                    </label>
                  )}
                  <input
                    type="file"
                    hidden
                    ref={file}
                    accept=".step,.stp"
                    aria-label="选择导向销 STEP"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      e.target.value = ''
                      if (f) void execute(f)
                    }}
                  />
                  <button className="rv-file" onClick={() => file.current?.click()}>
                    <FileUp size={16} />
                    {data ? '更换导向销' : '选择导向销 STEP'}
                  </button>
                  {!data && <p>毫米制单实体，最大 2 MiB。先点外圆和通孔，再补止靠与朝向。</p>}
                  {data && work && (
                    <>
                      <p className="dt-data">
                        {work.file.name} · Ø{data.tool.diameter} × {data.tool.depth} mm ·{' '}
                        {data.tool.sha256.slice(0, 10)}
                      </p>
                      {h && (
                        <div className="dt-history">
                          <h3>{reasons[h.state]}</h3>
                          {h.links ? (
                            <button className="pr-link" onClick={() => change(h.links!)}>
                              载入上次对应
                            </button>
                          ) : (
                            <p>旧约束未采用，需核对来件和图样。</p>
                          )}
                        </div>
                      )}
                      <div aria-live="polite" className="gd-dof">
                        <strong>
                          {placement?.issue
                            ? '方向或范围冲突'
                            : placement?.free === 0
                              ? '位姿已确定'
                              : placement
                                ? '还剩 ' + placement.free + ' 个自由度'
                                : '正在定位'}
                        </strong>
                        <p>
                          {placement?.issue
                            ? '本工位从下方插入，检查翻转与位姿。'
                            : !placement?.axis
                              ? '点选外圆和基座孔。下方仅为粗略试摆。'
                              : placement.slideFree && placement.spinFree
                                ? '仍可轴向滑动和绕轴转动。'
                                : placement.slideFree
                                  ? '仍可轴向滑动。'
                                  : placement.spinFree
                                    ? '仍可绕轴转动。'
                                    : '已限制轴向与周向。实际防转结构需另核。'}
                        </p>
                      </div>
                      <div className="gd-links">
                        <div>
                          <b>{links.dx || links.dy ? '偏轴' : '同轴'}</b>
                          <span>
                            {links.pin ? 'P' + links.pin : '销轴'} →{' '}
                            {links.bore ? 'B' + links.bore : '通孔'}
                          </span>
                        </div>
                        <div className="pr-options">
                          {data.fixed.bores.map((b) => (
                            <button
                              key={b.id}
                              aria-pressed={links.pin != null && links.bore === b.id}
                              onClick={() => change({ pin: data.tool.pin, bore: b.id })}
                            >
                              孔 B{b.id} · Y {b.y}
                            </button>
                          ))}
                        </div>
                        <div>
                          <b>止靠</b>
                          <span>
                            {links.shoulder ? 'P' + links.shoulder : '销肩'} →{' '}
                            {links.seat ? 'B' + links.seat : '底面'}
                          </span>
                        </div>
                        <button
                          className="pr-link"
                          onClick={() =>
                            change(
                              links.shoulder && links.seat
                                ? { shoulder: null, seat: null }
                                : { shoulder: data.tool.shoulder, seat: data.fixed.seat }
                            )
                          }
                        >
                          {links.shoulder && links.seat ? '解除止靠' : '销肩靠紧底面'}
                        </button>
                        <div>
                          <b>周向</b>
                          <span>
                            {links.side ? 'P' + links.side : '手柄端'} →{' '}
                            {links.clock ? 'B' + links.clock : '方向'}
                          </span>
                        </div>
                        <div className="pr-options">
                          {data.fixed.directions.map((d) => (
                            <button
                              key={d.id}
                              aria-pressed={links.side != null && links.clock === d.id}
                              disabled={!links.side && !longest(data)}
                              onClick={() => change({ side: links.side ?? longest(data), clock: d.id })}
                            >
                              {direction(d.n)}
                            </button>
                          ))}
                        </div>
                        <p>
                          {links.side
                            ? '所选端面沿总装方向。'
                            : longest(data)
                              ? '未选端面时按唯一长端定向。'
                              : '手柄有多个等长端，先选定一个端面。'}
                        </p>
                      </div>
                      <div className="pr-row">
                        <button className="pr-link" onClick={() => change({ flip: !links.flip })}>
                          {links.flip ? '恢复入口' : '翻转入口'}
                        </button>
                        <button
                          className="pr-link"
                          disabled={!undo.length}
                          onClick={() => {
                            change(undo[undo.length - 1], false)
                            save(undo.slice(0, -1))
                          }}
                        >
                          <Undo2 size={14} />
                          撤回上一步
                        </button>
                      </div>
                      <details>
                        <summary>粗调与轴偏</summary>
                        <div className="sd-grid">
                          {keys.map((k) => (
                            <label key={k}>
                              {labels[k]}
                              <input
                                type="number"
                                aria-label={labels[k]}
                                step="any"
                                value={links[k]}
                                disabled={
                                  (k === 'slide' && !placement?.slideFree) ||
                                  (k === 'spin' && !placement?.spinFree)
                                }
                                onChange={(e) => change({ [k]: Number(e.target.value) })}
                              />
                            </label>
                          ))}
                        </div>
                        <button className="pr-link" onClick={() => change(blank)}>
                          清空定位
                        </button>
                        {center && (
                          <p>
                            B{center.id}　Ø{center.diameter} · 总装 Y {center.y}
                          </p>
                        )}
                      </details>
                    </>
                  )}
                </>
              )}
              {conditions && !result && (
                <>
                  <div className="pr-row">
                    <h2>任务与依据</h2>
                    <small>2 / 3</small>
                  </div>
                  <p>
                    B{center?.id}　Ø{center?.diameter} / 销 Ø{data?.tool.diameter} · 当前按基座下方进出
                  </p>
                  <div className="pr-options op-mode">
                    <button
                      aria-pressed={!comparing}
                      onClick={() => {
                        compare(false)
                        update({ instruction: saved?.last ? inspectOnly : form.instruction })
                      }}
                    >
                      当前方向
                    </button>
                    <button
                      aria-pressed={comparing}
                      onClick={() => {
                        clear()
                        compare(true)
                      }}
                    >
                      让助手比选
                    </button>
                  </div>
                  {saved?.last && !changed && <p>上次选择 {saved.last}，重新核对后才可采用。</p>}
                  {practice && (
                    <button
                      className="pr-link"
                      onClick={() => update({ ...sample, edition: form.edition || sample.edition })}
                    >
                      填入练习条件
                    </button>
                  )}
                  <Conditions
                    value={form}
                    update={update}
                    options={
                      comparing ? (
                        <Options
                          value={draft}
                          edit={(d) => {
                            clear()
                            write(d)
                          }}
                          reference={ref}
                          practice={practice}
                        />
                      ) : undefined
                    }
                  />
                </>
              )}
              {board && current && (
                <OptionsResult
                  locked={!!done}
                  board={board}
                  current={current}
                  denied={denied}
                  switchTo={switchTo}
                />
              )}
              {!board && result && <Outcome value={result} after={after} choose={select} veto={veto} />}
              {done && (
                <div className="dt-history">
                  <h3>工位复验通过 · 试配副本</h3>
                  <p>
                    抽出扫掠核对 {Object.keys(done.report.proof.checks.sweep).length} 项，横梁核对{' '}
                    {Object.keys(done.report.proof.checks.beam).length} 项，
                    {done.report.proof.checks.grip
                      ? '工具 ' + Object.keys(done.report.proof.checks.grip).length + ' 项，'
                      : ''}
                    测线 {Object.keys(done.report.proof.channels).join('、')}。
                  </p>
                  <p>
                    导出 guide.step 使用总装坐标。重新接手用 reopen.json
                    与对应原销。紧固前必须移除临时销。
                  </p>
                  <small>报告 {done.report.receipt.slice(0, 14)}</small>
                </div>
              )}
            </fieldset>
          </div>
          <div className="pr-foot">
            {message && (
              <p role="alert" className="pr-warn">
                {message}
              </p>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle className="spin" size={16} />
                  {busy}
                </span>
                <button className="secondary" onClick={stop}>
                  停止等待
                </button>
              </div>
            ) : !conditions ? (
              <button
                className="primary"
                disabled={placement?.state !== 'located'}
                onClick={() => {
                  ready(true)
                  warn('')
                  top()
                }}
              >
                采用位置，填写任务
                <ArrowRight size={15} />
              </button>
            ) : !result ? (
              <>
                <label className="at-agree">
                  <input type="checkbox" checked={phase} onChange={(e) => grant(e.target.checked)} />
                  已获许可，紧固前 B{center?.id} 为空孔。仅临时试配。
                </label>
                <div className="pr-row">
                  <button
                    className="pr-link"
                    onClick={() => {
                      ready(false)
                      grant(false)
                      warn('')
                      top()
                    }}
                  >
                    回到定位
                  </button>
                  <button className="primary" onClick={() => void execute()}>
                    {comparing ? '比较导向方案' : '核对导向与抽出'}
                  </button>
                </div>
              </>
            ) : (
              <>
                <div className="pr-row">
                  <button
                    className="pr-link"
                    onClick={() => {
                      clear()
                      top()
                    }}
                  >
                    {board ? '修改比选条件' : '改条件或手调'}
                  </button>
                  {board && current && !done && (
                    <button className="pr-link" onClick={() => rejectCurrent(current.axis)}>
                      {denied.includes(current.axis) ? '恢复' : '否决'} {current.axis}
                    </button>
                  )}
                  {!board && !done && different && !veto && (
                    <button
                      className="pr-link"
                      onClick={() => {
                        select(false)
                        reject(true)
                      }}
                    >
                      否决试案
                    </button>
                  )}
                </div>
                {done ? (
                  <button
                    className="primary"
                    onClick={() => download({ ...done, state: 'conditional' }, 'guide')}
                  >
                    <Download size={15} />
                    下载导向包
                  </button>
                ) : (
                  <>
                    {eligible ? (
                      <label className="at-agree">
                        <input
                          type="checkbox"
                          checked={agree}
                          onChange={(e) => confirm(e.target.checked)}
                        />
                        确认
                        {current
                          ? current.axis + ' · 端距 ' + current.review.after.reach + ' mm'
                          : '当前试案'}
                        。紧固前移除导向销，受力与制造另核。
                      </label>
                    ) : (
                      <small>
                        {!after && different && !veto
                          ? '先切到试案核对。'
                          : '原工位保留。未授权或有未决项时不能出包。'}
                      </small>
                    )}
                    <button
                      className="primary"
                      disabled={!eligible || !agree}
                      onClick={() => void execute(undefined, true)}
                    >
                      <Check size={16} />
                      {board ? '复验所选方案' : '复验并生成导向包'}
                    </button>
                  </>
                )}
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
