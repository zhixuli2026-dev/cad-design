import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, LoaderCircle, RotateCcw, Square } from 'lucide-react'
import type { Study } from './attitudeData'
import {
  advice,
  blank,
  contactVolume,
  download,
  labels,
  outcomes,
  reasons,
  trial,
  upper,
  type Setup,
  type Result,
  type Plan,
} from './locatorData'
import LocatorView from './LocatorView'
import Change from './Change'
import './locator.css'

type Props = {
  parent: object
  brand: ReactNode
  practice?: boolean
  source: string
  study: Study
  back: () => void
}

function Decision({
  plan: p,
  result: r,
  reset,
}: {
  plan: Plan
  result?: Result
  reset: (s: Setup) => void
}) {
  const b = p.basis
  const first = r?.proof.placements[0]
  const row = first?.contacts
  const missing = p.missing.map((k) => labels[k as keyof typeof labels]).join('、')
  const problems = r?.issues ?? [...p.blocks, ...p.issues]
  const single = !!p.bound && p.bound.ok
  return (
    <>
      <div className="pr-row">
        <h2>{r ? outcomes[r.state] : advice[p.advice]}</h2>
        <button className="pr-link" onClick={() => reset(p.setup)}>
          <RotateCcw size={14} />
          改尺寸
        </button>
      </div>
      <p>
        {p.setup.method === 'stock' ? '原尺寸直接叠加' : '按配作残差试算'} · 间距 {p.spacing} mm，台肩{' '}
        {p.land} mm。{p.setup.source}
      </p>
      {r && row && (
        <div className="lc-measured">
          {r.state === 'fail' ? (
            <>
              <h3 className="pr-warn">落座交叠 {contactVolume(r).toFixed(2)} mm³</h3>
              <p>下台肩与底脚冲突。查看「透视干涉」，再降低台肩并重新核查。</p>
            </>
          ) : (
            <>
              <h3>
                {r.proof.placements.length} 处定位 · 单件 {r.proof.volume.toFixed(1)} mm³
              </h3>
              <p>
                首块与基座、安装件的公称接触面积分别为 {row.base.area} 和 {row.carrier.area}{' '}
                mm²。抽出后与安装件相距 {row.carrier.released.gap.toFixed(3)} mm。
              </p>
              <small>
                每块核对 {Object.keys(first.checks).length} 项边界，包含紧固件与工具。
                {Object.keys(r.proof.channels).join('、')} 通道跟随原位姿复核。
              </small>
            </>
          )}
        </div>
      )}
      {problems.length > 0 && (
        <div role="status" className="lc-warnings">
          {problems.map((k) => (
            <p key={k} className="pr-warn">
              {reasons[k]}
              {k === 'unknown' && missing}
              {k === 'access' && '需到总装 X ' + p.space + ' mm。'}
            </p>
          ))}
        </div>
      )}
      <div className="pr-change">
        <h3>保持误差能分给每处多少</h3>
        <p>
          单处允许 ±{p.capacity.toFixed(4)} mm，
          {p.budget == null ? '实际预算未齐。' : '本案合计 ±' + p.budget.toFixed(4) + ' mm。'}
        </p>
        <table aria-label="保持误差对照">
          <thead>
            <tr>
              <th>半宽上界</th>
              <th>要求</th>
              <th>双点找正</th>
            </tr>
          </thead>
          <tbody>
            {(['x', 'yaw'] as const).map((k) => (
              <tr key={k}>
                <td>{k === 'x' ? 'X 位移 mm' : '绕 Z 转角 °'}</td>
                <td>{b[k]}</td>
                <td className={p.bound && p.bound[k] > b[k] + 1e-12 ? 'pr-warn' : ''}>
                  {p.bound ? upper(p.bound[k]) : '未知'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          可布置间距上限 {p.maxSpacing} mm。
          {p.budget === null
            ? '待补误差依据。'
            : p.minSpacing === null
              ? '在本工位范围内没有足够的间距。'
              : '控制两项偏差至少需要 ' + p.minSpacing + ' mm。'}
        </p>
        {p.minSpacing !== null && p.minSpacing <= p.maxSpacing && !single && (
          <button className="pr-link" onClick={() => reset({ ...p.setup, spacing: '' })}>
            改用可用范围内的较大间距 <ArrowRight size={14} />
          </button>
        )}
      </div>
      <details open={p.blocks.length > 0}>
        <summary>为什么不用原孔组直接定位</summary>
        <p>
          两颗紧固件有装配间隙，不能单凭拧紧推断复位能力。
          {b.selection === 'keep'
            ? '原条件下性能已经满足，已有可靠定位时不需要增件。'
            : '所选性能方案要求收紧保持条件。'}
        </p>
        <p>
          右侧阶梯差 {p.step} mm。直接用基座和板厚公差，单处已占 ±{b.stock} mm。单处靠挡只能控制平移，绕
          Z 仍可偏。双点布置能同时限制两项，配作后须按对应位置使用。
        </p>
        <p>定位销方案涉及重新开孔、配合与防过定位。当前仅评估可拆件，不接受原件改造。</p>
      </details>
      <details>
        <summary>复验范围与来源</summary>
        <p>
          固定 Y、Z 及其余转动，保持孔距 {b.pitch} mm，工具 {b.driver}{' '}
          mm。辅助工装将两块压靠于基座，安装件向 +X 靠紧后紧固，松开工装并沿 +X
          抽出。两处不同时贴合会失效。
        </p>
        <p>
          每块宽 4 mm，横向与高度安装误差各假设 ±0.1 mm，接触位置可在面内漂移。
          {p.bound && '最小有效跨距 ' + p.bound.effective.toFixed(2) + ' mm。'}
          仅检验名义接触与限定误差。实际支撑、预紧力、形变和重复性待确认。
        </p>
        <p>
          {p.setup.authority || '未授权'} · 需临时使用到 X {p.space} mm。来源 {b.decision.slice(0, 12)}
          {r && ' · 回执 ' + r.receipt.slice(0, 12)}
        </p>
      </details>
    </>
  )
}

export default function Locator({ brand, parent, practice, source, study, back }: Props) {
  const [form, write] = useState(blank)
  const [p, plan] = useState<Plan>()
  const [result, report] = useState<Result>()
  const [preload, agree] = useState(false)
  const [confirmed, authorize] = useState(false)
  const [busy, wait] = useState('')
  const [warning, warn] = useState('')
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  useEffect(() => () => active.current?.abort(), [])
  function reset(next: Setup) {
    plan(undefined)
    report(undefined)
    write(next)
    warn('')
    authorize(false)
    agree(false)
    panel.current?.scrollTo(0, 0)
  }
  function field(key: keyof typeof labels) {
    const source = key === 'authority' || key === 'source'
    return (
      <label>
        {labels[key]}
        <input
          inputMode={source ? 'text' : 'decimal'}
          value={form[key]}
          maxLength={source ? 64 : 8}
          placeholder={key === 'spacing' ? '自动选取' : undefined}
          onChange={(e) => write({ ...form, [key]: e.target.value })}
        />
      </label>
    )
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait('')
    warn('已停止等待，不沿用迟到的结果。后台可能仍在复验。')
  }
  async function submit() {
    if (active.current || (p && !confirmed)) return
    const ctrl = new AbortController()
    active.current = ctrl
    warn('')
    wait(p ? '重建原连接与两处定位块' : '核对两处误差与空间')
    try {
      const res = await fetch(
        practice ? '/api/practice/locator' : '/api/projects/support/incoming/joint/locator',
        {
          method: 'POST',
          signal: ctrl.signal,
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({
            source,
            setup: form,
            run: p ? { preview: p.preview, confirmed, preload, trial: true } : undefined,
          }),
        }
      )
      const data = await res.json()
      if (ctrl.signal.aborted) return
      if (!res.ok)
        throw Error(typeof data.detail === 'string' ? data.detail : '请核对原工位、尺寸和许可。')
      if (p) {
        report(data)
        authorize(false)
      } else plan(data)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctrl.signal.aborted) {
        reset(form)
        warn(e instanceof Error ? e.message : '核查未完成')
      }
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
      }
    }
  }
  const [handoff, take] = useState(false)
  if (handoff && result?.archive)
    return (
      <Change
        brand={brand}
        initial={study.meshes}
        parent={parent}
        practice={practice}
        current={{ source, result }}
        back={() => take(false)}
      />
    )
  return (
    <div className="pr-shell at-shell pf-shell lc-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>复位设计</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'} · 孔距 {study.pitch} mm
        </span>
        <div className="pr-actions">
          <button onClick={back}>
            <ArrowLeft size={15} />
            返回性能委托
          </button>
        </div>
      </header>
      <div className="pr-body">
        <LocatorView initial={study.meshes} plan={p} result={result} />
        <aside className="pr-panel" aria-label="定位结构与预算">
          <div className="pr-scroll" ref={panel}>
            <fieldset disabled={!!busy}>
              {p ? (
                <Decision plan={p} result={result} reset={reset} />
              ) : (
                <>
                  <div className="pr-row">
                    <h2>拆装后如何找正</h2>
                    <button className="pr-link" onClick={() => reset(trial)}>
                      载入配作试算
                    </button>
                  </div>
                  <p>
                    保持 X ±{study.control.travel} mm，绕 Z ±{study.control.yaw}
                    °。用两块可拆阶梯块靠住右端面，紧固后向外抽出。
                  </p>
                  <div className="pr-options lc-modes">
                    {(['review', 'removable', 'modify'] as const).map((k, i) => (
                      <button
                        key={k}
                        aria-pressed={form.permission === k}
                        onClick={() => write({ ...form, permission: k })}
                      >
                        {['只复核', '可拆试装', '改动原件'][i]}
                      </button>
                    ))}
                  </div>
                  {form.permission === 'removable' ? (
                    <div className="at-fields">
                      {field('authority')}
                      {field('space')}
                    </div>
                  ) : (
                    <small>
                      {form.permission === 'review'
                        ? '可先算误差和所需临时空间，不生成定位块。'
                        : reasons.upstream}
                    </small>
                  )}
                  <div className="at-fields">
                    {field('spacing')}
                    {field('land')}
                  </div>
                  <small>间距 8–32 mm，下台肩从 Z 22 向上，允许 4–10 mm。均可填一位小数。</small>
                  <div className="pr-change">
                    <div className="pr-row">
                      <h3>单处误差</h3>
                      <div className="pr-options">
                        {(['stock', 'matched'] as const).map((k, i) => (
                          <button
                            key={k}
                            aria-pressed={form.method === k}
                            onClick={() => write({ ...form, method: k })}
                          >
                            {['原公差', '配作'][i]}
                          </button>
                        ))}
                      </div>
                    </div>
                    {field('source')}
                    <div className="at-fields">
                      {form.method === 'matched' ? (
                        field('transfer')
                      ) : (
                        <span className="lc-raw">叠加原板厚与基座公差</span>
                      )}
                      {field('grind')}
                    </div>
                    <div className="at-fields">
                      {field('seat')}
                      {field('shift')}
                    </div>
                    <small>
                      填每项最坏偏差的绝对值，单位
                      mm。留空表示未知。配作需逐处测量、配磨并标记，不能直接拿名义台阶尺寸制造。
                    </small>
                  </div>
                </>
              )}
            </fieldset>
          </div>
          <div className="pr-foot">
            {warning && (
              <p role="alert" className="pr-warn">
                {warning}
              </p>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle className="spin" size={15} />
                  {busy}
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={13} />
                  停止等待
                </button>
              </div>
            ) : result ? (
              <>
                <small>仅供复验。原工位及其余自由度保持不变，未验证支撑、夹紧力和重复性。</small>
                {result.archive ? (
                  <>
                    <button className="secondary" onClick={() => take(true)}>
                      变更当前版
                      <ArrowRight size={15} />
                    </button>
                    <button className="primary" onClick={() => download(result)}>
                      <Download size={16} />
                      下载定位试算包
                    </button>
                  </>
                ) : (
                  <button className="secondary" onClick={() => reset(form)}>
                    调整后再核查
                  </button>
                )}
              </>
            ) : p && p.blocks.length ? (
              <button className="secondary" onClick={() => reset(form)}>
                修改条件
              </button>
            ) : (
              <>
                {p ? (
                  <>
                    <label className="at-agree">
                      <input
                        type="checkbox"
                        checked={preload}
                        onChange={(e) => agree(e.target.checked)}
                      />
                      假定工装托住两块并压靠，安装件双点贴合至紧固完毕。
                    </label>
                    <label className="at-agree">
                      <input
                        type="checkbox"
                        checked={confirmed}
                        onChange={(e) => authorize(e.target.checked)}
                      />
                      确认仅试算，允许沿 +X 临时占用到 {p.space} mm，不改原件。
                    </label>
                  </>
                ) : (
                  <small>
                    依据 {study.control.source} · 保持条件来自已复验的性能选案，新增工装仅用于本次试算。
                  </small>
                )}
                <button className="primary" disabled={!!p && !confirmed} onClick={() => void submit()}>
                  {p ? '重建并核对定位' : '分析定位方案'}
                  <ArrowRight size={16} />
                </button>
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
