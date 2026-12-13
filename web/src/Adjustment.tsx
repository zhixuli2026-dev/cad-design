import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  ScanLine,
  Download,
  LockKeyhole,
  Check,
  Save,
  CircleAlert,
  SlidersHorizontal,
} from 'lucide-react'
import type { RecordPair } from './Compare'
import type { Report } from './Incoming'
import { checked } from './ReviewPanel'
import type { Item } from './ReviewPanel'
import { SupportView } from './SupportView'
import { version } from './model'
import type { Relation, Selection, XYZ } from './model'
import './adjustment.css'

const endpoint = '/api/projects/support/incoming/adjust'
const directions = ['+X', '-X', '+Y', '-Y', '+Z', '-Z']
const hardware: Record<string, string> = {
  seat: '支承座',
  base: '基座',
  shaft: '落座轴件',
  guide: '导向座',
  pin: '定位销',
  retracted: '退回的销',
}
type Pair = [number, number]
type Measures = Omit<Report, 'mesh'>
type Row = { id: string; name: string; r: Relation; point: Pair; static?: Relation | null }
type Proposal = {
  offset: number
  pose: Item['placement']
  report: Measures
  proof: string
  minimum: number
  limit: string
  issues: string[]
  eligible: boolean
  gaps: Record<string, number>
}
type Plan = {
  receipt: string
  target: number
  recommended: number | null
  refinement: { from: number; deficit: number; offset: number } | null
  options: Proposal[]
  request: {
    basis: string
    direction: string
    limit: string
    step: string
    instruction: string
    source: string
    permission: string
    manual: string | null
  }
}
const mm = (n: number) => Number(n.toFixed(7)) + ' mm'
function metric(r: Relation, gap?: number) {
  if (r.status === 'interference') return '干涉 ' + r.volume + ' mm³'
  return r.status === 'contact' ? '接触' : mm(gap ?? r.gap)
}
function relationRows(report: Measures): Row[] {
  return [
    ...report.segments.map((r, i) => ({
      id: 'leg-' + i,
      name: '第 ' + (i + 1) + ' 段',
      r,
      point: r.witness?.point ?? r.start,
      static: r.witness,
    })),
    ...Object.entries(report.installed).map(([k, r]) => ({
      id: 'site-' + k,
      name: hardware[k],
      r,
      point: [0, 0] as Pair,
    })),
    ...report.samples.map((r, i) => ({ id: 'sample-' + i, name: '节点 ' + (i + 1), r, point: r.point })),
  ]
}
function obstacle(r: Proposal) {
  const id = r.issues[0] ?? r.limit
  return relationRows(r.report).find((q) => q.id === id)!
}
function explanation(r: Proposal) {
  const q = obstacle(r)
  if (!r.eligible) {
    return (
      q.name + ' · ' + (q.r.status === 'separate' ? '净空 ' + metric(q.r, r.gaps[q.id]) : metric(q.r))
    )
  }
  return r.offset ? '最小净空 ' + mm(r.minimum) : '原位已满足'
}
function download(plan: Plan, pair: RecordPair) {
  const data = { format: 'cad-design/adjustment-1', before: pair.before, after: pair.after, plan }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(
    new Blob([JSON.stringify(data, null, 2) + '\n'], { type: 'application/json' })
  )
  link.download = 'adjust-' + plan.receipt.slice(0, 12) + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10000)
}
async function post(path: string, body: unknown, signal?: AbortSignal) {
  return (
    await checked(
      await fetch(endpoint + path, {
        method: 'POST',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(body),
        signal,
      })
    )
  ).json()
}
const blank = { instruction: '', source: '', direction: '', step: '', limit: '', permission: '' }
type Inputs = typeof blank
function Assignment({
  form,
  set,
  approved,
  approve,
  run,
  busy,
  cancel,
  manual,
}: {
  form: Inputs
  set: (f: Inputs) => void
  approved: boolean
  approve: (v: boolean) => void
  run: () => void
  busy: boolean
  cancel: () => void
  manual: string
}) {
  function field(id: keyof Inputs, title: string, hint: string, numeric = false) {
    return (
      <label>
        {title}
        <input
          value={form[id]}
          placeholder={hint}
          disabled={busy}
          maxLength={numeric ? 12 : 64}
          inputMode={numeric ? 'decimal' : 'text'}
          onChange={(e) => set({ ...form, [id]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <>
      <section className="adj-fields">
        <h3>
          取轴要求 <small>公称净空下限</small>
        </h3>
        {field('instruction', '设计委托', '如 取轴至少留 1 mm')}
        {field('source', '目标来源', '如 工位任务 T01')}
      </section>
      <section className="adj-fields">
        <h3>
          <LockKeyhole size={15} />
          安装位置 <small>{approved ? '限本次试移' : '默认固定'}</small>
        </h3>
        <p>只调整新件安装点。轴件、座体、取轴路径、姿态和其他平移方向锁定。</p>
        <div className="adj-grid">
          <label>
            总装方向
            <select
              value={form.direction}
              disabled={busy}
              onChange={(e) => set({ ...form, direction: e.target.value })}
            >
              <option value="">锁定</option>
              {directions.map((d) => (
                <option key={d}>{d}</option>
              ))}
            </select>
          </label>
          {field('limit', '上限 mm', '如 2', true)}
          {field('step', '步距 mm', '如 0.5', true)}
        </div>
        {field('permission', '调整许可来源', '如 布置确认 M02')}
        <small>
          从原位逐步试到上限，最多 6 个非零位置。{manual && '另查手动位置 ' + manual + ' mm。'}
        </small>
        <label className="cmp-confirm">
          <input
            type="checkbox"
            checked={approved}
            disabled={busy || Object.values(form).some((v) => !v.trim())}
            onChange={(e) => approve(e.target.checked)}
          />
          已确认新件沿{form.direction || '所选方向'}在
          {form.limit ? ' 0 至 ' + form.limit + ' mm' : '许可范围'}内可连续调整
        </label>
        {busy ? (
          <button className="secondary incoming-wide" onClick={cancel}>
            取消试算
          </button>
        ) : (
          <button className="primary incoming-wide" disabled={!approved} onClick={run}>
            <ScanLine size={16} />
            生成并验证位置
          </button>
        )}
      </section>
    </>
  )
}
export function Adjustment({
  record,
  brand,
  onExit,
}: {
  record: RecordPair
  brand: ReactNode
  onExit: () => void
}) {
  const { before, after, state, result } = record
  const current = result.after
  const [cpu, setCpu] = useState(false)
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const [form, update] = useState(blank)
  const [approved, approve] = useState(false)
  const [manual, typeOffset] = useState('')
  const [plan, setPlan] = useState<Plan>()
  const [active, select] = useState(0)
  const [key, locate] = useState('')
  const [local, focus] = useState(false)
  const [outline, reveal] = useState(true)
  const [busy, wait] = useState(false)
  const [saving, saveBusy] = useState(false)
  const [title, name] = useState('')
  const [saved, stored] = useState<Item>()
  const [confirm, ask] = useState(false)
  const [error, fail] = useState('')
  const controller = useRef<AbortController | null>(null)
  const operation = useRef({ key: '', id: '' })
  const panel = useRef<HTMLElement>(null)
  const selected = plan?.options[active]
  const winner = plan && plan.recommended !== null ? plan.options[plan.recommended] : undefined
  const report = selected?.report ?? current
  const rows = relationRows(report)
  const worst = selected
    ? obstacle(selected)
    : (rows.find((q) => q.r.status === 'interference') ??
      rows.find((q) => q.r.status === 'contact') ??
      rows[0])
  const row = rows.find((q) => q.id === key) ?? worst
  const motion = !row.id.startsWith('site-')
  const blocked = (row.static ?? row.r).status !== 'separate' && row.static !== null
  const base = after.placement
  const pose = selected?.pose ?? base
  const shift: XYZ = [pose.x - base.x, pose.y - base.y, pose.z - base.z]
  const bounds = report.bounds.map((n, i) =>
    i < 3 ? Math.min(n, current.bounds[i]) : Math.max(n, current.bounds[i])
  )
  const moving = !!selected?.offset
  const distance = moving ? form.direction + ' ' + mm(selected.offset) : '新件原位'
  const showOutline = moving && outline
  const changed = plan && manual.trim() !== (plan.request.manual ?? '')
  function cancel() {
    controller.current?.abort()
    controller.current = null
    wait(false)
    fail('已取消本次试算。')
  }
  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape' && busy) cancel()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [busy])
  function choose(i: number) {
    select(i)
    locate('')
    ask(false)
    stored(undefined)
    fail('')
    focus(false)
  }
  function edit() {
    setPlan(undefined)
    choose(0)
    approve(false)
    typeOffset('')
    panel.current?.scrollTo(0, 0)
  }
  async function run(extra = manual) {
    if (!approved || busy || saving) return
    const ctl = new AbortController()
    controller.current = ctl
    wait(true)
    fail('')
    ask(false)
    stored(undefined)
    try {
      const request = {
        ...form,
        comparison: {
          before: before.ref,
          after: after.ref,
          base: state.revision,
          reference: record.reference,
          sameDatum: true,
        },
        basis: result.basis,
        authorized: approved,
        manual: extra.trim() || null,
      }
      const data: Plan = await post('', request, ctl.signal)
      if (ctl.signal.aborted || controller.current !== ctl) return
      if (
        data.request.basis !== result.basis ||
        data.options.some((r) => r.pose.base !== state.revision || r.pose.sha256 !== current.sha256)
      )
        throw Error('比对依据变化，请重新比对。')
      setPlan(data)
      choose(data.recommended ?? data.options.length - 1)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!ctl.signal.aborted) fail(e instanceof Error ? e.message : '试算未完成')
    } finally {
      if (controller.current === ctl) wait(false)
    }
  }
  async function keep() {
    if (saving || busy || !plan || !moving || !selected.eligible || !title.trim() || changed || !confirm)
      return
    saveBusy(true)
    fail('')
    try {
      const signature = JSON.stringify([title, active, plan.receipt])
      if (operation.current.key !== signature)
        operation.current = { key: signature, id: crypto.randomUUID() }
      const reply = await post('/save', {
        request: plan.request,
        receipt: plan.receipt,
        selected: active,
        confirmed: true,
        title,
        operation: operation.current.id,
      })
      if (reply.item.proof !== selected.proof || reply.item.parent?.id !== record.after.ref.id)
        throw Error('无法核对回执，请查评估记录。')
      stored(reply.item)
      ask(false)
    } catch (e) {
      fail(e instanceof Error ? e.message : '未能核对保存结果，请查看评估记录。')
    } finally {
      saveBusy(false)
    }
  }
  return (
    <div className="shell seats incoming compare adj">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <button className="seat-back" onClick={onExit} disabled={saving}>
          <ArrowLeft size={16} />
          返回比对
        </button>
        <b>新件避让</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          {plan ? (
            <button
              className="secondary"
              disabled={!!changed || busy}
              onClick={() => download(plan, record)}
            >
              <Download size={15} />
              导出试算
            </button>
          ) : (
            <span>Ø32 · 试算</span>
          )}
        </div>
      </header>
      <main className="incoming-main">
        <SupportView
          part={state.instances[32]}
          boundary={state.boundary}
          selection={selection}
          onSelect={setSelection}
          onCpu={setCpu}
          installed
          onToggle={() => {}}
          sample={0}
          obstacle={false}
          incoming={{
            mesh: current.mesh,
            bounds,
            hardware: state.stop,
            released: motion || row.id === 'site-retracted',
            conflict: blocked ? row.id : '',
            reveal: false,
            layers: {
              chunks: [{ mesh: current.mesh, color: blocked ? 0xe47741 : 0x248c9c, shift }],
              outlines: showOutline ? [current.mesh] : [],
              local,
            },
          }}
          motion={
            !local && motion
              ? { points: current.station.points, position: row.point, blocked }
              : undefined
          }
        >
          <div className="incoming-view">
            <strong>
              {distance} · {local ? '局部' : '工位'}
            </strong>
            <span>新件原点 ({[pose.x, pose.y, pose.z].join(', ')}) mm</span>
            {showOutline && <span>紫色虚线 · 原位轮廓</span>}
            {!local && (
              <>
                <span>
                  {row.name}
                  {motion && ' · 轴移 Y ' + row.point[0] + '，Z ' + mm(row.point[1])}
                </span>
                <span>
                  {row.static === null
                    ? '未找到复现点，显示段首'
                    : (row.static ? '此处静态 · ' : '') + metric(row.static ?? row.r)}
                </span>
              </>
            )}
          </div>
          <div className="cmp-controls">
            <div className="cmp-switch">
              <button aria-pressed={!local} onClick={() => focus(false)}>
                工位
              </button>
              <button aria-pressed={local} onClick={() => focus(true)}>
                局部
              </button>
            </div>
            {moving && (
              <div className="cmp-switch">
                <button aria-pressed={outline} onClick={() => reveal(!outline)}>
                  原位轮廓
                </button>
              </div>
            )}
          </div>
        </SupportView>
        <aside ref={panel} aria-label="避让试算">
          <section className="adj-origin">
            <div className="incoming-inline">
              <h2>{after.title}</h2>
              {plan && (
                <button className="incoming-text" onClick={edit} disabled={busy || saving}>
                  <SlidersHorizontal size={14} /> 修改条件
                </button>
              )}
            </div>
            <p>
              {before.issue} → {after.issue} · 加料 {result.added} mm³ · 减料 {result.removed} mm³
            </p>
            <p>
              新件原位 ({[base.x, base.y, base.z].join(', ')}) mm ·{' '}
              {current.station.target ? '工位下限 ' + mm(current.station.target) : '直升 64 mm'}
            </p>
            {plan && (
              <details>
                <summary>
                  取轴 ≥ {plan.target} mm · {form.direction} 可调至 {form.limit} mm
                </summary>
                <p>
                  {form.instruction} · {form.source}
                </p>
                <p>
                  许可来源 {form.permission} · 搜索步距 {form.step} mm
                </p>
                <p>轴件、座体、取轴路径、其他自由度及原件均固定。</p>
              </details>
            )}
          </section>
          {!plan || !selected ? (
            <Assignment
              form={form}
              set={(f) => {
                update(f)
                approve(false)
                fail('')
              }}
              approved={approved}
              approve={approve}
              run={() => void run()}
              busy={busy}
              cancel={cancel}
              manual={manual}
            />
          ) : (
            <>
              <section className={'adj-answer ' + (winner ? '' : 'adj-none')} role="status">
                <h3>
                  {winner ? <Check size={17} /> : <CircleAlert size={16} />}
                  {winner
                    ? winner.offset
                      ? '建议沿 ' + form.direction + ' 移动 ' + mm(winner.offset)
                      : '建议保留原位'
                    : '已查位置均未达标'}
                </h3>
                <p>
                  {winner
                    ? '已查 ' +
                      plan.options.length +
                      ' 个位置，' +
                      (winner.offset ? '其中这个位置达标且移动最少。' : '原位已满足安装和取轴要求。') +
                      '整段最小净空 ' +
                      mm(winner.minimum) +
                      '。' +
                      (winner.minimum === plan.target ? '刚好达到下限，未留偏差余量。' : '')
                    : '已查 ' +
                      plan.options.length +
                      ' 个离散位置。可在许可范围内补点核查，或协调硬点。'}
                </p>
                {plan.refinement && !changed && (
                  <p className="adj-probe">
                    移动 {mm(plan.refinement.from)} 时净空还差 {mm(plan.refinement.deficit)}。
                    <button
                      className="incoming-text"
                      disabled={busy || saving}
                      onClick={() => {
                        const extra = plan
                          .refinement!.offset.toFixed(7)
                          .replace(/0+$/, '')
                          .replace(/\.$/, '')
                        typeOffset(extra)
                        void run(extra)
                      }}
                    >
                      补查 {mm(plan.refinement.offset)}
                    </button>
                  </p>
                )}
              </section>
              <section className="adj-table">
                <h3>
                  位置对照 <small>相对原位 · {form.direction} · mm</small>
                </h3>
                {plan.options.map((r, i) => (
                  <button
                    className="adj-row"
                    key={i}
                    disabled={saving || busy}
                    aria-pressed={active === i}
                    onClick={() => choose(i)}
                  >
                    <b>{r.offset || '原位'}</b>
                    <span className={r.eligible ? 'adj-pass' : 'adj-fail'}>{explanation(r)}</span>
                    <small>{plan.recommended === i ? '推荐' : r.eligible ? '可选' : '未通过'}</small>
                  </button>
                ))}
                <div className="adj-manual">
                  <label>
                    补查位移 mm
                    <input
                      inputMode="decimal"
                      maxLength={12}
                      value={manual}
                      disabled={busy || saving}
                      onChange={(e) => {
                        typeOffset(e.target.value)
                        fail('')
                        ask(false)
                      }}
                      placeholder={'大于 0，至 ' + form.limit}
                    />
                  </label>
                  {busy ? (
                    <button className="secondary" onClick={cancel}>
                      取消试算
                    </button>
                  ) : (
                    <button
                      className="secondary"
                      disabled={saving || !changed}
                      onClick={() => void run()}
                    >
                      重新试算
                    </button>
                  )}
                </div>
                {changed && (
                  <p className="adj-alert">补点已改，上方仍为上次结果。重算后才能导出或另存。</p>
                )}
              </section>
              <section className="adj-details">
                <h3>
                  当前查看 · {distance}
                  <small>{selected.eligible ? '满足公称条件' : '未通过'}</small>
                </h3>
                <p>
                  {explanation(selected)}
                  {selected.eligible && ' · ' + worst.name + ' 限制取轴'}
                </p>
                {selected.issues.some((k) => k.startsWith('site-')) && (
                  <p>安装未分离。即使取轴满足净空，也不能推荐。</p>
                )}
                {selected.report.segments.some((s) => s.status === 'interference') &&
                  selected.report.samples.every((p) => p.status === 'separate') && (
                    <p>检查节点均分离，途中干涉。</p>
                  )}
                {saved ? (
                  <p className="adj-pass" role="status">
                    已另存「{saved.title}」，可在评估记录中重开。未采用。
                  </p>
                ) : (
                  moving &&
                  selected.eligible &&
                  !changed &&
                  (confirm ? (
                    <div className="adj-fields">
                      <label>
                        评估名称
                        <input
                          value={title}
                          maxLength={48}
                          onChange={(e) => name(e.target.value)}
                          disabled={saving}
                        />
                      </label>
                      <p>保留新件原件、来源、许可条件和所选位置。关联「{after.title}」，不改工位。</p>
                      <div className="incoming-inline">
                        <button className="secondary" onClick={() => ask(false)} disabled={saving}>
                          返回试算
                        </button>
                        <button
                          className="primary"
                          disabled={!title.trim() || saving}
                          onClick={() => void keep()}
                        >
                          {saving ? '复算并保存…' : '确认另存'}
                        </button>
                      </div>
                    </div>
                  ) : (
                    <button
                      className="secondary adj-action"
                      disabled={busy || saving}
                      onClick={() => {
                        name((after.issue + ' 避让 ' + distance).slice(0, 48))
                        ask(true)
                      }}
                    >
                      <Save size={14} />
                      另存当前评估
                    </button>
                  ))
                )}
              </section>
            </>
          )}
          {error && <p role="alert">{error}</p>}
          {plan && selected && (
            <section className="adj-checks">
              <h3>
                逐项复核<small>点选回到三维</small>
              </h3>
              {rows.map((q) => (
                <button
                  key={q.id}
                  className="adj-row"
                  aria-pressed={row.id === q.id}
                  onClick={() => {
                    locate(q.id)
                    focus(false)
                  }}
                >
                  <span>{q.name}</span>
                  <span>
                    {q.id.startsWith('sample-') ? 'Y ' + q.point[0] + ' · Z ' + q.point[1] : ''}
                  </span>
                  <span className={selected.issues.includes(q.id) ? 'adj-fail' : ''}>
                    {metric(q.r, selected.gaps[q.id])}
                  </span>
                </button>
              ))}
            </section>
          )}
          <p className="incoming-note">
            本地几何试算。安装对象均须分离，取轴按未舍入距离判断。试移会改变测量位置，请复核测量功能、夹爪、安装与公差。
          </p>
        </aside>
      </main>
      <footer>
        <span className="foot-left">
          <span className="dot" />
          {cpu ? 'CPU 显示' : 'WebGL 2'}
          <i />
          总装坐标系
        </span>
        <span className="foot-hint">
          拖动旋转 <i /> Shift + 拖动平移 <i /> 滚轮缩放
        </span>
        <span className="foot-right">
          未采用
          <i />
          mm
        </span>
      </footer>
    </div>
  )
}
