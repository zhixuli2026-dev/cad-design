import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ChevronRight, FileUp, FolderOpen, LoaderCircle, Undo2 } from 'lucide-react'
import ShaftScene from './ShaftScene'
import { postPart, readLocalPart, type LocalPart } from './localStep'
import {
  initial,
  inquiry,
  startCommand,
  type Approval,
  type Controls,
  type FirstReport,
  type ProposalView,
} from './startStudy'
import { assertPlan, assertCreated, type Edition } from './recordStudy'
import { titles } from './retainerStudy'
import './stationStart.css'

const messages: Record<string, string> = {
  access: '该端无法安装止挡，请协调定位侧或开放安装空间。',
  short: '测量段扣去两侧边距后，放不下相距 2 mm 的测点。',
  edge: '测点正好压在边缘，没有定位余量。',
  support: '台肩进入支承范围，移动止挡无法消除干涉。',
  order: '考虑误差后，台阶次序无法保证。',
  travel: '所需位置超出工位行程。',
  budget: '叠加尺寸偏差后没有共同窗口。',
  outside: '锁定的外伸超出了可用范围。',
  contact: '实体接触或净空不符合工位要求。',
  adjacent: '两处工具空间重叠或净距不足。',
  wall: '套筒与台面净距不足。',
  floor: '工具没有足够的退出空间。',
  grid: '当前窗口无法容纳可加工的外伸值。',
  diameter: '指定的外圆与工位规格不匹配。',
  height: '支承高度余量不足。',
  range: '测点超出量程。',
}
const sideName = (s: string) => (s === 'left' ? '左端' : '右端')
const mm = (n: number | null) => (n === null ? '—' : Number(n.toFixed(4)) + ' mm')
const driveName = (v: string) => (v === 'together' ? '同时' : '依次')
const errorText = (e: unknown) => (e instanceof Error ? e.message : '工作台暂时无法响应，请重试。')
type Trial = { fields: Controls; view: ProposalView }

export function StartNote({ report: r }: { report: FirstReport }) {
  const a = r.chosen!
  return (
    <section className="wc-note">
      <h2>首版委托与来件</h2>
      <p>
        {r.query.brief || '由工程师选面与确认'} · 本机 STEP {r.query.sha256.slice(0, 12)}
      </p>
      <p>
        局部 +{r.axis} 对齐总装 +Y，测 {r.target?.name}，按{sideName(a.end.side)} {a.end.name} 定位。
        {r.requirements.reach != null ? '本版指定外伸' : '采用建议外伸'} {mm(a.reach)}，定位余量{' '}
        {mm(a.slack)}。
      </p>
      <details>
        <summary>查看当时的取舍</summary>
        <Assessment r={r} />
      </details>
    </section>
  )
}

export function Assessment({ r }: { r: FirstReport }) {
  const a = r.chosen
  if (!a) return null
  const hard = r.requirements.side
  const crit = a.checks.find((x) => x.slack === Math.min(...a.checks.map((q) => q.slack)))
  const other = r.alternatives.find((x) => x.end.key !== a.end.key)!
  const blocked = r.outcome === 'blocked'
  return (
    <div className="st-decision">
      <h2>{blocked ? '需要调整条件' : sideName(a.end.side) + '定位 · 外伸 ' + mm(a.reach)}</h2>
      {blocked ? (
        <p className="wc-bad">{a.issues.map((i) => messages[i] || '需核对工位约束。').join(' ')}</p>
      ) : (
        <p>
          P01、P02 均测 {r.target?.name}。中点 Y {mm(a.y)}，余量{' '}
          <b style={{ whiteSpace: 'nowrap' }}>{mm(a.slack)}</b>。
        </p>
      )}
      {blocked && a.available && a.issues.includes('outside') && (
        <p>该端允许外伸 {a.available.join(' 至 ')} mm。</p>
      )}
      <table>
        <thead>
          <tr>
            <th>定位端</th>
            <th>外伸 mm</th>
            <th>余量 mm</th>
            <th>判断</th>
          </tr>
        </thead>
        <tbody>
          {r.alternatives.map((o) => (
            <tr key={o.end.key} className={o.end.key === a.end.key ? 'st-active' : ''}>
              <th scope="row">
                {o.end.name} · {sideName(o.end.side)}
              </th>
              <td>{o.reach ?? '—'}</td>
              <td>{o.window ? (o.slack ?? '—') : '—'}</td>
              <td>
                {hard && hard !== o.end.side
                  ? '非指定侧'
                  : o.issues.length
                    ? '受阻'
                    : a === o || a.end.key === o.end.key
                      ? hard
                        ? '指定'
                        : '建议'
                      : '备选'}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {hard ? (
        <p>
          按指定的{sideName(hard)}定位。
          {blocked && !other.issues.length ? '另一端可行，变更基准前需确认。' : ''}
        </p>
      ) : (
        !blocked && (
          <p>
            {other.issues.length
              ? '另一端受阻。'
              : a.slack === other.slack
                ? '余量相同，优先短外伸。'
                : '优先保留更大的轴向余量。'}
            两侧安装孔距相同，换侧时需复核装入方向。
          </p>
        )
      )}
      <p>
        套筒 Ø{r.setup.diameter}，{driveName(r.setup.drive)}操作。
        {r.limits.maxDiameter != null ? '当前上限 Ø' + r.limits.maxDiameter + '。' : ''}
        {a.issues.includes('adjacent') &&
          r.setup.drive === 'together' &&
          '保留双工具时需核对小外径套筒能否使用，或协商改为依次操作。'}
        {crit && (
          <>
            {titles[crit.id]}余量 {mm(crit.slack)}。
            {crit.slack === 0 && '刚好达到预留值，先复核实物偏差。'}
          </>
        )}
      </p>
      <details className="wc-evidence">
        <summary>测量、装配与加工依据</summary>
        {a.window && <p>总装 Y 窗口 {a.window.join(' 至 ')} mm。测线在 Y 0 和 2，各留 0.5 mm 边距。</p>}
        {a.geometry && (
          <p>
            端面接触 {+a.geometry.area.toFixed(3)} mm²，测头净距 {mm(a.geometry.contacts.head.gap)}
            。支承交叠 {a.geometry.contacts.seat.volume} mm³。
          </p>
        )}
        {a.axes && (
          <p>
            两颗螺钉位于 X ±6、Y {a.axes[0][1]}、Z 9 mm，杆长 {r.setup.length} mm。
          </p>
        )}
        <p>
          工位预设为 Ø{r.diameter} 支承、立座孔距 22 mm、台面退让 {r.setup.setback} mm、下方净深{' '}
          {r.setup.drop} mm。止挡按两处底孔攻丝考虑。需核实加工与工具可得性。
        </p>
        <p>
          轴向预算按 μm 计。件长 ±{r.budget.part}，安装 ±{r.budget.mount}，加工 ±{r.budget.cut}，靠紧间隙
          0 至 {r.budget.repeat}，测线各 ±{r.budget.beam}，共同平移 ±{r.budget.common}。
        </p>
        <p>未校核夹紧力、变形与测量重复性。仅供设计试算。</p>
      </details>
    </div>
  )
}

function Brief({
  value,
  disabled,
  change,
}: {
  value: string
  disabled: boolean
  change: (v: string) => void
}) {
  return (
    <div className="st-brief">
      <label htmlFor="st-brief">
        测量委托 <span>选填 · 本地解析</span>
      </label>
      <input
        id="st-brief"
        disabled={disabled}
        maxLength={160}
        value={value}
        onChange={(e) => change(e.target.value)}
        placeholder="测 Ø32，左端定位，两把套筒同时操作"
      />
      <details>
        <summary>可用的表达</summary>
        <p>
          用逗号分项。可写“测 L4，左端定位，外伸 17.2，套筒 Ø11.5，同时操作”或“检测
          Ø20，仅从右侧安装，依次操作”。
        </p>
        <p>
          只解析这里列出的任务与限制。写入委托的条件优先保留，要改动请编辑原文。其余条件可以在读件后补充。
        </p>
      </details>
    </div>
  )
}

export default function StationStart({
  brand,
  close,
}: {
  brand: ReactNode
  close: (created?: Edition) => void
}) {
  const [file, setFile] = useState<LocalPart>()
  const [current, setCurrent] = useState<Trial>()
  const [prior, setPrior] = useState<Trial>()
  const [fields, setFields] = useState(initial)
  const [dirty, mark] = useState(false)
  const [confirming, confirm] = useState(false)
  const [accepted, ack] = useState(false)
  const [title, rename] = useState(''),
    [reason, note] = useState(''),
    [todo, pending] = useState('')
  const [retry, store] = useState<Approval>()
  const [busy, progress] = useState(''),
    [error, warn] = useState('')
  const [index, choose] = useState(0),
    [position, place] = useState(true)
  const picker = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])
  const x = current?.view,
    r = x?.report
  const saving = confirming && !!busy
  const review = dirty ? undefined : r
  function clear() {
    active.current?.abort()
    progress('')
    warn('')
    confirm(false)
    ack(false)
    store(undefined)
  }
  function begin(message: string) {
    active.current?.abort()
    const request = new AbortController()
    active.current = request
    progress(message)
    warn('')
    return request.signal
  }
  function update(change: Partial<Controls>) {
    if (confirming) return
    clear()
    mark(true)
    setFields({ ...fields, ...change })
    place(false)
  }
  function undo() {
    const t = dirty ? current : prior
    if (!t) return
    clear()
    setFields(t.fields)
    setCurrent(t)
    mark(false)
    place(true)
    if (!dirty) setPrior(undefined)
  }
  async function compute(selected?: File, values = fields) {
    if (confirming) return
    const reset = !!selected
    const next = reset ? { ...initial, brief: values.brief } : values
    if (reset) {
      setFile(undefined)
      setCurrent(undefined)
      setPrior(undefined)
      choose(0)
      setFields(next)
      rename('')
      note('')
      pending('')
    }
    mark(true)
    ack(false)
    store(undefined)
    place(false)
    const signal = begin(reset ? '读取原件并核对摘要…' : '复核安装方向与尺寸链…')
    try {
      const input = selected ? await readLocalPart(selected, signal) : file
      if (!input || signal.aborted) return
      setFile(input)
      const q = inquiry(input, next, reset ? undefined : r?.basis)
      progress('识别外圆，核对测线、支承与安装空间…')
      const answer = await postPart<ProposalView>('plan', input, signal, q)
      if (signal.aborted) return
      assertPlan(answer, q)
      setPrior(reset ? undefined : current)
      setCurrent({ fields: next, view: answer })
      setFields(next)
      mark(false)
      place(true)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!signal.aborted) warn(errorText(e))
    } finally {
      if (!signal.aborted) progress('')
    }
  }
  function select(face: number) {
    if (!x || confirming || busy) return
    const land = x.workpiece.part.lands.find((l) => l.face === face)
    const end = x.workpiece.part.planes.find((l) => l.face === face)
    if (land?.diameter === r?.diameter && land) update({ target: land.key })
    else if (end && end.side !== 'shoulder') update({ side: end.side })
    else warn('请选择与支承直径一致的外圆或最外端面。')
  }
  async function save() {
    if (!file || !x || !accepted || dirty || r?.outcome !== 'ready' || busy) return
    const signal = begin('重新核算方案，保存首版与原始 STEP…')
    try {
      const cmd = retry ?? startCommand(x, title, reason, todo)
      store(cmd)
      const result = await postPart<{ record: Edition; replayed: boolean }>('create', file, signal, cmd)
      if (signal.aborted) return
      assertCreated(result.record, cmd, x)
      close(result.record)
    } catch (e) {
      if (!signal.aborted) warn(errorText(e) + ' 请原样重试，或返回列表核对是否已保存。')
    } finally {
      if (!signal.aborted) progress('')
    }
  }
  const chosen = dirty ? fields.target : r?.target?.key
  const target = r?.choices.find((l) => l.key === chosen)
  const installed = x && !dirty && position && x.placed
  const status = busy ? (
    <p className="st-status" role="status">
      <LoaderCircle size={16} />
      {busy}
    </p>
  ) : error ? (
    <p role="alert" className="wc-bad">
      {error}
    </p>
  ) : null
  const brief = (
    <Brief disabled={confirming || !!busy} value={fields.brief} change={(brief) => update({ brief })} />
  )
  const pick = () => picker.current?.click()
  const reset = () => {
    clear()
    setCurrent(undefined)
    setPrior(undefined)
    setFile(undefined)
    mark(false)
    setFields(initial)
  }
  const ready = review?.outcome === 'ready'
  return (
    <div className="pr-shell sr-shell co-shell sh-shell wc-shell st-shell">
      <input
        ref={picker}
        aria-label="新建工位的 STEP"
        type="file"
        accept=".step,.stp"
        hidden
        disabled={confirming}
        onChange={(e) => {
          const chosen = e.currentTarget.files?.[0]
          e.currentTarget.value = ''
          if (chosen) void compute(chosen)
        }}
      />
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>新建工位</b>
        <span className="pr-sub">M12 · 两点外圆检测</span>
        <div className="pr-actions">
          <button disabled={saving} onClick={() => close()}>
            <ArrowLeft size={16} />
            工位方案
          </button>
        </div>
      </header>
      {!x || !r || !file ? (
        <main className="st-intake">
          <div>
            <h1>要测哪一段外圆？</h1>
            <p>选一份阶梯轴 STEP。可以先写要求，也可以读入后直接在工件上选面。</p>
            {brief}
            <button
              className="st-open"
              aria-label={file ? '重新选择 STEP' : '选择本机 STEP'}
              aria-describedby="st-file-types"
              type="button"
              onClick={pick}
              onDragOver={(e) => {
                e.preventDefault()
                e.dataTransfer.dropEffect = 'copy'
              }}
              onDrop={(e) => {
                e.preventDefault()
                const files = e.dataTransfer.files
                if (files.length === 1) void compute(files[0])
                else warn('请一次选择一个 STEP 文件。')
              }}
            >
              <FileUp size={26} strokeWidth={1.6} />
              <b>{file ? '重新选择 STEP' : '选择本机 STEP'}</b>
              <span id="st-file-types">
                {file ? file.name : '或拖放到这里 · .stp / .step · 最大 2 MiB'}
              </span>
            </button>
            <p className="st-hint">
              当前支持总长 72 mm、含 Ø20 或 Ø32
              测量段的实心同轴阶梯轴。文件会传给当前工作台服务，确认采纳后保存原件。
            </p>
            {status}
            {file && !busy && (
              <button className="primary st-start" onClick={() => void compute()}>
                重新试算 <ChevronRight size={15} />
              </button>
            )}
          </div>
        </main>
      ) : (
        <div className="pr-body">
          <section className="wc-scene">
            <div className="wc-switch" aria-label="工件位置">
              <button aria-pressed={!installed} onClick={() => place(false)}>
                初始位置
              </button>
              <button
                aria-pressed={!!installed}
                disabled={!x.placed || dirty}
                onClick={() => place(true)}
              >
                靠挡位置
              </button>
            </div>
            <ShaftScene
              data={x.data}
              result={x.result}
              shaft={x.workpiece}
              study={installed || { ...x.centered, target: target ?? null }}
              index={index}
              choose={choose}
              select={select}
              compare={{
                old: false,
                first: true,
                stop: installed ? x.stop : null,
                label: target ? (dirty ? '待复算 ' : '测量段 ') + target.name : '点选测量段',
              }}
            />
          </section>
          <aside className="wc-panel" aria-label="首版工位方案" aria-busy={!!busy}>
            <div className="wc-scroll" ref={panel}>
              <div className="wc-select">
                <b title={file.name}>{file.name}</b>
                <button className="wc-open" disabled={confirming} onClick={pick}>
                  <FolderOpen size={16} />
                  换文件
                </button>
              </div>
              <p className="st-hint">
                总长 {r.length} mm · 局部 +{r.axis} 对齐总装 +Y · {file.sha256.slice(0, 12)}
              </p>
              {brief}
              <h1>
                {r.choices.length > 1
                  ? '确认图样要求的 Ø' + r.diameter + ' 外圆'
                  : '核对 Ø' + r.diameter + ' 测量段'}
              </h1>
              <div className="st-lands">
                {r.choices.map((l) => (
                  <button
                    key={l.key}
                    aria-label={'测量段 ' + l.name}
                    aria-pressed={l.key === chosen}
                    disabled={!!busy || confirming}
                    onClick={() => select(l.face)}
                  >
                    <b>{l.name}</b>
                    <span>
                      {l.low} 至 {l.high} mm
                    </span>
                  </button>
                ))}
              </div>
              {review?.outcome === 'choose' && (
                <p className="st-hint">同径段有多处。按图样选择其中一段，测线落点不能代替测量职责。</p>
              )}
              <fieldset className="st-controls" disabled={confirming || !!busy}>
                <legend>
                  指定条件 <span>仅本版 · 留空按委托或建议</span>
                </legend>
                <label>
                  定位侧
                  <select
                    value={fields.side}
                    onChange={(e) => update({ side: e.target.value as Controls['side'] })}
                  >
                    <option value="">
                      {review?.interpreted.side
                        ? sideName(review.interpreted.side) + ' · 委托'
                        : '按委托或比较'}
                    </option>
                    <option value="left">左端 −Y</option>
                    <option value="right">右端 +Y</option>
                  </select>
                </label>
                <label>
                  工具操作
                  <select
                    value={fields.drive}
                    onChange={(e) => update({ drive: e.target.value as Controls['drive'] })}
                  >
                    <option value="">
                      {review?.interpreted.drive
                        ? driveName(review.interpreted.drive) + ' · 委托'
                        : '按委托或建议'}
                    </option>
                    <option value="separate">依次操作</option>
                    <option value="together">同时操作</option>
                  </select>
                </label>
                <label>
                  外伸 mm
                  {fields.reach
                    ? ' · 指定'
                    : review?.interpreted.reach
                      ? ' · 委托'
                      : review?.chosen?.reach
                        ? ' · 建议'
                        : ''}
                  <input
                    aria-label="锁定外伸"
                    inputMode="decimal"
                    value={fields.reach}
                    onChange={(e) => update({ reach: e.target.value })}
                    placeholder={review?.chosen?.reach != null ? String(review.chosen.reach) : '4 至 20'}
                  />
                </label>
                <label>
                  套筒 Ø
                  {fields.tool
                    ? ' · 指定'
                    : review?.interpreted.tool
                      ? ' · 委托'
                      : review
                        ? ' · 建议'
                        : ''}
                  <input
                    aria-label="指定套筒外径"
                    inputMode="decimal"
                    value={fields.tool}
                    onChange={(e) => update({ tool: e.target.value })}
                    placeholder={review ? String(review.setup.diameter) : '11 至 18'}
                  />
                </label>
              </fieldset>
              {review?.chosen && (
                <>
                  <Assessment r={review} />
                  {installed && (
                    <div className="wc-reading">
                      <h2>沿测线复核</h2>
                      {installed.rays.map((p, i) => (
                        <button
                          key={p.code}
                          className="wc-table"
                          onClick={() => choose(i)}
                          aria-pressed={index === i}
                        >
                          <b>{p.code}</b>
                          <span>
                            {p.name} · Ø{p.diameter}
                          </span>
                          <span>距边 {mm(p.edgeMargin)}</span>
                          <span>量程内</span>
                        </button>
                      ))}
                    </div>
                  )}
                </>
              )}
              {dirty && !busy && <p className="st-hint">条件已变，重新试算后再采纳。图中为初始位置。</p>}
            </div>
            <footer>
              {status}
              {confirming ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault()
                    void save()
                  }}
                >
                  <strong>
                    {r.target?.name} · {r.chosen?.end.name} 定位 · 外伸 {mm(r.chosen!.reach)}
                  </strong>
                  <label>
                    方案名
                    <input
                      value={title}
                      maxLength={48}
                      disabled={!!retry}
                      onChange={(e) => rename(e.target.value)}
                    />
                  </label>
                  <label>
                    设计依据
                    <input
                      value={reason}
                      maxLength={180}
                      placeholder="填写图号、测量分工或评审依据"
                      disabled={!!retry}
                      onChange={(e) => note(e.target.value)}
                    />
                  </label>
                  <label>
                    待确认
                    <input
                      value={todo}
                      maxLength={180}
                      disabled={!!retry}
                      onChange={(e) => pending(e.target.value)}
                    />
                  </label>
                  <label className="st-ack">
                    <input
                      type="checkbox"
                      checked={accepted}
                      disabled={!!retry}
                      onChange={(e) => ack(e.target.checked)}
                    />
                    我确认 +{r.axis} 对齐总装 +Y，图样测量段及定位端正确
                  </label>
                  <p>保存首版和原始 STEP。夹紧力、变形与重复性仍待验证。</p>
                  <div>
                    <button type="button" disabled={saving} onClick={() => (retry ? close() : clear())}>
                      {retry ? '查阅列表' : '返回试算'}
                    </button>
                    <button
                      className="primary"
                      type="submit"
                      disabled={!accepted || !title.trim() || !reason.trim() || saving}
                    >
                      {retry ? '原样重试' : '确认采纳并保存'}
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  {(dirty || prior) && (
                    <button disabled={!!busy} onClick={undo}>
                      <Undo2 size={15} />
                      撤销试改
                    </button>
                  )}
                  <button onClick={reset}>放弃试算</button>
                  {ready ? (
                    <button
                      className="primary"
                      onClick={() => {
                        ack(false)
                        confirm(true)
                        if (!title) rename('Ø' + r.diameter + ' · ' + r.target?.name + ' 外圆检测')
                      }}
                    >
                      采纳为首版
                    </button>
                  ) : (
                    <button
                      className="primary"
                      disabled={!!busy || (!dirty && review?.outcome === 'choose')}
                      onClick={() => void compute()}
                    >
                      试算工位
                    </button>
                  )}
                </>
              )}
            </footer>
          </aside>
        </div>
      )}
    </div>
  )
}
