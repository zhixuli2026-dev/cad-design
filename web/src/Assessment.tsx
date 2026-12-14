import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, FileUp, Search, LoaderCircle } from 'lucide-react'
import { api } from './practiceData'
import type { Exercise, Report, Plan } from './practiceData'
import PracticeView from './PracticeView'
import type { Focus } from './PracticeView'
import { Answer } from './AssessmentAnswer'
import { components, identify, interpret, responsibility, sameCheck, saveTicket } from './stationReview'
import type { Board, Component, Diameter, Selection, Topic, Pitch } from './stationReview'
import './assessment.css'
import { shaftQuestion } from './shaftStudy'
import Changeover from './Changeover'
import { asksChangeover } from './windowStudy'

const modes: Record<Focus, Topic> = {
  总装: 'all',
  孔组: 'holes',
  装入过程: 'access',
  P01: 'measure',
  P02: 'measure',
}
const views: Record<Topic, Focus> = {
  all: '总装',
  support: '总装',
  holes: '孔组',
  access: '装入过程',
  measure: 'P01',
  open: '总装',
}
const presets: Record<Topic, string> = {
  all: '两种规格都能检测吗？',
  holes: '固定孔距改了要重查什么？',
  access: '短工具能装入吗？',
  measure: 'P02 量程够吗？',
  support: '支承座怎么选？',
  open: '材料和工艺定了吗？',
}

export default function Assessment({
  brand,
  data,
  back,
  initial,
  checked,
  other,
  enter,
}: {
  brand: ReactNode
  data: Exercise
  back: () => void
  initial: Selection
  checked?: Report
  other?: string
  enter: (plan: Plan, selection: Selection) => void
}) {
  const [stepRequested, requestStep] = useState(new URLSearchParams(location.search).has('stepped'))
  const [study, openStudy] = useState(new URLSearchParams(location.search).has('changeover'))
  const [board, setBoard] = useState<Board>()
  const [pick, setPick] = useState(initial)
  const [fresh, setFresh] = useState(!!checked)
  const [topic, setTopic] = useState<Topic>('all')
  const [focus, look] = useState<Focus>('总装')
  const [dia, diameter] = useState<Diameter>(32)
  const [part, select] = useState<Component>()
  const [question, write] = useState('')
  const [unknown, refuse] = useState(false)
  const [impact, include] = useState(false)
  const [notice, tell] = useState(other ?? '')
  const [error, warn] = useState('')
  const [busy, wait] = useState(true)
  const active = useRef<AbortController | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const answer = useRef<HTMLDivElement>(null)
  const { pitch, microns } = pick

  function inspect(t: Topic, d: Diameter = 32, view: Focus = views[t], part?: Component) {
    setTopic(t)
    diameter(d)
    look(view)
    select(part)
    include(false)
    refuse(false)
    write('')
    answer.current?.scrollTo(0, 0)
  }
  function point(id: Component) {
    inspect(responsibility(id), 32, focus, id)
  }
  function ask() {
    if (asksChangeover(question) || shaftQuestion(question)) {
      requestStep(shaftQuestion(question))
      write('')
      refuse(false)
      openStudy(true)
      return
    }
    const q = interpret(question, part)
    if (!q) {
      refuse(true)
      return
    }
    inspect(q.topic, q.diameter, q.instance ? focus : q.point, q.instance)
    include(!!q.impact)
  }
  async function pending(work: (signal: AbortSignal) => Promise<void>) {
    active.current?.abort()
    const ctrl = new AbortController()
    active.current = ctrl
    wait(true)
    warn('')
    try {
      await work(ctrl.signal)
    } catch (e) {
      if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '操作未完成，请重试')
    } finally {
      if (active.current === ctrl) wait(false)
    }
  }
  function load(ticket?: File) {
    void pending(async (signal) => {
      if (ticket && (!ticket.size || ticket.size > 8192))
        throw Error('请选择本工作台导出的工位评审 JSON，最多 8 KB。')
      const raw = await ticket?.text()
      if (raw !== undefined && board && !Object.values(board.tickets).includes(raw.trim()))
        throw Error('评审记录与当前工位不符，请检查版本和文件完整性。')
      if (signal.aborted) return
      const b = await api<Board>('/assessment', signal, { source: data.source, ticket: raw })
      if (signal.aborted) return
      if (b.source !== data.source || (ticket && !b.initial)) throw Error('工位来源已变，请重新读取。')
      if (b.initial) {
        setPick(b.initial)
        setFresh(false)
        inspect('all')
        tell('已重开评审条件。历史记录仍需复验。')
      }
      setBoard(b)
    })
  }
  useEffect(() => {
    load()
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [data.source])
  function confirmPlan(b: Board) {
    void pending(async (signal) => {
      const plan = await api<Plan>('/plan', signal, {
        source: data.source,
        instruction: data.intents.light,
      })
      if (signal.aborted) return
      if (
        plan.preview !== b.preview ||
        !plan.rows.some((r) => r.pitch === pitch && r.driver === 13 && !r.misses.length)
      )
        throw Error('方案依据有变，请重新进入评审。')
      enter(plan, pick)
    })
  }
  function change(p: Pitch) {
    if (p === pitch) return
    setPick({ ...pick, pitch: p })
    setFresh(false)
    tell('孔距已切换，查看对应的历史记录。')
    inspect('holes', 32, focus === '装入过程' ? focus : '孔组')
  }
  const variant = board?.variants[pitch]
  const live = !!board && fresh && sameCheck(board, pitch, checked)
  const history = variant?.history
  const ticket = board?.tickets[pitch + '-' + microns]
  const over = board?.sections[microns].affected.includes('32')
  if (study && board && variant)
    return (
      <Changeover
        brand={brand}
        data={data}
        initial={pick}
        startShaft={stepRequested}
        back={() => {
          requestStep(false)
          openStudy(false)
        }}
      />
    )
  const menu = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>整站评审</b>
      <span className="pr-sub">M12 · 合成工位 A</span>
      <div className="pr-actions">
        <input
          ref={file}
          hidden
          type="file"
          accept=".json"
          aria-label="选择工位评审记录"
          onChange={(e) => {
            const f = e.target.files?.[0]
            e.target.value = ''
            if (f) load(f)
          }}
        />
        <button disabled={busy} onClick={() => file.current?.click()}>
          <FileUp size={16} />
          重开评审
        </button>
        <button disabled={busy || !ticket || !!error} onClick={() => ticket && saveTicket(ticket, pick)}>
          <Download size={16} />
          导出评审
        </button>
        <button onClick={back}>
          <ArrowLeft size={16} />
          返回练习
        </button>
      </div>
    </header>
  )
  if (!board || !variant)
    return (
      <div className="pr-shell sr-shell">
        {menu}
        <div className="launch">
          {error ? (
            <>
              <p role="alert">{error}</p>
              <button className="secondary" onClick={() => load()}>
                重读工位
              </button>
            </>
          ) : (
            '核对工位与来源…'
          )}
        </div>
      </div>
    )
  return (
    <div className="pr-shell sr-shell">
      {menu}
      <div className="pr-body" inert={busy} aria-busy={busy}>
        <PracticeView
          data={data}
          choice={variant.choice}
          report={live ? checked : undefined}
          focus={focus}
          look={(v) => inspect(modes[v], 32, v)}
          showOld={false}
          setOld={() => {}}
          review={{ selected: part, pick: point, pitch, change }}
        />
        <aside className="sr-panel" aria-label="设计依据">
          <div className="sr-controls">
            <form
              onSubmit={(e) => {
                e.preventDefault()
                ask()
              }}
            >
              <Search size={16} />
              <input
                aria-label="查询工位"
                maxLength={90}
                placeholder={
                  part ? '问选中件，例如「改它会影响什么？」' : '问工位，例如「孔距改了要重查什么？」'
                }
                value={question}
                onChange={(e) => {
                  write(e.target.value)
                  refuse(false)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && e.nativeEvent.isComposing) e.preventDefault()
                }}
              />
              <button aria-label="查询" disabled={!question.trim()}>
                <ArrowRight size={16} />
              </button>
            </form>
            {unknown && (
              <p role="alert" className="sr-problem">
                只支持查阅，未执行操作。可问「P02 量程够吗？」或先选零件再问「改它会影响什么？」
              </p>
            )}
            <div className="sr-queries">
              {(['all', 'holes', 'open'] as const).map((key, i) => (
                <button
                  key={key}
                  title={presets[key]}
                  aria-pressed={topic === key}
                  onClick={() => inspect(key)}
                >
                  {['规格覆盖', '孔距影响', '未决事项'][i]}
                </button>
              ))}
              <select
                aria-label="按零件查依据"
                value={part ?? ''}
                onChange={(e) => {
                  const id = identify(e.target.value)
                  if (id) inspect(responsibility(id), 32, '总装', id)
                  else inspect('all')
                }}
              >
                <option value="">按零件查</option>
                {Object.entries(components).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div className="pr-row">
              <span>交线偏差 · 截面试算</span>
              <div className="pr-options">
                {([30, 32] as const).map((m) => (
                  <button
                    key={m}
                    aria-pressed={m === microns}
                    onClick={() => {
                      setPick({ ...pick, microns: m })
                      tell('')
                      refuse(false)
                    }}
                  >
                    ±{m} μm
                  </button>
                ))}
              </div>
            </div>
            {over && (
              <p className="sr-problem" role="status">
                Ø32 轴高超出 {(-board.sections[microns].current[32].margin * 1000).toFixed(3)}{' '}
                μm。工位复验只核原几何。
              </p>
            )}
            {error && (
              <div className="sr-error" role="alert">
                {error} 原评审未替换。<button onClick={() => warn('')}>回到原评审</button>
              </div>
            )}
          </div>
          <div className="sr-answer" ref={answer} aria-live="polite">
            {(topic === 'all' || topic === 'open' || topic === 'support' || topic === 'measure') && (
              <button className="co-opening" onClick={() => openStudy(true)}>
                检查 Ø20 换型 <ArrowRight size={15} />
              </button>
            )}
            <Answer
              board={board}
              conditions={pick}
              topic={topic}
              dia={dia}
              part={part}
              live={live}
              view={focus}
              impact={impact}
              show={inspect}
            />
            <details key={pitch + '-' + topic}>
              <summary>核对版本与适用范围</summary>
              <p>
                两规格任务书 · {board.basis}。按总装坐标，Z 向上。单位为 mm、mm²、mm³
                与角度。截面试算不改工位。
              </p>
              <p>
                原件 {data.source.slice(0, 12)} · 方案 {variant.choice.digest.slice(0, 12)}。原评审对应
                Ø32 几何，换型另行试算。两点按 Q08、Q09 分配，短工具为试算条件。
              </p>
              {history?.state === 'reference' && (
                <p>
                  孔距 {pitch} · 历史回执 {history.receipt.slice(0, 12)} · 固定记录{' '}
                  {history.sha256.slice(0, 12)}。记录保留来源与条件，不含批准。
                </p>
              )}
              <p>
                本地限句查阅。可问「小轴为什么不能测」「Ø20 能检测吗」「工具会干涉吗」「P02
                量程够吗」「材料和工艺定了吗」。
              </p>
            </details>
          </div>
          <div className="sr-foot">
            {!ticket && (
              <p className="sr-problem" role="alert">
                缺少完整对照记录，暂停导出。
                {([22, 21] as const)
                  .filter((p) => board.variants[p].history.state !== 'reference')
                  .map((p) => '请补回孔距 ' + p + ' 的原始复验记录。')}
              </p>
            )}
            {notice && <p role="status">{notice}</p>}
            {fresh && checked && !live && (
              <p className="sr-problem">装入结果与评审留样的委托或回执不同，未沿用。</p>
            )}
            <p>
              {live
                ? '本次重建与留样一致'
                : history?.state === 'reference'
                  ? '历史结果 · 待复验'
                  : '仅有预估 · 缺复验依据'}{' '}
              · Ø32 · 孔距 {pitch} mm
            </p>
            <button className="primary" disabled={busy || !!error} onClick={() => confirmPlan(board)}>
              {busy ? (
                <>
                  <LoaderCircle size={15} className="spin" />
                  核对条件
                </>
              ) : (
                <>
                  转到装入复验 <ArrowRight size={16} />
                </>
              )}
            </button>
          </div>
        </aside>
      </div>
    </div>
  )
}
