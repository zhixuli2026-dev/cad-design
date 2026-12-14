import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ArrowRight, Download, FileUp, LoaderCircle, Square, Undo2 } from 'lucide-react'
import Guide from './Guide'
import type { Restore as GuideRecord } from './guideData'
import Saddle from './Saddle'
import Passage from './Passage'
import type { Handoff } from './passageData'
import LocatorView from './LocatorView'
import { extract } from './performanceData'
import { fingerprint } from './practiceData'
import type { Shapes } from './attitudeData'
import { download, reasons, upper, type Result } from './locatorData'
import {
  actions,
  blankAction,
  cautions,
  loadRecord,
  room,
  saveRecord,
  volume,
  type Session,
  type SessionView,
  type Ticket,
  type Action,
  type Proposal,
} from './changeData'
import './change.css'

type Props = {
  brand: ReactNode
  initial: Shapes
  parent: object
  practice?: boolean
  back: () => void
  current?: { source: string; result: Result }
}
const examples = [
  ['台肩让位', '台肩让位至少 2.5 mm'],
  ['配作能力', '配作残差改为 0.0215 mm'],
  ['空间收窄', '临时 X 上限 53 mm'],
]
function history(view: SessionView) {
  const ticket: Ticket = JSON.parse(view.record)
  return (
    <details className="rv-log">
      <summary>交接依据与变更历史 · {ticket.updates.length} 次</summary>
      <p>
        {ticket.decision.brief.instruction}。{ticket.decision.brief.owner} ·{' '}
        {ticket.decision.brief.process}
      </p>
      <p>
        初版台肩 {ticket.setup.land} mm，间距 {ticket.setup.spacing || '自动'}。{ticket.setup.source} ·{' '}
        {ticket.setup.authority}
      </p>
      {ticket.updates.map(({ action, checksum }, i) => (
        <p key={checksum}>
          {i + 1}　{action.owner} · {action.instruction}
          {action.manual ? ' · 手调至 ' + action.manual + ' mm' : ''}
        </p>
      ))}
      <small>
        性能 {ticket.decision.expected.slice(0, 12)} · 初版 {ticket.first.slice(0, 12)} · 当前记录{' '}
        {view.source.slice(0, 12)}
      </small>
    </details>
  )
}

function Impact({ old, p, after }: { old: Result; p: Proposal; after?: SessionView }) {
  const a = old.plan,
    b = p.plan
  const rev = after?.report.revision
  const available = b.bound
  const block = p.issues.length > 0
  const effects = { keep: '保留', edit: '修改', check: after ? '已核' : '待核' }
  const step = p.target === 'land'
  const shape = p.outcome === 'reshape'
  const move = p.outcome === 'move'
  return (
    <>
      <p>
        {p.action.owner || '来源未补'} · {p.action.instruction}
      </p>
      {block ? (
        <div className="lc-warnings" role="status">
          {p.issues.map((k) => (
            <p key={k} className="pr-warn">
              {cautions[k] ?? reasons[k] ?? k}
              {k === 'access' ? '全程需到 X ' + a.space + ' mm。' : ''}
            </p>
          ))}
          {p.suggested != null && p.target && p.suggested !== a[p.target] && (
            <p>
              若许可允许，{step ? '台肩' : '间距'}可取 {p.suggested} mm。变更前请先核对锁定项。
            </p>
          )}
        </div>
      ) : (
        <div className="rv-cause">
          {p.kind === 'gap' ? (
            <>
              原名义净距 {(8 - a.land).toFixed(1)} mm，扣除 0.1 mm 安装偏差，计算间隔为 {p.oldRoom} mm。
              {shape ? (
                <>
                  {p.action.manual ? '采用手调值' : '按 0.1 mm 取可保留的最大高度'}，台肩
                  {a.land > b.land ? '降低' : '增高'} {Number(Math.abs(a.land - b.land).toFixed(1))}{' '}
                  mm。单块下接触面由 {Number((4 * a.land).toFixed(1))} 变为{' '}
                  {Number((4 * b.land).toFixed(1))} mm²，承载需复核。
                </>
              ) : (
                '原高度已经满足要求。'
              )}
            </>
          ) : p.kind === 'transfer' ? (
            <>
              每处误差合计 ±{b.budget?.toFixed(4)} mm。原间距允许 ±{a.capacity.toFixed(4)} mm。
              {move ? (
                <>
                  在原可用面内，{p.action.manual ? '按手调间距' : '取满足保持条件的最小间距'}，每块沿 Y
                  {b.spacing > a.spacing ? '向外' : '向内'}移{' '}
                  {Number((Math.abs(b.spacing - a.spacing) / 2).toFixed(2))} mm。需重核配作标记。
                </>
              ) : (
                '原间距足够，继续用原位置。'
              )}
            </>
          ) : (
            <>抽出 8 mm 并计预留，最远到 X {a.space} mm，处在本次许可内。</>
          )}
        </div>
      )}
      <table className="rv-table" aria-label="变更前后">
        <thead>
          <tr>
            <th>对象 · mm</th>
            <th>原版</th>
            <th>{block ? '试算值' : rev ? '复验值' : '建议值'}</th>
          </tr>
        </thead>
        <tbody>
          {[
            ['下台肩高度', a.land, b.land],
            ['间距', a.spacing, b.spacing],
            ['扣偏差后让位', p.oldRoom, rev?.room ?? p.newRoom],
            ['单处误差 ±', a.budget?.toFixed(4), b.budget?.toFixed(4)],
            ['单处允许 ±', a.capacity.toFixed(4), b.capacity.toFixed(4)],
            [
              '单件体积 mm³',
              old.proof.volume.toFixed(2),
              (after?.report.proof.volume ?? volume(b)).toFixed(2),
            ],
          ].map(([title, left, right]) => (
            <tr key={title}>
              <td>{title}</td>
              <td>{left}</td>
              <td className={left !== right ? 'rv-diff' : ''}>{right}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rev && (
        <p className="pr-good">
          两处扫掠净距各 {rev.gaps[0]}、{rev.gaps[1]} mm。已按原工位核回实体与变换。
        </p>
      )}
      {!block && (
        <div className="rv-impact">
          <p>
            {effects[p.effects.block]}定位块定义 · {effects[p.effects.instances]}两个实例的位置
          </p>
          <p>保留基座、安装件、原孔组与性能目标</p>
          <p>
            {effects[p.effects.fit]}两处贴合、工具、取轴与 {b.basis.codes.join('、')} 通道
          </p>
        </div>
      )}
      <details>
        <summary>保持条件与未证项</summary>
        <p>
          孔组中点 X {b.basis.axis}，间距允许上限 {b.maxSpacing} mm。
          {available && (
            <>
              X 预估上界 {upper(available.x)} mm，目标 {b.basis.x} mm。绕 Z 预估上界{' '}
              {upper(available.yaw)}°，目标 {b.basis.yaw}°。
            </>
          )}
        </p>
        <p>仅检查原姿态范围与沿 +X 抽出。实物支撑、夹紧、滑移、形变、校准、制造与复位重复性未证。</p>
        <small>
          父版 {p.fromReceipt.slice(0, 12)}
          {after ? ' · 本版 ' + after.report.receipt.slice(0, 12) : ''}
        </small>
      </details>
    </>
  )
}

export default function Change({ brand, initial, parent, practice, back, current }: Props) {
  const source = current?.result
  const [record, setRecord] = useState<Session | Ticket | undefined>(() =>
    source ? { source: current!.source, setup: source.plan.setup, receipt: source.receipt } : undefined
  )
  const [base, setBase] = useState<SessionView>()
  const [ticket, hold] = useState('')
  const [restored, reopen] = useState<Handoff>()
  const [guide, fit] = useState<{ session: SessionView; saved?: GuideRecord }>()
  const [rig, setRig] = useState<SessionView>()
  const [form, setForm] = useState<Action>(() =>
    blankAction({ gap: 0, lockLand: false, lockSpacing: false })
  )
  const [p, review] = useState<Proposal>()
  const [after, deliver] = useState<SessionView>()
  const [busy, wait] = useState('')
  const [warning, warn] = useState('')
  const [agree, confirm] = useState(false)
  const [before, showBefore] = useState(false)
  const [overlay, ghost] = useState(false)
  const [dim, setDim] = useState<'gap' | 'spacing'>('gap')
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLInputElement>(null)
  const instruction = useRef<HTMLTextAreaElement>(null)
  const old = base?.report ?? source
  const stopped = p?.outcome === 'stop'
  const blocked = !!p?.issues.length
  const complete = !!after
  const present = !!p && !before && !blocked
  const result = present ? after?.report : old
  const plan = present ? p?.plan : old?.plan
  const saved = base ? (JSON.parse(base.record) as Ticket) : undefined
  const end = (saved?.updates.length ?? 0) >= 8
  const title = after ? '变更已复验' : p ? actions[p.outcome] : base ? '这次要改什么' : '接手定位设计'
  useEffect(() => () => active.current?.abort(), [])
  function reset() {
    confirm(false)
    warn('')
    review(undefined)
    deliver(undefined)
    showBefore(false)
    ghost(false)
    panel.current?.scrollTo(0, 0)
  }
  function resume(v: SessionView) {
    reset()
    setBase(v)
    setForm(blankAction(v.control))
    setDim('gap')
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait('')
    confirm(false)
    warn('已停止等待。旧版保留，后台核查可能仍在完成。')
  }
  function select(value: 'gap' | 'spacing') {
    setDim(value)
    if (!p && base && !busy && !form.instruction) {
      setForm({ ...form, instruction: examples[value === 'gap' ? 0 : 1][1] })
      instruction.current?.focus({ preventScroll: true })
    }
  }
  async function read(files: File[]) {
    if (active.current || !files.length) return
    const ctrl = new AbortController()
    active.current = ctrl
    setRecord(undefined)
    hold('')
    reset()
    wait('检查交接记录')
    try {
      if (
        files.length > 2 ||
        files.some(
          (f) =>
            !f.size ||
            f.size > (files.length === 1 ? 49152 : 1048576) ||
            !f.name.toLowerCase().endsWith('.json')
        )
      )
        throw Error('请选择 JSON，单份接手记录限 48 KB，旧版两份各限 1 MB')
      const entries = await Promise.all(
        files.map(async (file) => ({ text: await file.text(), sha: await fingerprint(file) }))
      )
      if (ctrl.signal.aborted) return
      const payload = entries.length === 1 ? JSON.parse(entries[0].text) : null
      if (
        payload?.format === 'cad-design/passage-input-1' ||
        payload?.format === 'cad-design/passage-input-2' ||
        payload?.format === 'cad-design/guide-input-1' ||
        payload?.format === 'cad-design/guide-input-2'
      ) {
        const fields = [{ text: JSON.stringify(payload.record), sha: entries[0].sha }]
        setRecord(loadRecord(fields, !!practice, extract))
        hold(entries[0].text)
      } else setRecord(loadRecord(entries, !!practice, extract))
    } catch (e) {
      if (!ctrl.signal.aborted)
        warn(
          e instanceof Error && !(e instanceof SyntaxError || e instanceof TypeError)
            ? e.message
            : '无法读取交接记录，请检查格式'
        )
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
      }
    }
  }
  async function submit(action = form, run = false) {
    if (active.current || (!base && !record) || (!base && !agree) || (run && (!p || !agree || blocked)))
      return
    const ctrl = new AbortController()
    active.current = ctrl
    warn('')
    wait(!base ? '重建并核对原版' : run ? '复核原版与变更副本' : '分析影响')
    try {
      const url = practice ? '/api/practice/changes' : '/api/projects/support/incoming/joint/changes'
      const pin =
        !base &&
        ticket &&
        ['cad-design/guide-input-1', 'cad-design/guide-input-2'].includes(JSON.parse(ticket).format)
      const path =
        !base && ticket
          ? url.replace(/changes$/, pin ? 'guide/open' : 'passage/open')
          : url + (base ? '' : '/open')
      const res = await fetch(path, {
        method: 'POST',
        signal: ctrl.signal,
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(
          !base
            ? ticket
              ? { parent, ticket, confirmed: agree }
              : { parent, record, confirmed: agree }
            : {
                source: base.source,
                action,
                run: run
                  ? { confirmed: agree, preload: agree, trial: agree, preview: p!.preview }
                  : undefined,
              }
        ),
      })
      const data = await res.json()
      if (ctrl.signal.aborted) return
      if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请核对委托和原记录')
      confirm(false)
      showBefore(false)
      panel.current?.scrollTo(0, 0)
      if (!base && ticket) {
        resume(data.session)
        if (pin) fit({ session: data.session, saved: data })
        else reopen(data)
      } else if (!base) resume(data)
      else if (run) deliver(data)
      else {
        setForm(action)
        review(data)
        setDim(data.kind === 'transfer' ? 'spacing' : 'gap')
        ghost(data.outcome === 'reshape' || data.outcome === 'move')
      }
    } catch (e) {
      if (ctrl.signal.aborted) return
      confirm(false)
      warn(e instanceof Error && !(e instanceof SyntaxError) ? e.message : '核查未完成')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
      }
    }
  }
  function edit() {
    reset()
    setForm({ ...form, veto: '' })
  }
  if (guide)
    return (
      <Guide
        brand={brand}
        practice={practice}
        session={guide.session}
        saved={guide.saved}
        back={() => fit(undefined)}
      />
    )
  if (restored)
    return (
      <Passage
        brand={brand}
        practice={practice}
        saved={restored}
        session={restored.session}
        plan={restored.plan}
        back={() => reopen(undefined)}
      />
    )
  if (rig)
    return <Saddle brand={brand} practice={practice} session={rig} back={() => setRig(undefined)} />
  return (
    <div className="pr-shell at-shell pf-shell lc-shell rv-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>设计变更</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'}
          {base ? ' · 已复验原版 ' + base.report.receipt.slice(0, 8) : ' · 定位结构'}
        </span>
        <div className="pr-actions">
          {base && (
            <button onClick={() => saveRecord(after ?? base)} title="保存下次接手所需的 JSON">
              <Download size={15} />
              接手记录
            </button>
          )}
          <button onClick={back}>
            <ArrowLeft size={15} />
            {current ? '返回定位' : '返回'}
          </button>
        </div>
      </header>
      <div className="pr-body">
        <LocatorView
          initial={base?.initial ?? initial}
          plan={plan}
          result={result}
          compare={present && overlay ? old : undefined}
          dimension={base ? dim : undefined}
          selectDimension={base ? select : undefined}
        />
        <aside className="pr-panel" aria-label="接手与变更">
          <div className="pr-scroll" ref={panel}>
            <fieldset disabled={!!busy}>
              <div className="pr-row">
                <h2>{title}</h2>
                {p && !complete && (
                  <button className="pr-link" onClick={edit}>
                    <Undo2 size={14} />
                    改要求
                  </button>
                )}
              </div>
              {base && (!p || after) && (
                <div className="gd-actions">
                  <button className="sd-entry" onClick={() => setRig(after ?? base)}>
                    设计可拆托架 <ArrowRight size={15} />
                  </button>
                  <button className="sd-entry" onClick={() => fit({ session: after ?? base })}>
                    试配导向销 <ArrowRight size={15} />
                  </button>
                </div>
              )}
              {!base ? (
                <>
                  <p>先核对性能委托、工位版次和两处定位。接手后在副本上试改，原件保留。</p>
                  {!current && (
                    <>
                      <input
                        hidden
                        ref={input}
                        type="file"
                        accept=".json"
                        multiple
                        aria-label="选择定位交接记录"
                        onChange={(e) => {
                          const files = Array.from(e.target.files ?? [])
                          e.target.value = ''
                          void read(files)
                        }}
                      />
                      <button className="rv-file" onClick={() => input.current?.click()}>
                        <FileUp size={16} />
                        {record ? '换一份记录' : '选择接手文件'}
                      </button>
                      <p>
                        选 change.json 或导向、边界记录 reopen.json。旧定位包请解压后同时选 decision.json
                        和 setting.json。
                      </p>
                    </>
                  )}
                  {record && (
                    <div className="pr-change">
                      <h3>
                        {'updates' in record
                          ? '待读回 · ' + record.updates.length + ' 次变更'
                          : '当前定位方案'}
                      </h3>
                      <p>
                        原始台肩 {record.setup.land} mm · 间距 {record.setup.spacing || '自动'} mm
                      </p>
                      <p>
                        {record.setup.authority} · {record.setup.source}
                      </p>
                      {'updates' in record && <p>{record.decision.brief.instruction}</p>}
                      <small>
                        {ticket
                          ? '含边界位姿，接手后需重选原件。'
                          : '以上为原输入。核查完成前不采用旧结论。'}
                      </small>
                    </div>
                  )}
                  <details>
                    <summary>什么会保留</summary>
                    <p>
                      不改基座、安装件、孔组和原性能限值。工位或选案不同时，请从原连接重开。仅复验本机受控资料，不执行文件中的建模命令。
                    </p>
                  </details>
                </>
              ) : p ? (
                <Impact old={base.report} p={p} after={after} />
              ) : (
                <>
                  <p>
                    台肩 {old!.plan.land} mm · 间距 {old!.plan.spacing} mm · 扣偏差后让位{' '}
                    {room(old!.plan.land)} mm
                  </p>
                  <p>
                    保留孔距 {old!.plan.basis.pitch} mm 与 {old!.plan.basis.codes.join('、')}。
                    {base.control.gap > 0 && '已要求让位至少 ' + base.control.gap + ' mm。'}
                  </p>
                  {end ? (
                    <p>已保留八次变更，当前版只读。</p>
                  ) : (
                    <>
                      <label className="rv-input" htmlFor="notice">
                        变更要求
                      </label>
                      <textarea
                        id="notice"
                        ref={instruction}
                        placeholder="例如，台肩让位至少 2.5 mm"
                        value={form.instruction}
                        maxLength={100}
                        onChange={(e) => setForm({ ...form, instruction: e.target.value, manual: '' })}
                      />
                      <div className="pr-samples">
                        {examples.map(([label, text], i) => (
                          <button
                            key={label}
                            onClick={() => {
                              setForm({ ...form, instruction: text, manual: '' })
                              setDim(i === 1 ? 'spacing' : 'gap')
                            }}
                          >
                            {label}
                          </button>
                        ))}
                      </div>
                      <label className="rv-field">
                        要求来源
                        <input
                          maxLength={64}
                          placeholder="部门与变更单号"
                          value={form.owner}
                          onChange={(e) => setForm({ ...form, owner: e.target.value })}
                        />
                      </label>
                      <div className="rv-locks">
                        {(['lockLand', 'lockSpacing'] as const).map((k, i) => (
                          <label key={k}>
                            <input
                              type="checkbox"
                              checked={form[k]}
                              disabled={base.control[k]}
                              onChange={(e) => setForm({ ...form, [k]: e.target.checked })}
                            />
                            {i ? '锁定间距' : '锁定台肩'}
                            {base.control[k] && ' · 已继承'}
                          </label>
                        ))}
                      </div>
                      {form.manual && <p>已保留手调值 {form.manual} mm，改写要求会清除它。</p>}
                    </>
                  )}
                </>
              )}
              {base && history(after ?? base)}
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
                  <LoaderCircle className="spin" size={15} />
                  {busy}
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={13} />
                  停止等待
                </button>
              </div>
            ) : !base ? (
              <>
                <label className="at-agree">
                  <input
                    type="checkbox"
                    checked={agree}
                    disabled={!record}
                    onChange={(e) => confirm(e.target.checked)}
                  />
                  确认在当前工位重新核查原案，仅试算，不改工程。
                </label>
                <button className="primary" disabled={!record || !agree} onClick={() => void submit()}>
                  复验并接手
                  <ArrowRight size={16} />
                </button>
              </>
            ) : !p ? (
              <>
                <small>每次输入一项条件，建议优先保留原件与位置。只解析上方三类要求。</small>
                {!end && (
                  <button
                    disabled={!form.instruction.trim()}
                    className="primary"
                    onClick={() => void submit()}
                  >
                    分析变更影响
                    <ArrowRight size={16} />
                  </button>
                )}
              </>
            ) : (
              <>
                {!stopped && (
                  <div className="pr-row">
                    <div className="pr-options">
                      <button aria-pressed={before} onClick={() => showBefore(true)}>
                        原版
                      </button>
                      <button aria-pressed={!before} onClick={() => showBefore(false)}>
                        {complete ? '变更版' : '建议版'}
                      </button>
                    </div>
                    {p.outcome !== 'keep' && (
                      <label className="rv-check">
                        <input
                          type="checkbox"
                          checked={overlay}
                          disabled={before}
                          onChange={(e) => ghost(e.target.checked)}
                        />
                        叠加原版轮廓
                      </label>
                    )}
                  </div>
                )}
                {after ? (
                  <>
                    <small>记录含变更来源，实物支撑、夹紧与重复性仍待证。原工程未改。</small>
                    <div className="pr-row">
                      <button className="secondary" onClick={() => resume(after)}>
                        继续变更
                      </button>
                      <button className="primary" onClick={() => download(after.report)}>
                        <Download size={16} />
                        下载变更包
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    {p.target && !form.veto && (
                      <div className="pr-row rv-manual">
                        <label>
                          {p.target === 'land' ? '手调台肩 mm' : '手调间距 mm'}
                          <input
                            type="text"
                            inputMode="decimal"
                            maxLength={8}
                            value={form.manual}
                            placeholder={p.suggested == null ? '无解' : String(p.suggested)}
                            onChange={(e) => {
                              setForm({ ...form, manual: e.target.value })
                              confirm(false)
                            }}
                          />
                        </label>
                        <button
                          disabled={form.manual === p.action.manual}
                          className="secondary"
                          onClick={() => void submit()}
                        >
                          重新分析
                        </button>
                      </div>
                    )}
                    {blocked ? (
                      <button className="secondary" onClick={edit}>
                        返回修改
                      </button>
                    ) : form.manual !== p.action.manual ? (
                      <small>手调值尚未分析。采用后将锁定手改尺寸。</small>
                    ) : (
                      <>
                        <label className="at-agree">
                          <input
                            type="checkbox"
                            checked={agree}
                            onChange={(e) => confirm(e.target.checked)}
                          />
                          仅重建试算副本，沿用原临时许可与压靠假设。{form.manual && '手调尺寸将锁定。'}
                        </label>
                        <div className="pr-row">
                          <button
                            className="secondary"
                            onClick={() => void submit({ ...form, veto: 'pending' })}
                          >
                            否决建议
                          </button>
                          <button
                            className="primary"
                            disabled={!agree}
                            onClick={() => void submit(form, true)}
                          >
                            重建变更副本
                            <ArrowRight size={15} />
                          </button>
                        </div>
                      </>
                    )}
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
