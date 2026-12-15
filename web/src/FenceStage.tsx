import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, Undo2 } from 'lucide-react'
import { api, type Exercise } from './practiceData'
import type { Result } from './windowStudy'
import { firstLabel, type Output } from './shaftStudy'
import FenceScene, { objects, type ObjectId } from './FenceScene'
import {
  initial,
  belongs,
  conclusion,
  fmt,
  groups,
  interval,
  instruction,
  label,
  reasons,
  terms,
  verifiedFile,
  type Request,
  type Design,
  type Report,
  type Proof,
  type Budget,
  type Group,
} from './fenceStudy'
import RetainerStage from './RetainerStage'
import './fence.css'

const stages = ['公称', '−Y 极限', '+Y 极限', '落座前']
type Inputs = Record<Group, string>
const strings = (b: Budget) => Object.fromEntries(groups.map((k) => [k, String(b[k])])) as Inputs
const support = {
  seated: 'Y 0 有支承',
  floating: '工件悬空',
  interference: '台肩侵入支承',
  edge: '台肩贴边',
  unsupported: 'Y 0 缺支承',
}
const fit: Record<ObjectId, string> = {
  fence:
    'C 形止挡从外侧滑入。上唇贴顶面，内壁靠基座端面。下唇预留两个 Ø4.2 孔，孔距 12 mm。攻丝、压紧件与预紧力待定。',
  base: '基座顶面 Z 30，端面 Y ±24，下面 Z 20。本提案保留原有孔位和基座，不追加钻孔。',
  seat: '支承端 Y ±14，止挡从 |Y| 15 开始，相隔 1 mm。装入时还需核对工件台肩。',
  shaft:
    '选定的端面只限制一侧。工件从上方下降前，先沿远离止挡的方向让开 0.5 mm。落座后沿 Y 靠挡，绕轴仍可转动。',
}
function Review({
  t,
  index,
  picked,
  proof,
}: {
  t: Report
  index: number
  picked?: ObjectId
  proof?: Proof
}) {
  const o = t.options[t.selected],
    other = t.options[1 - t.selected],
    p = t.poses[index]
  const tight =
    t.position === null
      ? null
      : t.position - o.lower.low <= o.upper.high - t.position
        ? o.lower
        : o.upper
  return (
    <>
      <h2>{conclusion(t)}</h2>
      {proof && (
        <div className="sr-impact">
          <b>已核对 STEP，候选包已生成</b>
          <p>
            顶面接触 {proof.checks.topArea} mm²，侧面 {proof.checks.edgeArea} mm²，工件端面{' '}
            {proof.checks.endArea.toFixed(2)} mm²。止挡距支承 {proof.checks.fixed.seat.gap} mm。
          </p>
        </div>
      )}
      {picked && (
        <div className="sr-impact">
          <b>{objects[picked]} · 接口依据</b>
          <p>{fit[picked]}</p>
        </div>
      )}
      {o.limits && o.window ? (
        <p>
          按 {o.end.name} 定位，工件中点 Y 可取 <b>{interval(o.window)} mm</b>。
          {tight && t.slack !== null && (
            <>
              {label(tight.name)} 最紧，{t.slack < 0 ? '还差' : '余'} {fmt(Math.abs(t.slack))} mm。
            </>
          )}
        </p>
      ) : (
        <p>
          {o.reason === 'budget'
            ? label(o.lower.name) + ' 与 ' + label(o.upper.name) + ' 的允许范围没有可用宽度。'
            : o.reason === 'access'
              ? '需核对基座外侧和下方空间。未在这一端放置止挡。'
              : '请检查目标段、端面与图样条件。'}
        </p>
      )}
      {t.issues.length > 0 && (
        <p className="sr-problem">{t.issues.map((k) => reasons[k]).join('，')}，暂不出件。</p>
      )}
      {p && (
        <>
          <div className="co-table fe-rays">
            <div>
              <span>测线</span>
              <span>测点 Y</span>
              <span>首个命中</span>
              <span>边距 / mm</span>
            </div>
            {p.rays.map((r) => (
              <div key={r.code}>
                <b>{r.code}</b>
                <span>{fmt(r.origin[1])}</span>
                <span className={r.hit === 'target' ? 'sr-good' : 'sr-problem'}>{firstLabel(r)}</span>
                <span className={r.hit === 'target' ? '' : 'sr-problem'}>
                  {r.edgeMargin !== null ? fmt(r.edgeMargin) : '—'}
                </span>
              </div>
            ))}
          </div>
          <p className="co-note">
            {stages[index]} · 中点 Y {fmt(p.midY)}，{o.end.name} 端面 Y {fmt(p.faceY)}，离挡{' '}
            {fmt(Math.abs(p.clipY - p.faceY))} mm。
            <b className={p.support.state === 'seated' ? '' : 'sr-problem'}>
              {support[p.support.state]}
            </b>
            。
            {p.loading
              ? '此处是下放到座面、尚未靠挡的位置，测线仅供对照。'
              : index > 0
                ? '测点与工件取相反偏向，检查目标边距。'
                : '先沿 ' +
                  (o.sign === 1 ? '−Y' : '+Y') +
                  ' 让开 0.5 mm 下放，再沿 ' +
                  (o.sign === 1 ? '+Y' : '−Y') +
                  ' 靠挡。'}
          </p>
        </>
      )}
      <h3>另一端怎么选</h3>
      <p>
        {other.end.name} ·{' '}
        {other.limits ? '可用外伸 ' + interval(other.limits) + ' mm。' : reasons[other.reason] + '。'}
        {t.preferred !== null && t.options.every((s) => s.suggested !== null) && (
          <>
            以区间中点比较，{t.options[t.preferred].end.name} 外伸更短。
            {t.selected !== t.preferred && '保留当前选端。'}
          </>
        )}
      </p>
      <details>
        <summary>尺寸链、位置与假设</summary>
        <p>
          目标 {t.target.name} · Ø{t.target.diameter}。
          {t.nominal && <>上轮仅按名义几何，中点 Y 为 {interval(t.nominal)} mm。</>}
          下表按假设极限收紧，共用装配基准的平移同时作用在测线与工件上，相减后为零。
        </p>
        <dl>
          {o.conditions.map((a) => (
            <div key={a.name}>
              <dt>{label(a.name)}</dt>
              <dd>{interval([a.low, a.high])} mm</dd>
            </div>
          ))}
        </dl>
        <p>
          止挡面 Y = {o.sign === 1 ? '+' : '−'}(24 +
          外伸量)。外伸以基座端面为零位。离挡间隙只会朝工件内侧出现。假设从选定端面到其余台阶与另一端的误差同源，同时变化。
        </p>
        <p>
          端面单向接触，绕轴仍自由。下方需要 3 mm
          压紧行程与工具空间。压紧、螺纹、倒角避让、工艺、真实公差与计量能力待核。只导出独立候选。
        </p>
      </details>
    </>
  )
}

export default function FenceStage({
  brand,
  data,
  result,
  parent,
  back,
}: {
  brand: ReactNode
  data: Exercise
  result: Result
  parent: Output
  back: () => void
}) {
  const [holding, hold] = useState(() => new URLSearchParams(location.search).has('hold'))
  const [design, set] = useState<Design>()
  const [index, stage] = useState(0)
  const [picked, pick] = useState<ObjectId>()
  const [undo, history] = useState<Request[]>([])
  const [draft, type] = useState('')
  const [inputs, write] = useState<Inputs>(() => strings(initial(parent).budget))
  const [sentence, ask] = useState('')
  const [unknown, refuse] = useState(false)
  const [error, warn] = useState('')
  const [busy, wait] = useState('正在核对两端的定位条件…')
  const [proof, save] = useState<Proof>()
  const active = useRef<AbortController | null>(null)
  const answer = useRef<HTMLDivElement>(null)
  const t = design?.report
  const opt = t?.options[t.selected]
  const valid =
    /^\d+(?:\.\d{1,6})?$/.test(draft) &&
    +draft >= 4 &&
    +draft <= 20 &&
    groups.every((k) => /^\d+$/.test(inputs[k]) && +inputs[k] <= terms[k][2])
  const dirty =
    !!t &&
    (draft !== String(t.reach ?? '') || groups.some((k) => inputs[k] !== String(t.request.budget[k])))
  function show(i: number, id?: ObjectId) {
    stage(i)
    pick(id)
    answer.current?.scrollTo(0, 0)
  }
  async function act(note: string, work: (ctrl: AbortController) => Promise<void>) {
    active.current?.abort()
    const ctrl = new AbortController()
    active.current = ctrl
    wait(note)
    warn('')
    save(undefined)
    refuse(false)
    try {
      await work(ctrl)
    } catch (e) {
      if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '未完成止挡校核。')
    } finally {
      if (active.current === ctrl) wait('')
    }
  }
  function run(req: Request, revert = false) {
    void act('正在复核轴向尺寸链与装入位置…', async (ctrl) => {
      const d = await api<Design>('/fence/plan', ctrl.signal, req)
      if (ctrl.signal.aborted) return
      if (!belongs(d, req)) throw Error('试算条件不一致，已停止出件。')
      if (t) history((prev) => (revert ? prev.slice(0, -1) : [...prev.slice(-15), t.request]))
      set(d)
      show(0)
      ask('')
      type(String(d.report.reach ?? ''))
      write(strings(req.budget))
    })
  }
  function change(patch: Partial<Request>) {
    if (!t || busy) return
    run({ ...t.request, ...patch })
  }
  function build() {
    if (!design || !t || t.issues.length || busy || dirty || error) return
    void act('正在重建原生件、读回 STEP 并检查接触…', async (ctrl) => {
      const value = await api<Proof>('/fence/generate', ctrl.signal, {
        request: t.request,
        expected: design.fingerprint,
      })
      const file = await verifiedFile(design, value)
      if (ctrl.signal.aborted) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(file)
      a.download = 'M12-' + t.options[t.selected].end.name + '-' + t.reach + '-candidate.zip'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
      save(value)
      show(0)
    })
  }
  useEffect(() => {
    run(initial(parent))
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [parent])
  function apply() {
    if (valid && dirty)
      change({ reach: +draft, budget: Object.fromEntries(groups.map((k) => [k, +inputs[k]])) as Budget })
  }
  function reset() {
    if (!t) return
    if (dirty) {
      type(String(t.reach ?? ''))
      write(strings(t.request.budget))
      return
    }
    if (undo.length) run(undo[undo.length - 1], true)
  }
  if (holding && design && !error && !busy && !design.report.issues.length) {
    return <RetainerStage {...{ brand, data, result, parent: design }} back={() => hold(false)} />
  }
  return (
    <div className="pr-shell sr-shell co-shell sh-shell fe-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>端面止挡</b>
        <span className="pr-sub">
          M12 · {parent.study.target?.name} · Ø{parent.study.request.diameter} · 合成工况
        </span>
        <div className="pr-actions">
          <button
            className="rt-open"
            disabled={!!busy || !!error || !t || !!t.issues.length || dirty || !!sentence}
            onClick={() => hold(true)}
          >
            验证固定
            <ArrowRight size={16} />
          </button>
          <button
            disabled={!!busy || !!error || !t || !!t.issues.length || dirty || !!sentence}
            onClick={build}
          >
            <Download size={16} />
            重建并导出
          </button>
          <button onClick={back}>
            <ArrowLeft size={16} />
            返回轴段
          </button>
        </div>
      </header>
      {error ? (
        <div className="launch">
          <p role="alert">{error} 未保留可用的出件结果。</p>
          <button className="secondary" onClick={() => run(initial(parent))}>
            恢复原评审条件
          </button>
        </div>
      ) : design && t && opt ? (
        <div className="pr-body" aria-busy={!!busy} inert={!!busy}>
          {busy && (
            <div className="co-wait" role="status">
              {busy}
            </div>
          )}
          <FenceScene
            data={data}
            result={result}
            design={design}
            index={index}
            picked={picked}
            pick={(id) => show(index, id)}
          />
          <aside className="sr-panel" aria-label="止挡校核">
            <div className="sr-controls">
              <div className="pr-row">
                <div className="pr-options" aria-label="靠哪一端">
                  {t.options.map((o, i) => (
                    <button
                      key={o.end.key}
                      disabled={dirty || !!sentence}
                      aria-pressed={i === t.selected}
                      onClick={() => change({ end: o.end.key, reach: null })}
                    >
                      {i ? '+Y' : '−Y'} 端 {o.end.name}
                    </button>
                  ))}
                </div>
                <label>
                  安装空间
                  <select
                    aria-label="安装空间"
                    disabled={dirty || !!sentence}
                    value={t.request.access}
                    onChange={(e) =>
                      change({
                        access: e.target.value as Request['access'],
                        end: opt.end.key,
                        reach: t.reach,
                      })
                    }
                  >
                    <option value="both">两端可用</option>
                    <option value="left">仅 −Y 端</option>
                    <option value="right">仅 +Y 端</option>
                    <option value="none">两端受限</option>
                  </select>
                </label>
              </div>
              <div className="pr-options fe-stages">
                {stages.map((s, i) => (
                  <button
                    key={s}
                    disabled={!t.poses.length}
                    aria-pressed={index === i}
                    onClick={() => show(i)}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  const patch = instruction(sentence, t)
                  if (!patch || dirty) {
                    refuse(true)
                    return
                  }
                  change(patch)
                }}
              >
                <input
                  aria-label="止挡试改指令"
                  placeholder="例如，外伸改为 10.5 mm"
                  maxLength={72}
                  disabled={dirty}
                  value={sentence}
                  onChange={(e) => {
                    ask(e.target.value)
                    refuse(false)
                  }}
                />
                <button aria-label="提交试改" disabled={!sentence || dirty}>
                  <ArrowRight size={16} />
                </button>
              </form>
              {unknown && (
                <span role="alert" className="sr-problem">
                  未执行。可试「按右端定位」或「安装残差改为 150 微米」。
                </span>
              )}
            </div>
            <div ref={answer} className="sr-answer" aria-live="polite">
              <Review t={t} index={index} picked={picked} proof={dirty ? undefined : proof} />
              <details className="fe-budget">
                <summary>试改误差假设 · μm</summary>
                <p>本次均为演练值。保持当前外伸量试改，极限和允许区间随之重算。</p>
                {groups.map((k) => (
                  <label key={k}>
                    <span>
                      {terms[k][0]} <small>≤ {terms[k][2]}</small>
                    </span>
                    <span>
                      {k === 'repeat' ? '0 至' : '±'}{' '}
                      <input
                        aria-invalid={!/^\d+$/.test(inputs[k]) || +inputs[k] > terms[k][2]}
                        aria-label={terms[k][0]}
                        value={inputs[k]}
                        maxLength={5}
                        inputMode="numeric"
                        disabled={!!sentence}
                        onChange={(e) => write({ ...inputs, [k]: e.target.value.trim() })}
                      />{' '}
                      μm
                    </span>
                  </label>
                ))}
              </details>
            </div>
            <div className="sr-foot co-adjust fe-foot">
              <div className="pr-row">
                <b>止挡外伸量</b>
                <button onClick={reset} disabled={!!sentence || (!dirty && !undo.length)}>
                  <Undo2 size={14} />
                  {dirty ? '取消输入' : '撤销试改'}
                </button>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  apply()
                }}
              >
                <label>
                  沿 {opt.sign === 1 ? '+Y' : '−Y'}{' '}
                  <input
                    aria-label="止挡外伸量"
                    maxLength={11}
                    disabled={!!sentence}
                    value={draft}
                    inputMode="decimal"
                    onChange={(e) => type(e.target.value.trim())}
                  />{' '}
                  mm
                </label>
                <button className="primary" disabled={!dirty || !valid || !!sentence}>
                  试改并复算
                </button>
              </form>
              {dirty ? (
                <small role="status" className={valid ? '' : 'sr-problem'}>
                  {valid ? '尚未复算，图中为上次结果。' : '外伸需 4 至 20 mm。误差需填范围内的整数。'}
                </small>
              ) : opt.suggested !== null && opt.suggested !== t.reach ? (
                <button
                  disabled={!!sentence}
                  className="fe-mid"
                  onClick={() => change({ reach: opt.suggested })}
                >
                  试用区间中点 · {opt.suggested} mm
                </button>
              ) : (
                <small>单向定位。未验证锁紧和制造，原工位保持不变。</small>
              )}
            </div>
          </aside>
        </div>
      ) : (
        <div role="status" className="launch">
          {busy}
        </div>
      )}
    </div>
  )
}
