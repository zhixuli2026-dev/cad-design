import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Download, FileUp, Undo2 } from 'lucide-react'
import { api, type Exercise } from './practiceData'
import type { Result } from './windowStudy'
import {
  samples,
  initialRequest,
  readShaft,
  matchesLand,
  headline,
  firstLabel,
  downloadReading,
  type Shaft,
  type Study,
  type Output,
  type LocationRequest,
  type Sample,
} from './shaftStudy'
import FenceStage from './FenceStage'
import ShaftScene from './ShaftScene'
import './shaft.css'

const n = (x: number) => Number(x.toFixed(6))
const span = (pair: number[]) => pair.map(n).join(' 至 ')
const contacts = {
  interference: '台肩干涉',
  edge: '台肩贴边',
  unsupported: 'Y 0 缺支承',
  floating: '未落座',
  seated: 'Y 0 落座',
}
const obstruction = {
  screen: 'P02 的挡片未移除',
  range: '原规格的距离极限不在当前量程内',
  height: '交线偏差导致轴高超限',
}
const reasons = {
  select: '在模型上点外圆，或在上方指定目标。同径的两段分开判断。',
  short: '两测点相距 2 mm，两端各留 0.5 mm，目标段至少需要 3 mm。',
  diameter: '目标段与支承直径不同。请核对图样与支承。',
  travel: '两测点可落入，但工件中点将超出演练行程。',
  support: '台肩避让和测量段的可调范围没有交集。',
  edge: '仅有临界位置，没有可用的调整宽度。',
  possible: '',
}

function Findings({
  shaft,
  study: t,
  index,
  choose,
}: {
  shaft: Shaft
  study: Study
  index: number
  choose: (i: number) => void
}) {
  const r = t.rays[index],
    p = shaft.part,
    w = t.window
  const lab = t.request
  return (
    <>
      <h2>{headline(t)}</h2>
      <p>
        {!t.target ? (
          reasons.select
        ) : (
          <>
            {t.target.name} · Ø{n(t.target.diameter)} 的总装 Y 范围为{' '}
            {span([t.target.low + lab.offset, t.target.high + lab.offset])} mm。按两端各留 {t.reserve} mm
            试算。
          </>
        )}
      </p>
      <div className="co-table sh-table">
        <div>
          <span>测线</span>
          <span>首个命中</span>
          <span>距目标边</span>
          <span>测距 / mm</span>
          <span>量程</span>
        </div>
        {t.rays.map((hit, i) => (
          <button key={hit.code} aria-pressed={i === index} onClick={() => choose(i)}>
            <b>{hit.code}</b>
            <span>{firstLabel(hit)}</span>
            <span
              className={hit.hit === 'target' ? 'sr-good' : hit.hit === 'unassigned' ? '' : 'sr-problem'}
            >
              {hit.edgeMargin === null ? '—' : (hit.edgeMargin > 0 ? '+' : '') + n(hit.edgeMargin)}
            </span>
            <span className={hit.range?.state === 'outside' ? 'sr-problem' : ''}>
              {hit.length?.toFixed(3) ?? '—'}
            </span>
            <span className={hit.range && hit.range.state !== 'inside' ? 'sr-problem' : ''}>
              {hit.range ? { inside: '范围内', edge: '临界', outside: '超出' }[hit.range.state] : '—'}
            </span>
          </button>
        ))}
      </div>
      <p className="co-note">
        {r.code} 沿 −X，量程 {r.trial.map(n).join('–')} mm。
        {r.point && <>首点 ({r.point.map(n).join(', ')})。</>}
        {r.range &&
          (r.range.state === 'inside'
            ? '距离在量程内。'
            : r.range.state === 'edge'
              ? '量程临界。'
              : '距离超出量程。')}
        {r.hit === 'other'
          ? r.diameter === t.target?.diameter
            ? '直径相同，但实际命中另一段。'
            : '落在另一段，不能替代目标面。'
          : r.hit === 'screen'
            ? '挡片先于工件。'
            : r.hit === 'edge'
              ? '端部或台阶交线不能归入外圆。'
              : r.hit === 'miss'
                ? '此处无工件。'
                : r.hit === 'reserve'
                  ? '不足演练边距。'
                  : ''}
        {r.edgeMargin !== null && ' 边距为测线 Y 到目标段最近边界的有符号距离，负值在段外。'}
      </p>
      <h3>轴向定位窗口</h3>
      {w.interval ? (
        <p>
          在演练行程内，工件中点 Y 可取 <strong>{span(w.interval)} mm</strong>。
          {w.datumRange && t.datum ? (
            <>
              对应 {t.datum.name} 端面 Y {span(w.datumRange)} mm。
            </>
          ) : (
            '未选端面，Y 向仍自由。'
          )}
        </p>
      ) : w.reason !== 'select' ? (
        <p className="sr-problem">{reasons[w.reason]}</p>
      ) : null}
      <p className="co-note">
        {contacts[t.support.state]}。
        {t.support.contacts.map((a) => a.name + ' 接触 Y ' + span(a.span) + '。').join(' ')}
        {t.support.intersections.map((a) => a.name + ' 侵入 Y ' + span(a.span) + '。').join(' ')}
        {t.support.state !== 'seated' && '当前姿态仅用于查错。'}
        {t.window.interval && !t.inside && t.support.state === 'seated' && '当前姿态在窗口外。'}
      </p>
      {t.blockers.length > 0 && (
        <p className="sr-problem">
          {t.blockers.map((k) => obstruction[k]).join('，')}。沿 Y 调节不能消除该问题。
        </p>
      )}
      <details>
        <summary>坐标、支承与校核范围</summary>
        <p>
          STEP · {shaft.sha256.slice(0, 12)} · 长 {n(p.length)} mm。局部 +{p.axis} 对齐总装
          +Y，包围盒中心 ({p.center.map(n).join(', ')}) 映到 ({t.placement.center.map(n).join(', ')}
          )。绕轴仍自由。
        </p>
        <p>
          孔距 {lab.pitch} mm，交线偏差 ±{lab.microns} μm。支承 Y −14 至 14，较粗台肩假设至少退开 0.5
          mm。P01、P02 固定在 Y 0、2。假设中点行程 ±8 mm。
        </p>
        <p>
          选择端面仅定义试算坐标，未配置实体挡止。支承接触按名义外圆，不含变形、装入路径与稳定性。量程极限沿用换型工况，轴高余量{' '}
          {(1000 * t.conditionalEnvelope.height).toFixed(3)} μm。公差、标定和实际测量带待确认。
        </p>
      </details>
    </>
  )
}

function Move({ t, run }: { t: Study; run: (patch: Partial<LocationRequest>) => void }) {
  const here = t.placement.datumY ?? t.request.offset
  const [draft, write] = useState(String(n(here)))
  const offset = n(+draft - (t.datum?.at ?? 0))
  const valid = /^-?\d+(?:\.\d{1,6})?$/.test(draft) && Math.abs(offset) <= 8
  return (
    <div className="sr-foot co-adjust sh-move">
      <div className="pr-row">
        <b>
          {t.datum ? t.datum.name + ' 端面' : '工件中点'} Y · {n(here)} mm
        </b>
        <button disabled={t.request.offset === 0} onClick={() => run({ offset: 0 })}>
          <Undo2 size={14} />
          撤销定位
        </button>
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (valid) run({ offset })
        }}
      >
        <label>
          试定位 Y{' '}
          <input
            aria-label="试定位 Y"
            value={draft}
            maxLength={12}
            onChange={(e) => write(e.target.value.trim())}
          />{' '}
          mm
        </label>
        <button className="primary" disabled={!valid || offset === t.request.offset}>
          试算位置
        </button>
      </form>
      {!valid && (
        <p role="alert" className="sr-problem">
          请输入 {span(t.travel.map((x) => x + (t.datum?.at ?? 0)))} mm 内的坐标，最多六位小数。
        </p>
      )}
      {t.suggested !== null ? (
        <button className="sh-try" onClick={() => run({ offset: t.suggested! })}>
          试用窗口中点 · 工件 Y {n(t.suggested)} mm
        </button>
      ) : (
        <small>
          {t.inside ? '当前位置在几何窗口内。' : '中点行程假设为 ±8 mm。'}仅试算，未变更工位。
        </small>
      )}
    </div>
  )
}

type Entry = Sample | 'file'
export default function ShaftStage({
  brand,
  data,
  result,
  back,
}: {
  brand: ReactNode
  data: Exercise
  result: Result
  back: () => void
}) {
  const c = result.trial.conditions
  const [fence, showFence] = useState(false)
  const [sample, select] = useState<Entry>('groove')
  const [loaded, set] = useState<{ shaft: Shaft; output: Output }>()
  const [error, warn] = useState('')
  const [notice, tell] = useState('')
  const [busy, wait] = useState(true)
  const [index, focus] = useState(1)
  const active = useRef<AbortController | null>(null)
  const upload = useRef<HTMLInputElement>(null)
  const answer = useRef<HTMLDivElement>(null)
  const sampleUrl = (label: Sample) => '/api/practice/shaft/sample/' + c.diameter + '/' + label
  function choose(i: number) {
    focus(i)
    answer.current?.scrollTo(0, 0)
  }
  async function submit(
    work: (signal: AbortSignal) => Promise<{ shaft: Shaft; request: LocationRequest }>,
    message = ''
  ) {
    active.current?.abort()
    const ctrl = new AbortController()
    active.current = ctrl
    wait(true)
    warn('')
    tell('')
    try {
      const { shaft, request } = await work(ctrl.signal)
      if (ctrl.signal.aborted) return
      const output = await api<Output>('/shaft/solve', ctrl.signal, request)
      if (ctrl.signal.aborted) return
      if (!matchesLand(output, request)) throw Error('试算依据有变，请重新读取来件。')
      set({ shaft, output })
      tell(message)
      answer.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctrl.signal.aborted) {
        set(undefined)
        warn(e instanceof Error ? e.message : '无法核对当前来件。')
      }
    } finally {
      if (active.current === ctrl) wait(false)
    }
  }
  function open(label: Entry, file?: File, example = false) {
    showFence(example)
    select(label)
    set(undefined)
    focus(1)
    void submit(
      async (signal) => {
        let raw: Blob
        if (label === 'file') {
          if (!file) throw Error('请选择 STEP 文件。')
          raw = file
        } else {
          const result = await fetch(sampleUrl(label), { signal })
          if (!result.ok) throw Error('未取得样件。')
          raw = await result.blob()
        }
        const shaft = await readShaft(raw, c, signal)
        const request = initialRequest(shaft, c)
        if (example && label === 'groove') {
          request.target = shaft.part.lands[0].key
          request.datumKey = shaft.part.planes[0].key
        }
        return { shaft, request }
      },
      loaded || error ? '来件已重读，旧定位失效。请重新指定目标和端面。' : ''
    )
  }
  useEffect(() => {
    open('groove', undefined, new URLSearchParams(location.search).has('fence'))
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [c])
  const t = loaded?.output.study
  function run(patch: Partial<LocationRequest>) {
    if (!loaded || busy) return
    void submit(async () => ({
      shaft: loaded.shaft,
      request: { ...loaded.output.study.request, ...patch },
    }))
  }
  function point(id: number) {
    if (!loaded || busy) return
    const { lands, planes } = loaded.shaft.part
    const land = lands.find((s) => s.face === id)
    if (land) return run({ target: land.key })
    const end = planes.find((s) => s.face === id)
    if (end && end.side !== 'shoulder') return run({ datumKey: end.key })
    tell('点到台肩了。定位请选择最左或最右端面，旧选择保留。')
  }
  if (fence && loaded && t?.target)
    return (
      <FenceStage
        brand={brand}
        data={data}
        result={result}
        parent={loaded.output}
        back={() => showFence(false)}
      />
    )
  return (
    <div className="pr-shell sr-shell co-shell sh-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>轴段定位</b>
        <span className="pr-sub">M12 · Ø{c.diameter} · 头与基座固定</span>
        <div className="pr-actions">
          <button
            className="sh-entry"
            disabled={!t?.target || busy}
            title={t?.target ? '比较两端方案' : '请先选定外圆'}
            onClick={() => showFence(true)}
          >
            设计止挡
          </button>
          <button disabled={!loaded || busy} onClick={() => loaded && downloadReading(loaded.output)}>
            <Download size={16} />
            导出试算
          </button>
          <button onClick={back}>
            <ArrowLeft size={16} />
            返回换型
          </button>
        </div>
      </header>
      <input
        ref={upload}
        type="file"
        hidden
        accept=".step,.stp"
        aria-label="选择阶梯轴 STEP"
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) open('file', f)
        }}
      />
      {error ? (
        <div className="launch">
          <p role="alert">{error} 旧选择和定位已清空。</p>
          <button className="secondary" onClick={() => upload.current?.click()}>
            重选 STEP
          </button>
          <button className="secondary" onClick={() => open(sample === 'file' ? 'groove' : sample)}>
            重新读取样件
          </button>
        </div>
      ) : loaded && t ? (
        <div className="pr-body" aria-busy={busy} inert={busy}>
          {busy && (
            <div className="co-wait" role="status">
              正在复算，图中为上次结果
            </div>
          )}
          <ShaftScene
            data={data}
            result={result}
            shaft={loaded.shaft}
            study={t}
            index={index}
            select={point}
            choose={choose}
          />
          <aside className="sr-panel" aria-label="轴向定位分析">
            <div className="sr-controls">
              <div className="pr-row">
                <label>
                  来件
                  <select
                    aria-label="来件"
                    value={sample}
                    onChange={(e) => open(e.target.value as Sample)}
                  >
                    {sample === 'file' && (
                      <option value="file" disabled>
                        自选 STEP
                      </option>
                    )}
                    {Object.entries(samples).map(([id, v]) => (
                      <option key={id} value={id}>
                        {v} · Ø{c.diameter}
                      </option>
                    ))}
                  </select>
                </label>
                {sample !== 'file' && (
                  <a download href={sampleUrl(sample)}>
                    下载样件
                  </a>
                )}
                <button onClick={() => upload.current?.click()}>
                  <FileUp size={15} />
                  读取 STEP
                </button>
              </div>
              <div className="pr-row">
                <label>
                  目标
                  <select
                    aria-label="目标外圆"
                    value={t.target?.key ?? ''}
                    onChange={(e) => run({ target: e.target.value || null })}
                  >
                    <option value="">点选外圆</option>
                    {loaded.shaft.part.lands.map((s) => (
                      <option key={s.key} value={s.key}>
                        {s.name} · Ø{n(s.diameter)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  基准
                  <select
                    aria-label="轴向基准"
                    value={t.datum?.key ?? ''}
                    onChange={(e) => run({ datumKey: e.target.value || null })}
                  >
                    <option value="">Y 向自由</option>
                    {loaded.shaft.part.planes
                      .filter((s) => s.side !== 'shoulder')
                      .map((s) => (
                        <option key={s.key} value={s.key}>
                          {s.name} · {s.side === 'left' ? '−' : '+'}Y 端面
                        </option>
                      ))}
                  </select>
                </label>
              </div>
            </div>
            <div ref={answer} className="sr-answer" aria-live="polite">
              {notice && (
                <p role="status" className="sr-impact">
                  {notice}
                </p>
              )}
              <Findings shaft={loaded.shaft} study={t} index={index} choose={choose} />
            </div>
            <Move key={t.request.offset + '-' + t.datum?.key} t={t} run={run} />
          </aside>
        </div>
      ) : (
        <div className="launch" role="status">
          核对 STEP 的单位、外圆和端面…
        </div>
      )}
    </div>
  )
}
