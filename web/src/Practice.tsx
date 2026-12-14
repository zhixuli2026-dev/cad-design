import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Download,
  FileUp,
  LoaderCircle,
  LockKeyhole,
  RotateCcw,
  Square,
} from 'lucide-react'
import Performance from './Performance'
import Assessment from './Assessment'
import RecordBook from './RecordBook'
import { recordURL } from './recordStudy'
import type { Selection } from './stationReview'
import Attitude from './Attitude'
import PracticeView from './PracticeView'
import type { Focus } from './PracticeView'
import { angularBound, marginBound, api, choiceOf, download, recover } from './practiceData'
import type { Choice, Exercise, Mode, Plan, Report } from './practiceData'
import './practice.css'

const url = new URLSearchParams(location.search)
const wording = { read: '只检查', tool: '只换工具', light: '换工具并减料' }

function Brief({ data, look }: { data: Exercise; look: (v: Focus) => void }) {
  return (
    <>
      <div className="pr-brief">
        <h3>
          <LockKeyhole size={15} /> 锁定的设计条件
        </h3>
        <p>工位 A 测量 Ø32 轴外圆。两点同站，检测头与邻件 H 不动。保留中央 16 mm 支承带。</p>
        {data.rays.map((r) => (
          <button className="pr-path" key={r.code} onClick={() => look(r.code as Focus)}>
            <b>{r.code}</b>
            <span>{r.source.source}</span>
            {r.source.near}–{r.source.far} mm <ArrowRight size={14} />
          </button>
        ))}
        <p>基座下方净深 30 mm，工具至少留 0.5 mm。孔组转角上界 ≤ 1.5°，单边余隙 ≥ 0.02 mm。</p>
      </div>
      <details>
        <summary>任务来源与尺寸链</summary>
        <p>
          分工纪要 M12 将两点交给同一工位。P01 归 A，P02 可分配，本例随 P01。两束视线均沿总装
          −X。支承座、轴、检测头与 H 使用合成原件和给定位置。
        </p>
        <p>
          H12 与 F03 锁定贴面 X 34、底脚最小贴合 5、外界 X 40。K1–K3 与 M1 的尺寸链给出贴合{' '}
          {data.values.width.toFixed(2)}，座旁净距 {data.values.gap.toFixed(2)}，最大 X{' '}
          {data.values.outside.toFixed(2)} mm。
        </p>
        <p>
          纪要 S2 允许下装、两件开孔和加宽至 28。孔组 P6 的径向偏差为 0.02。装配 A6
          锁定净深。短工具是新增的同径包络假设，需授权试算。
        </p>
        <p>合成任务 · {data.source.slice(0, 12)} · 仅供设计练习</p>
      </details>
    </>
  )
}

function Review({
  report,
  expected,
  look,
}: {
  report: Report
  expected?: string
  look: (v: Focus) => void
}) {
  const { proof, chain } = report
  const verdict =
    report.state === 'pass'
      ? '本次限定核查通过'
      : report.state === 'review'
        ? '仍需复核，暂不导出'
        : '装入受阻，暂不导出'
  return (
    <div className="pr-proof" aria-live="polite">
      <h3 className={report.state === 'pass' ? 'pr-good' : 'pr-warn'}>
        {expected ? '原包复算一致 · ' : ''}
        {verdict}
      </h3>
      <p>
        孔距 {report.choice.pitch}，工具 {report.choice.driver} mm。
        {proof.positions.every((p) => p.floor.volume === 0)
          ? '两处扫掠到下界的最小距离为 ' +
            Math.min(...proof.positions.map((p) => p.floor.exactGap)).toFixed(2) +
            ' mm。'
          : '两处工具包络均与底部边界相交。'}
        安装件实体减量 {report.saved.toFixed(2)} mm³。
        {report.state === 'pass' && '两测点在给定位置下均满足量程要求。'}
      </p>
      <details>
        <summary>查看实体与测量证据</summary>
        <p>
          核查了尺寸链 {Object.keys(chain.certificates).length} 项和连接{' '}
          {Object.keys(proof.certificates).length} 项边界。贴合面积 {proof.contact.toFixed(2)}{' '}
          mm²，中央保留 {proof.protected.toFixed(2)} mm²。
        </p>
        {chain.cases[0].rays.map(({ code }) => {
          const rays = chain.cases.flatMap((c) => c.rays).filter((t) => t.code === code)
          return (
            <button key={code} className="pr-path" onClick={() => look(code as Focus)}>
              {code} <span>四工况量程余量</span> ≥ {marginBound(rays)} mm <ArrowRight size={14} />
            </button>
          )
        })}
        <p>
          回执 {report.receipt.slice(0, 12)} · 两道通道沿用锁定的总装位置。转角引起的实际测量误差待核。
        </p>
      </details>
    </div>
  )
}

function Compare({
  plan,
  choice,
  select,
  busy,
}: {
  plan: Plan
  choice: Choice
  select: (r: Choice) => void
  busy: boolean
}) {
  const best = plan.suggested!
  const compact = plan.mode === 'light'
  return (
    <>
      <div className="pr-change">
        <h3>
          建议用 {best.driver} mm 短工具{compact ? '，孔距 ' + best.pitch + ' mm' : ''}
        </h3>
        <p>
          {compact
            ? '21 和 20 mm 同样减料，21 mm 的转角余量更大。再缩至 19 mm 就无法证明满足转角限值。'
            : '保留原孔组与板宽，只比较两种 Ø5 工具的轴向占用。'}
          短工具最少留 1 mm。
        </p>
        <div className="pr-options pr-length">
          {[16, 13].map((n) => (
            <button
              key={n}
              disabled={busy}
              aria-pressed={choice.driver === n}
              onClick={() => select(choiceOf(plan.rows, choice.pitch, n))}
            >
              {n === 16 ? '原工具' : '短工具'} · {n} mm
            </button>
          ))}
        </div>
        {compact && (
          <div className="pr-matrix" role="group" aria-label="手调孔距">
            <div>
              <span>孔距</span>
              <span>板宽</span>
              <span>减料 mm³</span>
              <span>转角上界</span>
            </div>
            {plan.rows
              .filter((r) => r.driver === choice.driver)
              .map((r) => (
                <button
                  disabled={busy}
                  key={r.pitch}
                  aria-label={'孔距 ' + r.pitch + ' mm'}
                  aria-pressed={r.pitch === choice.pitch}
                  onClick={() => select(r)}
                >
                  <span>
                    {r.pitch === choice.pitch && <Check size={13} />}
                    {r.pitch}
                  </span>
                  <span>{r.span}</span>
                  <span>{r.saved.toFixed(2)}</span>
                  <span className={r.play > 1.5 ? 'pr-warn' : ''}>{angularBound(r.play)}°</span>
                </button>
              ))}
          </div>
        )}
        <div className="pr-row">
          <span>单边余隙 {choice.fit.toFixed(3)} mm</span>
          <button
            className="pr-link"
            onClick={() => select(best)}
            disabled={busy || (choice.driver === best.driver && choice.pitch === best.pitch)}
          >
            恢复建议
          </button>
        </div>
        {choice.misses.includes('turn') && (
          <p className="pr-warn">上界超过 1.5°，尚不能判定实际转角超差。</p>
        )}
        {choice.misses.includes('depth') && (
          <p className="pr-warn">原工具仍会碰底，核查后也不能导出。</p>
        )}
      </div>
    </>
  )
}

function Waiting({ text }: { text: string }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const started = performance.now()
    const timer = window.setInterval(
      () => setSeconds(Math.floor((performance.now() - started) / 1000)),
      1000
    )
    return () => window.clearInterval(timer)
  }, [])
  return (
    <span role="status">
      <LoaderCircle size={16} className="spin" /> {text}
      {seconds > 0 ? ' · ' + seconds + ' 秒' : ''}
    </span>
  )
}

export default function Practice({ brand }: { brand: ReactNode }) {
  return url.has('records') ? <RecordBook brand={brand} /> : <ExerciseStage brand={brand} />
}
function ExerciseStage({ brand }: { brand: ReactNode }) {
  const [data, setData] = useState<Exercise>()
  const [text, write] = useState('')
  const [plan, setPlan] = useState<Plan>()
  const [choice, setChoice] = useState<Choice>()
  const [report, setReport] = useState<Report>()
  const [expected, expect] = useState<string>()
  const [performance, startPerformance] = useState<{ parent: object; text: string; pitch: number }>()
  const [held, openHeld] = useState(false)
  const [fromBoard, setFromBoard] = useState(false)
  const [review, openReview] = useState(url.has('review'))
  const [selection, remember] = useState<Selection>({ pitch: 22, microns: 30 })
  const [old, setOld] = useState(true)
  const [focus, look] = useState<Focus>('总装')
  const [busy, work] = useState('')
  const [warning, warn] = useState('')
  const [note, tell] = useState('')
  const active = useRef<AbortController | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const task = (run: string, action: (signal: AbortSignal) => Promise<void>) => {
    active.current?.abort()
    const ctrl = new AbortController()
    active.current = ctrl
    work(run)
    warn('')
    tell('')
    action(ctrl.signal)
      .catch((e) => {
        if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '未完成，请重试')
      })
      .finally(() => {
        if (active.current === ctrl) {
          active.current = null
          work('')
        }
      })
  }
  const start = () =>
    task('正在读取练习原件', async (signal) => {
      const d = await api<Exercise>('', signal)
      if (!signal.aborted) {
        setData(d)
        write('双测点不动，检查装入，' + d.intents.light)
      }
    })
  useEffect(() => {
    document.title = '双测点装入练习 · CAD Design'
    start()
    return () => active.current?.abort()
  }, [])
  function cancel() {
    active.current?.abort()
    active.current = null
    work('')
    tell('已停止等待，不接收旧结果。后台核查可能仍在运行。')
  }
  function select(next?: Choice) {
    if (next && choice && next.pitch === choice.pitch && next.driver === choice.driver) {
      setOld(false)
      return
    }
    setReport(undefined)
    setFromBoard(false)
    expect(undefined)
    setChoice(next)
    setOld(!next)
    warn('')
    tell('')
  }
  function edit(value: string) {
    select()
    setPlan(undefined)
    write(value)
  }
  function comparePerformance(original: string) {
    if (!data) return
    task('正在核对原孔距与工具', async (signal) => {
      const instruction = plan ? text : data.intents.tool
      const p = plan ?? (await api<Plan>('/plan', signal, { source: data.source, instruction }))
      const chosen = choice ?? p.suggested
      if (!chosen || chosen.misses.length) throw Error('请先选用可装入的方案')
      if (!signal.aborted)
        startPerformance({
          text: original,
          pitch: chosen.pitch,
          parent: {
            source: data.source,
            instruction,
            preview: p.preview,
            pitch: chosen.pitch,
            driver: chosen.driver,
            confirmed: false,
          },
        })
    })
  }
  function analyze(input?: File) {
    if (!data) return
    if (!input && /量程|余量|为什么/.test(text)) return comparePerformance(text)
    select()
    setPlan(undefined)
    task(input ? '正在比对本机摘要' : '正在分析委托', async (signal) => {
      const saved = input ? await recover(input, data.source) : undefined
      if (signal.aborted) return
      const instruction = saved ? data.intents[saved.mode] : text
      const p = await api<Plan>('/plan', signal, { source: data.source, instruction })
      if (signal.aborted) return
      if (saved) {
        const row = choiceOf(p.rows, saved.pitch, saved.driver)
        write(instruction)
        select(row)
        expect(saved.expected)
      } else {
        setChoice(p.suggested ?? undefined)
        setOld(true)
      }
      setPlan(p)
      look('装入过程')
      panel.current?.scrollTo(0, 0)
    })
  }
  function verify() {
    if (!plan || !choice || !data) return
    setReport(undefined)
    setOld(false)
    task('正在重建并核查几何', async (signal) => {
      const result = await api<Report>('/check', signal, {
        source: data.source,
        instruction: text,
        preview: plan.preview,
        pitch: choice.pitch,
        driver: choice.driver,
        confirmed: true,
        expected,
      })
      if (signal.aborted) return
      setReport(result)
      setOld(false)
      panel.current?.scrollTo(0, 0)
    })
  }
  function save() {
    if (old || !report || !plan || !choice || !data) return
    tell(
      download(report, {
        source: data.source,
        mode: plan.mode,
        pitch: choice.pitch,
        driver: choice.driver,
        expected: report.receipt,
      })
    )
  }
  function exit() {
    if (url.has('entry') && history.length === 1) window.close()
    else location.assign('/' + (url.has('cpu') ? '?cpu' : '') + location.hash)
  }
  if (review && data) {
    const supported = choice?.driver === 13 && (choice.pitch === 21 || choice.pitch === 22)
    return (
      <Assessment
        brand={brand}
        data={data}
        back={() => openReview(false)}
        checked={supported && !old ? report : undefined}
        other={
          choice && !supported
            ? '练习选中孔距 ' +
              choice.pitch +
              '、工具 ' +
              choice.driver +
              ' mm，超出本次对照范围。以下另看 13 mm 工具。'
            : undefined
        }
        initial={{
          ...selection,
          pitch: supported && choice?.pitch === 21 ? 21 : supported ? 22 : selection.pitch,
        }}
        enter={(next, pick) => {
          remember(pick)
          setFromBoard(true)
          setReport(undefined)
          expect(undefined)
          setPlan(next)
          setChoice(choiceOf(next.rows, pick.pitch, 13))
          write(data.intents.light)
          look('装入过程')
          setOld(false)
          warn('')
          tell('')
          openReview(false)
        }}
      />
    )
  }
  if (performance && data)
    return (
      <Performance
        brand={brand}
        practice
        early
        initial={{ ...data.meshes, ...data.shapes[performance.pitch] }}
        parent={performance.parent}
        text={performance.text}
        point={focus.startsWith('P') ? focus : ''}
        pitch={performance.pitch}
        codes={data.rays.map((v) => v.code)}
        back={() => startPerformance(undefined)}
      />
    )
  if (held && data && plan && choice && report?.state === 'pass' && !old)
    return (
      <Attitude
        brand={brand}
        practice
        compare={plan.mode === 'light'}
        initial={{ ...data.meshes, ...report.meshes }}
        pitch={choice.pitch}
        axis={choice.axis}
        play={choice.play}
        mount={data.mount}
        codes={data.rays.map((r) => r.code)}
        parent={{
          source: data.source,
          instruction: text,
          preview: plan.preview,
          pitch: choice.pitch,
          driver: choice.driver,
          confirmed: true,
          expected: report.receipt,
        }}
        back={() => openHeld(false)}
      />
    )
  return (
    <div className="pr-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>设计练习</b>
        <span className="pr-sub">M12 · 合成工位，独立于项目</span>
        <div className="pr-actions">
          <a className="rs-open" href={recordURL()} target="_blank" rel="noreferrer">
            工位方案
          </a>
          <button disabled={!data || !!busy} className="sr-entry" onClick={() => openReview(true)}>
            整站评审
          </button>
          <input
            aria-label="选择原练习包"
            type="file"
            accept=".zip"
            hidden
            ref={file}
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) analyze(f)
            }}
          />
          <button
            disabled={!data || !!busy}
            onClick={() => file.current?.click()}
            title="同一浏览器、同一网址最近下载的练习 ZIP，文件留在本机"
          >
            <FileUp size={16} />
            重开练习
          </button>
          <button onClick={exit}>
            <ArrowLeft size={16} />
            返回工程
          </button>
        </div>
      </header>
      {data ? (
        <div className="pr-body">
          <PracticeView
            data={data}
            choice={choice}
            report={report}
            focus={focus}
            showOld={old}
            setOld={setOld}
            look={look}
          />
          <aside className="pr-panel" aria-label="委托与核查">
            <div className="pr-scroll" ref={panel}>
              <div className="pr-row">
                <h2>双测点工位的装入复核</h2>
                {plan && (
                  <button className="pr-link" disabled={!!busy} onClick={() => edit(text)}>
                    <RotateCcw size={13} />
                    改委托
                  </button>
                )}
              </div>
              {!plan ? (
                <>
                  <p>底脚贴合已满足要求。请在不移动检测头的前提下，检查两颗紧固件能否从下方装入。</p>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault()
                      analyze()
                    }}
                  >
                    <label htmlFor="pr-in">设计委托</label>
                    <textarea
                      id="pr-in"
                      value={text}
                      rows={3}
                      maxLength={90}
                      disabled={!!busy}
                      onChange={(e) => edit(e.target.value)}
                      onKeyDown={(e) => {
                        if (
                          e.key === 'Enter' &&
                          !e.nativeEvent.isComposing &&
                          !e.shiftKey &&
                          text.trim()
                        ) {
                          e.preventDefault()
                          analyze()
                        }
                      }}
                    />
                    <div className="pr-samples">
                      {(Object.keys(data.intents) as Mode[]).map((k) => (
                        <button
                          key={k}
                          type="button"
                          disabled={!!busy}
                          onClick={() => edit(data.intents[k])}
                        >
                          {wording[k]}
                        </button>
                      ))}
                    </div>
                    <button className="primary" disabled={!text.trim() || !!busy}>
                      分析委托
                      <ArrowRight size={16} />
                    </button>
                    <small>本地规则识别装入与量程委托。分析不会改件。</small>
                  </form>
                </>
              ) : (
                <>
                  <p className="pr-intent">保留双测点与 30 mm 净深 · {wording[plan.mode]}</p>
                  {expected && !report && (
                    <p className="pr-good">
                      本机摘要匹配。请确认以孔距 {choice?.pitch}、工具 {choice?.driver} mm
                      重新计算，原包内容不会上传。
                    </p>
                  )}
                  {report ? (
                    <Review report={report} expected={expected} look={look} />
                  ) : (
                    <div className="pr-cause">
                      <h3>原案贴合足够，装入起点差 2 mm</h3>
                      <p>
                        最小贴合 {data.values.width.toFixed(2)} mm，达到 5 mm 要求。导入和紧固件共占 16
                        mm，原工具再占 16 mm。到位后虽有 12 mm，起点已经碰底。
                      </p>
                      <button
                        className="pr-link"
                        onClick={() => {
                          look('装入过程')
                          setOld(true)
                        }}
                      >
                        查看原案装入过程 <ArrowRight size={14} />
                      </button>
                    </div>
                  )}
                  {choice ? (
                    <Compare plan={plan} choice={choice} busy={!!busy} select={select} />
                  ) : (
                    <p>本次只查原案，未获准试改。若允许更换工具，请先改委托。</p>
                  )}
                </>
              )}
              {(!plan || (!report && !expected && choice && !choice.misses.length)) && (
                <div className="pr-change pr-row">
                  <h3>装好后还够量程吗</h3>
                  <button
                    className="pr-link"
                    disabled={!!busy}
                    onClick={() =>
                      comparePerformance(!plan && /量程|余量|为什么/.test(text) ? text : '')
                    }
                  >
                    按性能选方案 <ArrowRight size={15} />
                  </button>
                </div>
              )}
              <Brief data={data} look={look} />
            </div>
            {(!!busy || warning || note || choice) && (
              <div className="pr-foot">
                {fromBoard && (
                  <p className={selection.microns === 32 ? 'pr-warn' : undefined}>
                    {selection.microns === 32 ? '评审中 Ø32 轴高仍超限。' : '来自整站评审。'}此处只核 Ø32
                    原几何，不复验截面偏差。
                  </p>
                )}
                {warning && (
                  <p className="pr-warn" role="alert">
                    {warning}
                  </p>
                )}
                {note && <p role="status">{note}</p>}
                {choice && (
                  <small>
                    只核查合成几何。工具可得性、扭矩、螺纹、强度、加工及测量误差待核，不可发图生产。
                  </small>
                )}
                {busy ? (
                  <div className="pr-row">
                    <Waiting text={busy} />
                    <button className="secondary" onClick={cancel}>
                      <Square size={13} />
                      停止等待
                    </button>
                  </div>
                ) : report?.state === 'pass' ? (
                  old ? (
                    <button className="secondary" onClick={() => setOld(false)}>
                      回到实算模型再下载
                    </button>
                  ) : (
                    <>
                      <button className="secondary" onClick={() => openHeld(true)}>
                        核查测量姿态 <ArrowRight size={16} />
                      </button>
                      <button className="primary" onClick={save}>
                        <Download size={16} />
                        下载原生件和 STEP
                      </button>
                    </>
                  )
                ) : choice && !report ? (
                  <button className="primary" onClick={verify}>
                    {expected ? '确认复算原包' : '确认重建并核查'} · 孔距 {choice.pitch}，工具{' '}
                    {choice.driver} mm
                  </button>
                ) : null}
              </div>
            )}
          </aside>
        </div>
      ) : (
        <div className="launch">
          {warning ? (
            <>
              <p role="alert">{warning}</p>
              <button className="secondary" onClick={start}>
                重新读取
              </button>
            </>
          ) : (
            busy
          )}
        </div>
      )}
    </div>
  )
}
