import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, FileUp, LoaderCircle, RotateCcw, Square } from 'lucide-react'
import { controls, down, signed, headline, issue, type Shapes, type Setup } from './attitudeData'
import {
  changes,
  fields,
  sample,
  example,
  start,
  save,
  extract,
  reject,
  reasons,
  modes,
  titles,
  ticks,
  unit,
  type Brief,
  type Row,
  type Key,
  type Vote,
  type Reason,
  type Plan,
  type Bookmark,
} from './performanceData'
import { fingerprint } from './practiceData'
import Sight from './HeldView'
import Locator from './Locator'
import Change from './Change'
import './practice.css'
import './attitude.css'
import './performance.css'

type Props = {
  brand: ReactNode
  practice?: boolean
  early?: boolean
  initial: Shapes
  parent: object
  pitch: number
  codes: string[]
  point: string
  text?: string
  setup?: Setup
  back: () => void
}

function Editor({
  b,
  edit,
  codes,
  needs,
}: {
  b: Brief
  edit: (v: Brief) => void
  codes: string[]
  needs: string[]
}) {
  function field(k: keyof typeof fields) {
    return (
      <label>
        {fields[k]}
        <input
          inputMode={['owner', 'process'].includes(k) ? 'text' : 'decimal'}
          value={b[k]}
          aria-invalid={needs.includes(k)}
          maxLength={['owner', 'process'].includes(k) ? 64 : 10}
          onChange={(e) => edit({ ...b, [k]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <>
      <div className="pr-row">
        <h2>要保住多少量程</h2>
        <button className="pr-link" onClick={() => edit(sample(b))}>
          载入试算依据
        </button>
      </div>
      <textarea
        aria-label="性能委托"
        placeholder={example}
        value={b.instruction}
        onChange={(e) => edit({ ...b, instruction: e.target.value })}
        rows={2}
        maxLength={150}
      />
      <div className="pr-samples" aria-label="示例委托">
        {[
          ['锁转角', '量程至少留 0.24 mm，保持转角'],
          ['锁 X', '量程至少留 0.24 mm，保持 X'],
          ['比较两项', '量程至少留 0.24 mm，比较方案'],
          ['只问原因', '为什么余量不足，量程至少留 0.24 mm'],
        ].map(([name, text]) => (
          <button key={name} title={text} onClick={() => edit({ ...b, instruction: text })}>
            {name}
          </button>
        ))}
      </div>
      <div className="pr-row pf-zone">
        <span>关注测点</span>
        <div className="pr-options">
          {['', ...codes].map((v) => (
            <button key={v} aria-pressed={v === b.point} onClick={() => edit({ ...b, point: v })}>
              {v || '全部'}
            </button>
          ))}
        </div>
      </div>
      <small>点击示例替换整句。关注某一点时仍核查全组，未指定可改项就只核现状。</small>
      <div className="pr-change">
        <div className="pr-row">
          <h3>目标与能力</h3>
          <div className="pr-options">
            {(['trial', 'declared'] as const).map((k) => (
              <button
                key={k}
                aria-pressed={k === b.kind}
                onClick={() => {
                  if (k !== b.kind)
                    edit({
                      ...start(b.point, b.instruction),
                      kind: k,
                      rejected: b.rejected,
                      objections: b.objections,
                    })
                }}
              >
                {k === 'trial' ? '试算假设' : '已有依据'}
              </button>
            ))}
          </div>
        </div>
        <div className="at-fields">
          {field('owner')}
          {field('guard')}
        </div>
        {field('process')}
        <div className="at-fields">
          {field('travel')}
          {field('yaw')}
        </div>
        <div className="at-fields">
          {field('bestX')}
          {field('bestYaw')}
        </div>
        <small>
          量程两端各加评审量，不另留请明确填 0。末行填工艺可实现的最小偏差，未知留空。来源只写代号。
        </small>
      </div>
    </>
  )
}

function Limits({ p, index }: { p: Plan; index: number }) {
  const delta = changes(p.rows[0].proof, index)
  const old = p.rows[0],
    current = old.proof.points[old.proof.critical]
  const obstacle = old.proof.issues.filter((k) => k !== 'measurement')
  const cause = current.control === 'near' || current.control === 'far'
  const distance = old.proof.frames[current.worst].rays[old.proof.critical]
  const lack = p.params.target / 10000 - old.gap
  return (
    <>
      <p className="pf-cause">
        现状下 {current.code} 的{controls[current.control]}最紧。
        {cause && (
          <>
            该姿态读数 {distance.distance.toFixed(6)} mm，原量程 {current.window.join('–')} mm。
          </>
        )}
        {lack > 0
          ? '全组量程还差 ' + (Math.ceil(lack * 1e6) / 1e6).toFixed(6) + ' mm。'
          : old.reason === 'guard'
            ? '量程达标，但计入评审量后不足。'
            : '全组最小量程余量 ' + down(old.gap) + ' mm。'}
        {obstacle.length > 0 && (
          <strong className="pr-warn">
            {obstacle.map((k) => issue[k]).join('、')}，请先与装配方核对。
          </strong>
        )}
      </p>
      <p className="pf-delta">
        {delta.code} 现状最不利读数从公称 {delta.nominal.toFixed(6)} mm 起，平移{' '}
        {signed(delta.translation)}，再计转角及耦合 {signed(delta.rotation)}，得到 {delta.end.toFixed(6)}{' '}
        mm。
      </p>
      {(['x', 'yaw'] as const).map((k) => {
        const l = p.limits[k]
        if (!l) return null
        const suffix = k === 'x' ? ' mm' : '°'
        const fmt = (v: number | null) => (v === null ? '无解' : '±' + unit(v) + suffix)
        return (
          <p key={k}>
            <b>{k === 'x' ? '锁转角求 X' : '锁 X 求转角'}</b>　仅按目标 {fmt(l.targetOnly)}，加预留{' '}
            {fmt(l.guarded)}。
            {l.reason === 'unknown' && (
              <span className="pr-warn">请 {p.brief.process} 补充可达到的偏差。</span>
            )}
            {l.reason === 'noRange' && (
              <span className="pr-warn">收至零也不够，请核对锁定项与原结构。</span>
            )}
            {l.reason === 'capacity' && (
              <span className="pr-warn">
                {p.brief.process} 只能收至 {fmt(l.floor)}，需确认能力。
              </span>
            )}
          </p>
        )
      })}
      {p.limits.pair && <p className="pr-warn">两项同时收到所给极限仍不满足，请工艺与检测共同复核。</p>}
      {p.params.guard === 0 && (
        <p className="pr-warn">未另留评审量。临界点仅供试算，不建议按它改工艺。</p>
      )}
    </>
  )
}

function Summary({
  p,
  r,
  index,
  pick,
  locked,
}: {
  p: Plan
  index: number
  r: Row
  pick: (r: Row) => void
  locked: boolean
}) {
  const verified = p.study
  const { target, guard, mode } = p.params
  const why = mode === 'why'
  const best = p.rows.find((v) => v.key === p.suggested)
  const singles = p.rows.filter((v) => !v.reason && (v.key === 'x' || v.key === 'yaw'))
  const points = verified?.proof.points ?? r.proof.points
  const worst = points[r.proof.critical]
  return (
    <>
      <h2>
        {verified
          ? headline(verified)
          : why
            ? '现状分析'
            : best
              ? '建议' + titles[best.key]
              : '目前没有可推荐的方案'}
      </h2>
      <p>
        {modes[mode]} · 量程两端各留 {unit(target)} mm，另留 {unit(guard)} mm。{p.brief.owner} ·{' '}
        {p.brief.kind === 'trial' ? '试算' : '给定'}
      </p>
      <small>
        {p.brief.process} · 现有 X ±{p.brief.travel} mm，转角 ±{p.brief.yaw}°。
        {verified ? '已按所选条件重建。' : '以下为几何预估，遮挡与装入待复验。'}
      </small>
      <div className="pr-matrix pf-list" role="group" aria-label="保持条件比较">
        <div>
          <span>方案</span>
          <span>±X mm</span>
          <span>±转角 °</span>
          <span>余量 mm</span>
        </div>
        {p.rows.map((v) => (
          <button
            key={v.key}
            disabled={locked || v.reason === 'declined'}
            aria-label={'查看' + titles[v.key]}
            aria-pressed={v.key === r.key}
            onClick={() => pick(v)}
          >
            <span>{v.reason === 'declined' ? '已否决' : titles[v.key]}</span>
            <span>{ticks(v.travel)}</span>
            <span>{ticks(v.yaw)}</span>
            <span className={v.reason ? 'pr-warn' : ''}>{down(v.gap)}</span>
          </button>
        ))}
      </div>
      <small>
        余量取全部测点和姿态中更小的量程端距。
        {best &&
          best.key !== 'keep' &&
          '先少改项。' +
            (singles.length > 1
              ? '占可改善幅度 ' +
                singles
                  .map((v) => (v.key === 'x' ? 'X ' : '转角 ') + (100 * v.effort).toFixed(1) + '%')
                  .join('、') +
                '。'
              : '优先占用较少的可改善幅度。')}
      </small>
      <p className="pf-result">
        <b>
          {titles[r.key]} · {worst.code}
        </b>
        　{controls[worst.control]}扣除适用要求后还剩 {down(worst.margin)} mm。
        {r.key !== 'keep' && '需 ' + p.brief.process + ' 另行确认保持能力。'}
        {worst.margin >= 0 && worst.margin < 0.001 && '剩余不足 1 μm，不能据此认定工艺可行。'}
      </p>
      {verified && (
        <p className={verified.state === 'pass' ? 'pr-good' : 'pr-warn'}>
          {verified.proof.frames.length} 个姿态 · {points.length} 个测点 ·{' '}
          {Object.keys(verified.proof.clearances).length} 项实体边界。
          {verified.reasons
            .map(
              (k) =>
                issue[k] ??
                (
                  { reserve: '量程预留不足', window: '超出原窗口', edge: '接近临界值' } as Record<
                    string,
                    string
                  >
                )[k]
            )
            .join('、')}
        </p>
      )}
      <Limits p={p} index={index} />
      <details>
        <summary>本次委托与计算依据</summary>
        <p>{p.brief.instruction}</p>
        {points.map((v) => (
          <p key={v.code}>
            {v.code} · {v.source} · 量程 {v.window.join('–')} mm · 工作带 {v.band.join('–')} mm
          </p>
        ))}
        <p>
          孔组中点 X {p.axis}，孔距 {p.pitch} mm，工具 {p.driver} mm。绕总装
          +Z，余下自由度固定。仅收紧保持偏差，不移动测点或改孔。每项限值向内取到四位，最多取当前值。共同调整沿两项能力区间等比例搜索。
        </p>
        <p>
          来源 {p.reference.slice(0, 12)} · 预估 {p.preview.slice(0, 12)}{' '}
          {verified && '· 上游回执 ' + verified.parent.slice(0, 12)}
        </p>
      </details>
    </>
  )
}

export default function Performance({
  brand,
  practice,
  early,
  initial,
  parent,
  pitch,
  codes,
  back,
  point,
  text,
  setup,
}: Props) {
  const [b, write] = useState(() => start(point, text, setup))
  const [plan, update] = useState<Plan>()
  const [key, choose] = useState<Key>('keep')
  const [agree, confirm] = useState(false)
  const [whole, show] = useState(true)
  const [index, focus] = useState(0)
  const [step, frame] = useState(0)
  const [reason, change] = useState<Reason>('defer')
  const [needs, ask] = useState<string[]>([])
  const [warning, warn] = useState('')
  const [expected, expect] = useState<string>()
  const [busy, wait] = useState('')
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  const file = useRef<HTMLInputElement>(null)
  const row = plan?.rows.find((r) => r.key === key)
  const result =
    plan?.study ??
    (row ? { state: 'preview' as const, proof: row.proof, meshes: plan?.meshes ?? initial } : undefined)
  useEffect(() => () => active.current?.abort(), [])
  function edit(v: Brief) {
    write(v)
    update(undefined)
    confirm(false)
    ask([])
    warn('')
    expect(undefined)
    show(true)
    frame(0)
    focus(0)
  }
  function pick(p: Plan, v: Row, attention?: string) {
    const points = v.proof.points
    const i = points.findIndex((r) => r.code === attention)
    const j = i < 0 ? v.proof.critical : i
    choose(v.key)
    focus(j)
    frame(points[j].worst)
    show(false)
    confirm(false)
    if (p.study)
      update({ ...p, study: undefined, record: undefined, sha256: undefined, meshes: p.study.meshes })
    expect(undefined)
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait('')
    warn('已停止等待。后台几何复核可能仍在运行。')
  }
  async function request(input: Brief, run = false, load?: File) {
    if (active.current || (run && (!agree || !plan))) return
    const ctrl = new AbortController()
    active.current = ctrl
    wait(
      run
        ? '复算原连接与测量通道'
        : load
          ? '比对委托与上游'
          : practice
            ? '反求允许范围'
            : '复核项目连接与能力'
    )
    warn('')
    try {
      let saved: Bookmark | undefined
      if (load) {
        if (!load.size || load.size > 1024 * 1024) throw Error('请选择小于 1 MB 的决策 JSON')
        saved = extract(await load.text(), await fingerprint(load))
        input = saved.brief
      }
      if (ctrl.signal.aborted) return
      const response = await fetch(
        practice ? '/api/practice/performance' : '/api/projects/support/incoming/joint/performance',
        {
          method: 'POST',
          signal: ctrl.signal,
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({
            parent,
            brief: input,
            run: run
              ? {
                  key,
                  preview: plan!.preview,
                  confirmed: agree,
                  trial: key !== 'keep' || input.kind === 'trial',
                  expected,
                }
              : undefined,
          }),
        }
      )
      const data = await response.json()
      if (ctrl.signal.aborted) return
      if (!response.ok)
        throw Error(typeof data.detail === 'string' ? data.detail : '请核对来源、工艺能力和原连接。')
      const p: Plan = data
      if (saved && p.preview !== saved.preview) throw Error('委托或上游不同，请在原工位和原方案下重开')
      if (p.params.needs.length) {
        ask(p.params.needs)
        warn(
          '还需要' +
            p.params.needs
              .map((k) => (k === 'target' ? '量程目标（含 mm）' : fields[k as keyof typeof fields]))
              .join('、') +
            '。'
        )
        return
      }
      if (!run) {
        const chosen = saved?.choice ?? p.suggested ?? 'keep'
        const v = p.rows.find((r) => r.key === chosen && r.reason !== 'declined')
        if (!v) throw Error('原选案不在当前许可内')
        write(p.brief)
        pick(p, v, p.params.point)
        expect(saved?.expected)
      } else {
        const proof = p.study!.proof
        const i = p.params.point
          ? proof.points.findIndex((point) => point.code === p.params.point)
          : proof.critical
        focus(i)
        frame(proof.points[i].worst)
        show(false)
        confirm(false)
      }
      update(p)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (ctrl.signal.aborted) return
      if (run || !load) edit(input)
      warn(e instanceof Error && !(e instanceof SyntaxError) ? e.message : '无法读取记录，请检查文件')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
      }
    }
  }
  function vote(v: Vote, objection?: Reason) {
    const next = reject(b, v, objection)
    edit(next)
    change('defer')
    void request(next)
  }
  const [locating, locate] = useState(false)
  const [handoff, take] = useState(false)
  if (handoff)
    return (
      <Change
        brand={brand}
        initial={initial}
        parent={parent}
        practice={practice}
        back={() => take(false)}
      />
    )
  if (locating && plan?.study?.state === 'pass' && plan.sha256)
    return (
      <Locator
        brand={brand}
        practice={practice}
        source={plan.sha256}
        parent={parent}
        study={plan.study}
        back={() => locate(false)}
      />
    )
  const reviewing = !!plan?.study
  const why = plan?.params.mode === 'why'
  return (
    <div className="pr-shell at-shell pf-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>性能委托</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'} · 孔距 {pitch} mm
        </span>
        <div className="pr-actions">
          <input
            hidden
            ref={file}
            type="file"
            accept=".json"
            aria-label="选择决策记录"
            onChange={(e) => {
              const f = e.target.files?.[0]
              e.target.value = ''
              if (f) void request(b, false, f)
            }}
          />
          <button
            disabled={!!busy}
            onClick={() => file.current?.click()}
            title="本地读回，只提交委托、选案和摘要"
          >
            <FileUp size={15} />
            重开记录
          </button>
          <button onClick={back}>
            <ArrowLeft size={15} />
            返回
          </button>
        </div>
      </header>
      <div className="pr-body">
        <Sight
          initial={initial}
          whole={whole}
          show={show}
          result={result}
          index={index}
          step={step}
          frame={frame}
          point={(i) => {
            focus(i)
            frame(result?.proof.points[i].worst ?? 0)
          }}
        />
        <aside className="pr-panel" aria-label="性能与能力">
          <div className="pr-scroll" ref={panel}>
            <fieldset disabled={!!busy}>
              {plan && row ? (
                <Summary
                  p={plan}
                  r={row}
                  index={index}
                  pick={(v) => {
                    if (v.key !== key) {
                      pick(plan, v, codes[index])
                      warn('')
                    }
                  }}
                  locked={!!busy}
                />
              ) : (
                <>
                  <div className="rv-entry">
                    <button className="pr-link" onClick={() => take(true)}>
                      <FileUp size={15} />
                      接手定位设计
                    </button>
                  </div>
                  <Editor b={b} edit={edit} codes={codes} needs={needs} />
                </>
              )}
              {plan && !why && !reviewing && key !== 'keep' && (
                <div className="pr-row pf-vote">
                  <select
                    aria-label="否决原因"
                    value={reason}
                    onChange={(e) => change(e.target.value as Reason)}
                  >
                    {(Object.keys(reasons) as Reason[]).map((k) => (
                      <option value={k} key={k}>
                        {reasons[k]}
                      </option>
                    ))}
                  </select>
                  <button className="pr-link" onClick={() => vote(key, reason)}>
                    否决此案
                  </button>
                </div>
              )}
              {b.rejected.map((k) => (
                <div key={k} className="pr-row pf-vote">
                  <span>
                    {titles[k]} · {reasons[b.objections[k] ?? 'defer']}
                  </span>
                  <button className="pr-link" onClick={() => (plan ? vote(k) : edit(reject(b, k)))}>
                    <RotateCcw size={14} />
                    撤销否决
                  </button>
                </div>
              ))}
            </fieldset>
          </div>
          <div className="pr-foot">
            {warning && (
              <p className="pr-warn" role="alert">
                {warning}
              </p>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle size={15} className="spin" />
                  {busy}
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={12} />
                  停止等待
                </button>
              </div>
            ) : plan ? (
              <>
                {expected && (
                  <small className={reviewing ? 'pr-good' : 'pr-warn'}>
                    {reviewing ? '原记录逐字节复验一致' : '原委托匹配，须复验后才能沿用。'}
                  </small>
                )}
                {!why && !reviewing && (
                  <label className="at-agree">
                    <input type="checkbox" checked={agree} onChange={(e) => confirm(e.target.checked)} />
                    <span>
                      按孔组中点核查，X 与绕 Z 偏差独立且紧固后保持。{early && '同意试用 13 mm 短工具。'}
                      {(key !== 'keep' || b.kind === 'trial') && '仅试算，不改工艺承诺。'}
                    </span>
                  </label>
                )}
                <div className="pr-row">
                  <button
                    className="pr-link"
                    onClick={() => {
                      edit(b)
                      panel.current?.scrollTo(0, 0)
                    }}
                  >
                    修改委托
                  </button>
                  {reviewing ? (
                    <button className="secondary" onClick={() => save(plan)}>
                      <Download size={16} />
                      下载决策记录
                    </button>
                  ) : (
                    !why && (
                      <button
                        className="primary"
                        disabled={!agree}
                        onClick={() => void request(b, true)}
                      >
                        重建并复验
                        <ArrowRight size={15} />
                      </button>
                    )
                  )}
                </div>
                {plan.study?.state === 'pass' && (
                  <button className="primary" onClick={() => locate(true)}>
                    设计定位块
                    <ArrowRight size={16} />
                  </button>
                )}
                {reviewing && (
                  <small>
                    仅核几何。实际保持、变形和测量不确定度待验证。记录含来源与读数，请妥善保管。
                  </small>
                )}
              </>
            ) : (
              <>
                <small>
                  锁定孔距 {pitch} mm 与全部测点。
                  {early ? '预选 13 mm 短工具，复验前需同意。' : '沿用原连接与工位。'}
                  仅本地解析，缺项会先询问。
                </small>
                <button
                  className="primary"
                  disabled={!b.instruction.trim()}
                  onClick={() => void request(b)}
                >
                  分析性能委托 <ArrowRight size={16} />
                </button>
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
