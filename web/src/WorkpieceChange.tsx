import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowLeft, Undo2, Download, RefreshCw, FolderOpen } from 'lucide-react'
import { api } from './practiceData'
import { assertComparison, assertAdoption, amendmentFor, type Edition } from './recordStudy'
import { ReachImpact } from './ReachPanel'
import { samples, type Land, type Study } from './shaftStudy'
import ShaftScene from './ShaftScene'
import type { Assessment, Incoming, Query, Review } from './replacementStudy'
import { postPart, readLocalPart, type LocalPart } from './localStep'
import './workpiece.css'

const labels: Record<Incoming, string> = {
  ...samples,
  translated: '退刀槽轴 · 局部原点平移',
  local: '本机 STEP',
}
const views = ['原方案', '新件原位', '调整后'] as const
type View = (typeof views)[number]
const num = (s: number) => String(+s.toFixed(5))
const mm = (s: number) => num(s) + ' mm'
const warning = (e: unknown) => (e instanceof Error ? e.message : '评估未完成。请核对数据后重试。')
const caption: Record<Study['support']['state'], string> = {
  seated: '落座',
  unsupported: 'Y 0 处无公称支承',
  interference: '台肩侵入支承',
  edge: '贴边',
  floating: '悬空',
}

export function ChangeNote({ value: r }: { value: Review }) {
  const p = r.proposal!
  return (
    <section className="wc-note">
      <h2>工件换版 · {labels[r.query.sample]}</h2>
      {r.query.sample === 'local' && (
        <p>
          已保存原始 STEP · {r.query.sha256.slice(0, 12)} · 局部 +{r.query.axis} 对齐总装 +Y
        </p>
      )}
      <p>
        测量段 {r.original.target?.name} → {r.current.target?.name}，定位端 {r.original.end.name} →{' '}
        {r.current.end.name}。
        {p.rebuild.length
          ? '重建止挡，外伸 ' + num(r.reach) + ' → ' + mm(p.reach)
          : '原止挡沿用，外伸 ' + mm(r.reach)}
        。固定点 A、B 不动。
      </p>
      <p>
        工件中点 Y {num(r.original.center[1])} → {mm(p.y)}。定位余量 {mm(p.slack)}。止挡接触面积{' '}
        {num(r.before.area)} → {num(p.geometry.area)} mm²。
      </p>
      <details>
        <summary>对照工件与原位风险</summary>
        <p>
          原件 <code>{r.old.sha256}</code>
        </p>
        <p>
          换入 <code>{r.new.sha256}</code>
        </p>
        <p>
          {caption[r.current.support.state]}。原位{' '}
          {r.current.rays.map((x) => x.code + ' → ' + (x.name ?? '边界')).join('，')}。确认段后，
          {r.limits?.window ? '允许中点 Y ' + r.limits.window.join(' 至 ') + ' mm' : '待协调'}。
        </p>
      </details>
    </section>
  )
}

function Reading({
  study: s,
  exact,
  index,
  choose,
}: {
  study: Study
  exact: Review['after']
  index: number
  choose: (i: number) => void
}) {
  const d = exact.contacts
  return (
    <section className="wc-reading">
      <div className="wc-table">
        <span>测点</span>
        <span>首个外圆</span>
        <span>距目标边</span>
        <span>量程</span>
      </div>
      {s.rays.map((row, i) => (
        <button
          type="button"
          key={row.code}
          className="wc-table"
          onClick={() => choose(i)}
          aria-label={'查看测点 ' + row.code}
          aria-pressed={index === i}
        >
          <span>{row.code}</span>
          <span>
            {row.name ? row.name + ' · Ø' + row.diameter : row.hit === 'edge' ? '交界处' : '未命中'}
          </span>
          <span className={row.edgeMargin !== null && row.edgeMargin < 0.5 ? 'wc-bad' : ''}>
            {row.edgeMargin === null ? '待选段' : mm(row.edgeMargin)}
          </span>
          <span>{!row.range ? '未判定' : row.range.state === 'inside' ? '范围内' : '超限'}</span>
        </button>
      ))}
      <p className={s.support.state !== 'seated' ? 'wc-bad' : ''}>
        支承 · {caption[s.support.state]}
        {d.seat.status === 'interference' ? '，交叠 ' + num(d.seat.volume) + ' mm³' : ''}
      </p>
      <p>
        测头间隙 {mm(d.head.gap)}，相邻件 {mm(d.neighbor.gap)}。止挡接触 {num(exact.area)} mm²。
      </p>
    </section>
  )
}

function Advice({ r }: { r: Review }) {
  const p = r.proposal,
    bound = r.limits
  const entry = r.current.target
  if (r.outcome === 'same') return <p>原件字节一致，保持原方案。无需另存。</p>
  if (r.outcome === 'choose')
    return (
      <p>
        {r.changes.length ? '先确认新版图样要求。' : '局部原点不同，装到工位后轮廓一致。'}
        {r.choices.length > 1 ? '同径段有多处。测线落点只能说明几何位置。' : '仍需确认测量段及端面。'}
      </p>
    )
  if (!p || !p.geometry.ok)
    return (
      <p className="wc-bad">
        {bound?.reason === 'short' && entry
          ? '测量段长 ' +
            mm(entry.high - entry.low) +
            '，扣掉两侧各 0.5 mm 后小于两束间距 2 mm。移动止挡也无法满足，需协调测量任务。'
          : '测量、支承、行程或实体接触条件无法同时满足。请协调工位与工件条件。'}
      </p>
    )
  if (r.outcome === 'fixing')
    return <p className="wc-bad">固定研究仍有未解决项。先回原方案解决工具、接合或装卸问题。</p>
  return (
    <>
      <p>
        {p.rebuild.length
          ? '原位不能覆盖要求。止挡外伸 ' + num(r.reach) + ' → ' + mm(p.reach) + '，需重建止挡。'
          : '原位满足几何条件。保留止挡外伸 ' + mm(r.reach) + '。'}
        螺钉 A、B 和固定点不动。
      </p>
      <p>
        允许中点 Y {bound?.window?.join(' 至 ')} mm。{p.rebuild.length ? '调整后' : '原位'} Y {mm(p.y)}
        ，定位余量 {mm(p.slack)}。
      </p>
      <p>基座、立座与测头保持。端面接触、夹紧力与实物偏差仍需核实。</p>
    </>
  )
}

function Evidence({ r }: { r: Review }) {
  const p = r.proposal
  return (
    <details className="wc-evidence">
      <summary>尺寸链、装配坐标与依据</summary>
      <p>
        原件局部中点 ({r.old.center.join(', ')})，新版 ({r.new.center.join(', ')})。装配按轴向 +Y
        对正，同一定位侧，尺寸单位 mm。
      </p>
      <p>
        原方案工件中点 Y {r.original.center[1]}，止挡外伸 {r.reach}。紧固点 X、Y 为{' '}
        {r.axes.map((v) => '(' + v.join(', ') + ')').join('、')}。套筒 Ø{r.setup.diameter}，杆长{' '}
        {r.setup.length}。
      </p>
      <p>原位总装变化区间</p>
      {r.changes.length ? (
        r.changes.map((d) => (
          <p key={d.y[0]}>
            Y {d.y.join(' 至 ')}　Ø{d.old} → Ø{d.new}
          </p>
        ))
      ) : (
        <p>对齐后无外径变化。</p>
      )}
      {r.limits && (
        <>
          <p>
            原位定位余量 {r.limits.slack === null ? '待协调' : mm(r.limits.slack)}。边距下限 0.5
            mm。负值表示超过边界。
          </p>
          {[r.limits.extremes, p?.extremes].map(
            (v, j) =>
              v && (
                <div key={j}>
                  <b>{j ? '复算后' : '原位'} · 两处边距</b>
                  {v.map((e, i) => (
                    <p key={i}>
                      {['名义', '负向极限', '正向极限', '装入'][i]}　Y {num(e.y)}　
                      {e.edges.map(num).join(' / ')} mm
                    </p>
                  ))}
                </div>
              )
          )}
        </>
      )}
      <p>
        原件 <code>{r.old.sha256}</code>
      </p>
      <p>
        新版 <code>{r.new.sha256}</code>
      </p>
    </details>
  )
}

function download(x: Assessment) {
  const file = new Blob([JSON.stringify({ report: x.report, fingerprint: x.fingerprint }, null, 2)], {
    type: 'application/json',
  })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(file)
  a.download = 'M12-' + x.report.query.sample + '-' + x.fingerprint.slice(0, 10) + '.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 3000)
}

export default function WorkpieceChange({
  brand,
  base,
  close,
}: {
  brand: ReactNode
  base: Edition
  close: (x?: Edition) => void
}) {
  const [sample, setSample] = useState<Incoming>(
    base.dependencies.sample.endsWith('revision.step') ? 'groove' : 'revision'
  )
  const filePicker = useRef<HTMLInputElement>(null)
  const [local, setLocal] = useState<LocalPart>()
  const [aligned, align] = useState(false)
  const [first, start] = useState<Assessment>()
  const [answer, commit] = useState<Assessment>()
  const [target, pick] = useState<Land>()
  const [view, show] = useState<View>('新件原位')
  const [index, choose] = useState(0)
  const [error, fail] = useState('')
  const [busy, wait] = useState('')
  const [hint, tell] = useState('')
  const [title, name] = useState(base.title)
  const [reason, note] = useState('')
  const [todo, pending] = useState(base.todo)
  const [saving, setSaving] = useState(false)
  const [amendment, explain] = useState('')
  const active = useRef<AbortController | null>(null)
  const attempt = useRef({ id: '', key: '' })
  const panel = useRef<HTMLDivElement>(null)
  const x = answer ?? first,
    r = x?.report
  function reset() {
    commit(undefined)
    pick(undefined)
    show('新件原位')
    fail('')
    tell('')
    setSaving(false)
    note('')
    explain('')
  }
  async function inspect(replacement: Incoming, land?: Land, file?: File, near = false) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    fail('')
    tell('')
    if (land && answer) {
      commit(undefined)
      show('新件原位')
      explain('')
      note('')
    }
    if (!land) {
      start(undefined)
      reset()
      setSample(replacement)
      align(false)
      if (file || replacement !== 'local') setLocal(undefined)
      attempt.current = { id: '', key: '' }
    }
    wait(
      file
        ? '核对文件、单位与工位原件…'
        : land
          ? '复算极限位置、支承和工具…'
          : '重读两份 STEP，核对原位干涉…'
    )
    try {
      const selected = file ? await readLocalPart(file, c.signal) : local
      if (c.signal.aborted) return
      if (file) setLocal(selected)
      const selection =
        land && first
          ? { basis: first.report.new.basis, target: land.key, end: first.report.current.end.key }
          : null
      let q: Query
      if (replacement === 'local') {
        if (!selected || (selection && !aligned)) throw Error('请重新选择文件并确认安装方向。')
        q = {
          base: base.ref,
          sample: 'local',
          sha256: selected.sha256,
          size: selected.raw.size,
          axis: selection && first ? first.newPart.part.axis : null,
          selection,
        }
      } else {
        q = { base: base.ref, sample: replacement, selection }
      }
      if (near) q.strategy = 'nearest'
      const y =
        q.sample === 'local'
          ? await postPart<Assessment>('compare', selected, c.signal, q)
          : await api<Assessment>('/records/compare', c.signal, q)
      if (c.signal.aborted) return
      assertComparison(base, q, y)
      if (land) {
        commit(y)
        show(y.report.outcome === 'rebuild' ? '调整后' : '新件原位')
      } else start(y)
      panel.current?.scrollTo(0, 0)
    } catch (e) {
      if (!c.signal.aborted) fail(warning(e))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  useEffect(() => {
    void inspect(sample)
    return () => active.current?.abort()
  }, [])
  function select(face: number) {
    if (!first || view === '原方案' || busy || saving) return
    const land = first.newPart.part.lands.find((l) => l.face === face)
    if (!land || land.diameter !== base.diameter) {
      reset()
      tell(
        land
          ? '该处为 Ø' + land.diameter + '，任务指定 Ø' + base.diameter + '。请改选外圆。'
          : '安装侧沿用原方案。请点选公称外圆。'
      )
      return
    }
    if (land.key !== target?.key) {
      reset()
      pick(land)
    }
  }
  async function accept(event: FormEvent) {
    event.preventDefault()
    if (!answer || busy || !saving) return
    const hard = answer.report.impact?.requiresChange
    if (hard && !amendment.trim()) return
    const body = {
      query: answer.report.query,
      expected: answer.fingerprint,
      ...(hard
        ? { decision: 'amend-reach', amendment: amendmentFor(answer.report, amendment) }
        : { decision: 'adopt' }),
      title: title.trim(),
      reason: reason.trim(),
      todo: todo.trim(),
    }
    const key = JSON.stringify(body)
    if (attempt.current.key !== key) attempt.current = { key, id: crypto.randomUUID() }
    const cmd = { ...body, operation: attempt.current.id }
    const c = new AbortController()
    active.current = c
    wait('核对原版和新版，保存变更…')
    fail('')
    try {
      const data =
        cmd.query.sample === 'local'
          ? await postPart<{ record: Edition }>(hard ? 'amend' : 'adopt', local, c.signal, cmd)
          : await api<{ record: Edition }>(hard ? '/records/amend' : '/records/adopt', c.signal, cmd)
      if (c.signal.aborted) return
      assertAdoption(base, answer, data.record, cmd)
      close(data.record)
    } catch (e) {
      if (!c.signal.aborted) fail(warning(e))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  const old = view === '原方案',
    revised = view === '调整后'
  const scene = x && (old ? x.oldStudy : revised ? x.nextStudy : x.newStudy)
  const measured = r && (old ? r.before : revised ? r.proposal?.geometry : r.after)
  const hard = !!r?.impact?.requiresChange
  const canAdopt = r && (r.outcome === 'keep' || r.outcome === 'rebuild')
  const heading = !r
    ? '核对原位'
    : r.outcome === 'same'
      ? '与原件一致'
      : r.outcome === 'choose'
        ? r.after.contacts.seat.status === 'interference'
          ? '台肩与支承干涉'
          : r.choices.length > 1
            ? '确认新版图样测量段'
            : '确认新版测量段'
        : (
            {
              keep: '止挡可以沿用',
              rebuild: '需重建止挡',
              blocked: '需要协调工位',
              fixing: '先解决固定条件',
            } as const
          )[r.outcome]
  const actual = scene && (old ? scene.target : target)
  return (
    <div className="pr-shell sr-shell co-shell sh-shell wc-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>工件换版</b>
        <span className="pr-sub">
          {base.title} · 第 {base.revision} 版
        </span>
        <div className="pr-actions">
          {x && (
            <button disabled={!!busy} onClick={() => download(x)}>
              <Download size={15} />
              评估记录
            </button>
          )}
          <button disabled={saving && !!busy} onClick={() => close()}>
            <ArrowLeft size={15} />
            返回原版
          </button>
        </div>
      </header>
      <div className="pr-body">
        <section className="wc-scene">
          <div className="wc-switch" aria-label="对照位置">
            {views.map((v) => (
              <button
                key={v}
                aria-pressed={v === view}
                disabled={!x || (v === '调整后' && r?.outcome !== 'rebuild')}
                onClick={() => show(v)}
              >
                {v}
              </button>
            ))}
          </div>
          {x && scene ? (
            <ShaftScene
              data={x.data}
              result={x.result}
              shaft={old ? x.oldPart : x.newPart}
              study={actual ? { ...scene, target: actual } : scene}
              index={index}
              choose={choose}
              select={select}
              compare={{
                old,
                stop: revised ? x.proposedStop! : x.stop,
                changes: revised ? undefined : x.report.changes,
                label: old
                  ? '原测量段 ' + base.land
                  : target
                    ? (answer ? '复核 ' : '待确认 ') + target.name
                    : '点选新件外圆',
              }}
            />
          ) : (
            <div className="wc-pending">{busy || '尚未取得有效的装配对照。'}</div>
          )}
        </section>
        <aside className="wc-panel" aria-label="换版评估" aria-busy={!!busy}>
          <div className="wc-scroll" ref={panel}>
            <div className="wc-select">
              <label htmlFor="wc-file">换入工件</label>
              <select
                id="wc-file"
                disabled={!!busy || saving}
                value={sample}
                onChange={(e) => void inspect(e.target.value as Incoming)}
              >
                {sample === 'local' && (
                  <option disabled value="local">
                    本机 STEP
                  </option>
                )}
                {(Object.keys(labels) as Incoming[])
                  .filter((k) => k !== 'local')
                  .map((k) => (
                    <option key={k} value={k}>
                      Ø{base.diameter} · {labels[k]}
                    </option>
                  ))}
              </select>
              <input
                ref={filePicker}
                type="file"
                hidden
                aria-label="本机 STEP 文件"
                accept=".step,.stp"
                disabled={saving}
                onChange={(e) => {
                  const file = e.currentTarget.files?.[0]
                  e.currentTarget.value = ''
                  if (file) void inspect('local', undefined, file)
                }}
              />
              <button
                className="wc-open"
                type="button"
                disabled={saving}
                aria-label="选择本机 STEP"
                title="选择工位用的单实体阶梯轴，毫米制，最大 2 MiB"
                onClick={() => filePicker.current?.click()}
              >
                <FolderOpen size={16} />
                {sample === 'local' ? '重选文件' : '本机 STEP'}
              </button>
            </div>
            {sample === 'local' && local && (
              <section className="wc-local" aria-label="本机工件">
                <div>
                  <b title={local.name} dir="auto">
                    {local.name}
                  </b>
                  <span title={local.sha256}>{local.sha256.slice(0, 12)}</span>
                </div>
                {first && r ? (
                  <>
                    <p>
                      总长 {mm(first.newPart.part.length)} · 局部 +{first.newPart.part.axis} 对齐总装 +Y
                      · {r.current.end.name} 靠 {r.current.end.side === 'left' ? '−Y' : '+Y'} 侧
                    </p>
                    {r.outcome !== 'same' && (
                      <label>
                        <input
                          type="checkbox"
                          checked={aligned}
                          disabled={!!busy || !!answer || saving}
                          onChange={(e) => align(e.currentTarget.checked)}
                        />
                        确认此安装方向与图样相符
                      </label>
                    )}
                  </>
                ) : (
                  <p>需独立毫米制 STEP，单实体阶梯轴，最大 2 MiB。</p>
                )}
              </section>
            )}
            {r && x && scene && measured && (
              <>
                <h1>{heading}</h1>
                <ReachImpact
                  report={r}
                  disabled={saving || !!busy}
                  change={(near) => void inspect(sample, target, undefined, near)}
                />
                {r.outcome === 'rebuild' && r.control ? (
                  <p>基座、立座与测头保持。靠紧与装配条件仍需实物复核。</p>
                ) : (
                  <Advice r={r} />
                )}
                {r.outcome === 'rebuild' && base.start?.report.requirements.reach != null && (
                  <p className="wc-bad">
                    首版指定外伸 {mm(r.reach)}。新版需调整这项尺寸，请先确认变更许可。
                  </p>
                )}
                <div className="wc-meta">
                  原测量段 {base.land} · {base.datum} → 新端面 {r.current.end.name} ·{' '}
                  {r.current.end.side === 'left' ? '−Y' : '＋Y'} 侧不变
                </div>
                {r.outcome !== 'same' && (
                  <div className="wc-options">
                    {r.choices.map(({ land: l, hits, overlap }) => (
                      <button
                        key={l.key}
                        aria-pressed={target?.key === l.key}
                        disabled={!!busy || saving}
                        aria-label={'选择新版 ' + l.name}
                        onClick={() => {
                          show('新件原位')
                          selectNew(l)
                        }}
                      >
                        <b>
                          {l.name}　Ø{l.diameter}
                        </b>
                        <span>原段重合 {mm(overlap)}</span>
                        <span>{hits.length ? hits.join('、') : '原位未命中'}</span>
                      </button>
                    ))}
                  </div>
                )}
                {hint && (
                  <p role="status" className="wc-bad">
                    {hint}
                  </p>
                )}
                <h2>
                  {view} · 中点 Y {mm(scene.request.offset)}
                </h2>
                <Reading study={scene} exact={measured} index={index} choose={choose} />
                <Evidence r={r} />
              </>
            )}
          </div>
          <footer>
            {busy && <p role="status">{busy}</p>}
            {error && (
              <p role="alert" className="wc-bad">
                {error}
              </p>
            )}
            {!busy && !x && (sample !== 'local' || !!local) && (
              <button onClick={() => void inspect(sample)}>
                <RefreshCw size={15} />
                重新核实
              </button>
            )}
            {r && !saving && (
              <>
                {answer && (
                  <button disabled={!!busy} onClick={reset}>
                    <Undo2 size={15} />
                    撤销试改
                  </button>
                )}
                {!answer && r.outcome !== 'same' && (
                  <button
                    className="primary"
                    disabled={!target || !!busy || (sample === 'local' && !aligned)}
                    onClick={() => void inspect(sample, target)}
                  >
                    {target
                      ? '确认 ' + target.name + ' 与 ' + r.current.end.name + '，复算'
                      : '先选择新版外圆'}
                  </button>
                )}
                {canAdopt && (
                  <button className="primary" disabled={!!busy} onClick={() => setSaving(true)}>
                    {hard ? '变更硬点并换件…' : '采纳换件…'}
                  </button>
                )}
                <button disabled={!!busy} onClick={() => close()}>
                  不采纳
                </button>
              </>
            )}
            {saving && (
              <form onSubmit={accept}>
                <b>
                  保留第 {base.revision} 版，追加第 {base.revision + 1} 版
                  {sample === 'local' && '并保存 STEP 原件'}
                </b>
                {r?.outcome === 'rebuild' && base.start?.report.requirements.reach != null && (
                  <section className="wc-local">
                    <label>
                      <input type="checkbox" required disabled={!!busy} />
                      确认新版允许改变首版指定的外伸尺寸
                    </label>
                  </section>
                )}
                {hard && r?.proposal && (
                  <>
                    <label>
                      硬点变更依据
                      <input
                        type="text"
                        placeholder="协调结论、接口编号等"
                        value={amendment}
                        maxLength={180}
                        required
                        disabled={!!busy}
                        onChange={(e) => explain(e.target.value)}
                      />
                    </label>
                    <label className="reach-ack">
                      <input type="checkbox" disabled={!!busy} required />
                      确认将外伸硬点从 {r.reach} 改为 {r.proposal.reach} mm，新版继续锁定
                    </label>
                  </>
                )}
                <label>
                  方案名称
                  <input
                    autoFocus={!hard}
                    disabled={!!busy}
                    required
                    maxLength={48}
                    value={title}
                    onChange={(e) => name(e.target.value)}
                  />
                </label>
                <label>
                  测量段依据
                  <input
                    disabled={!!busy}
                    required
                    maxLength={180}
                    placeholder="填写图样要求或测量任务依据"
                    value={reason}
                    onChange={(e) => note(e.target.value)}
                  />
                </label>
                <label>
                  待确认事项
                  <input
                    disabled={!!busy}
                    maxLength={180}
                    value={todo}
                    onChange={(e) => pending(e.target.value)}
                  />
                </label>
                <div>
                  <button
                    type="button"
                    disabled={!!busy}
                    onClick={() => {
                      setSaving(false)
                      explain('')
                      fail('')
                    }}
                  >
                    取消
                  </button>
                  <button
                    className="primary"
                    type="submit"
                    disabled={!!busy || !reason.trim() || !title.trim() || (hard && !amendment.trim())}
                  >
                    {hard ? '确认变更并保存' : '确认采纳并保存'}
                  </button>
                </div>
              </form>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
  function selectNew(l: Land) {
    if (l.key !== target?.key) {
      reset()
      pick(l)
    }
  }
}
