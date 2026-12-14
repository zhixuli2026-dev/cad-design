import { useState, useRef, useEffect, useMemo, type ReactNode } from 'react'
import { ArrowLeft, Download, FileUp, LoaderCircle, Square } from 'lucide-react'
import Datum from './Datum'
import type { Adoption, Position, Scan } from './datumData'
import LocatorView from './LocatorView'
import type { XYZ } from './model'
import type { Pose } from './scene'
import type { SessionView } from './changeData'
import { fingerprint } from './practiceData'
import { download } from './locatorData'
import { assembly } from './saddleLayers'
import { frame, crossbar, type Trial, type Spec } from './saddleData'
import {
  axes,
  decimal,
  recall,
  task,
  header,
  placement,
  instant,
  part,
  why,
  exportTicket,
  type Form,
  type Handoff,
  type Combined,
  type Preview,
  type Encounter,
} from './passageData'
import './passage.css'

type Props = {
  session: SessionView
  plan: Spec
  brand: ReactNode
  practice?: boolean
  original?: Trial
  saved?: Handoff
  back: () => void
}
function mid(zone: number[]): XYZ {
  return [0, 1, 2].map((i) => (zone[i] + zone[i + 3]) / 2) as XYZ
}

function Markers({
  pose,
  select,
  focus,
  labels,
}: {
  pose: Pose
  select: (n: number) => void
  focus: number
  labels: string[]
}) {
  const [w, h] = pose.viewport
  if (pose.probe?.length !== labels.length) return null
  const marks = pose.probe.map(([x, y], i) => {
    const end = i === 2 ? w * 0.76 : w * 0.22
    const row = Math.min(h - 60, Math.max(68, h * [0.7, 0.32, 0.43][i]))
    return { x, y, end, row, text: labels[i], color: i === 2 ? '#983449' : '#175799' }
  })
  return (
    <>
      <svg className="pr-probe" viewBox={'0 0 ' + pose.viewport.join(' ')} aria-hidden="true">
        {pose.reveal && (
          <path d={pose.reveal} fill="none" stroke="#17406c" strokeWidth="1.4" strokeDasharray="5 4" />
        )}
        {marks.map(({ x, y, end, row, color }, i) => (
          <g key={i}>
            <path d={`M${x} ${y} L${end} ${row}`} stroke="white" strokeWidth="4" />
            <path d={`M${x} ${y} L${end} ${row}`} stroke={color} strokeWidth="1.4" />
            <circle cx={x} cy={y} r={i === focus ? 5 : 3} fill="white" stroke={color} strokeWidth="2" />
          </g>
        ))}
      </svg>
      {marks.map(({ end, row, text }, i) => (
        <button
          key={i}
          className={'rv-dim' + (i === 2 ? ' ps-ro' : '')}
          aria-pressed={i === focus}
          style={{ left: (end / w) * 100 + '%', top: (row / h) * 100 + '%' }}
          onClick={() => select(i)}
        >
          {text}
        </button>
      ))}
    </>
  )
}
const stage = { seat: '压靠', withdraw: '退出', grip: '合拢', release: '松指' }
const format = (x: number) => +x.toFixed(4)
function Incident({ evt, jump, label }: { evt: Encounter; jump: (t: number) => void; label: string }) {
  const hit = evt.pose
  return (
    <div className="ps-inc">
      <button className="pr-link" onClick={() => jump(instant(evt))}>
        {label} · {stage[evt.phase]} {evt.ties.map(part).join('、')}
      </button>
      <div>从该段起点走 {evt.progress.map((v) => +v.toFixed(6)).join(' – ')} mm 首触</div>
      {hit ? (
        <div>
          复查位 X 位移 {format(hit.x)}，单指张开 {format(hit.open)} mm。
          {hit.status === 'interference' ? '交叠 ' + hit.volume + ' mm³' : '接触'}
          {hit.zone && <> · 交叠区中心 {mid(hit.zone).map(format).join(' / ')} mm</>}
        </div>
      ) : (
        <span>仅定位接触区间，未取得静态交叠证据。</span>
      )}
    </div>
  )
}
function Findings({ item, jump }: { item: Preview; jump: (n: number) => void }) {
  const { before: b, after: a, candidate: p, negotiate: n } = item
  const title =
    item.mode === 'check'
      ? why[b.state]
      : item.advice === 'keep'
        ? '可以保留原宽'
        : item.advice === 'resize'
          ? item.request.manual
            ? '手调可行'
            : '建议收窄托翼'
          : item.advice === 'blocked'
            ? b.exit?.phase === 'release'
              ? '松指空间不足'
              : b.state === 'margin'
                ? '收窄仍缺余量'
                : '收窄也无法退出'
            : item.request.locked
              ? '原宽锁定，需协商'
              : '当前手调未通过'
  return (
    <>
      <div className="pr-row">
        <h2>{title}</h2>
        <small>只核运动</small>
      </div>
      {b.width !== a.width && (
        <strong className="ps-measure">
          {b.width} → {a.width} mm
        </strong>
      )}
      {item.proposed != null && b.width !== item.proposed && (
        <p>
          按 0.1 mm 试算，最大可保留 {item.proposed} mm。
          {a.width !== b.width && (
            <>
              当前两侧各收 {format((b.width - a.width) / 2)} mm，托底各 {p.bearing} mm²，单侧余边{' '}
              {p.edge} mm。
            </>
          )}
        </p>
      )}
      <table className="rv-table" aria-label="装卸间隙对照">
        <thead>
          <tr>
            <th>全程 · mm</th>
            <th>原宽</th>
            {a.width !== b.width && <th>试案</th>}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>公称间隙</td>
            <td>{format(b.nominal)}</td>
            {a.width !== b.width && <td>{format(a.nominal)}</td>}
          </tr>
          <tr>
            <td>扣偏差后</td>
            <td>{format(b.minimum)}</td>
            {a.width !== b.width && <td>{format(a.minimum)}</td>}
          </tr>
          <tr>
            <td>要求 ≥ {item.gap}</td>
            <td className={b.fails.length ? 'sd-bad' : ''}>{why[b.state]}</td>
            {a.width !== b.width && (
              <td className={a.fails.length ? 'sd-bad' : 'pr-good'}>{why[a.state]}</td>
            )}
          </tr>
        </tbody>
      </table>
      {a.fails.length > 0 && <p className="pr-warn">仍受限 · {a.fails.map(part).join('、')}</p>}
      {n && (
        <p className="pr-warn">
          仅供协商。宽 {n.atWidth} mm 时，请设备组评估边界沿 Y {n.shift > 0 ? '+' : ''}
          {n.shift} mm 的单向让位。{n.previous} mm 仍受 {part(n.blockedBy)}{' '}
          限制。未移动原件，其他配合待核。
        </p>
      )}
      {b.hull.status !== 'separate' && b.state === 'clear' && (
        <p className="pr-good">总外包盒报警，按各段实体扫掠仍有净空。可保留原宽。</p>
      )}
      <p>
        原宽公称间隙 · 落座 {format(b.endpoints.seat.gap)}，退出 {format(b.endpoints.pulled.gap)}，松指后{' '}
        {format(b.endpoints.handoff.gap)} mm。
      </p>
      {b.exit && <Incident evt={b.exit} label="定位原版退出" jump={jump} />}
      {b.entry && <Incident evt={b.entry} label="定位原版交入" jump={jump} />}
      <details>
        <summary>扫掠与余量怎么算</summary>
        <p>
          工装沿 X 直走 8 mm，退出后两指沿 Y 各开 3 mm。交入按反向核对。按每个实体截面沿行程连续检查，沿
          X 预留 ±{p.guard} mm，Y、Z 各 ±0.1 mm。接触和干涉都记间隙 0。虚线为原宽。
        </p>
        <p>
          仅在对称收窄内找解。协商量取两侧沿 Y 继续远离都不会再挡住的较小值，步长 0.01
          mm。未搜索中间空隙和其他方向。
        </p>
      </details>
    </>
  )
}

function Readback({ r }: { r: Combined }) {
  const proof = r.passage
  return (
    <>
      <div className="pr-row">
        <h2>装卸几何已复验</h2>
        <small>试装副本</small>
      </div>
      <p className="pr-good">
        托翼 {r.plan.width} mm，扣偏差后至少 {format(proof.review.after.minimum)}{' '}
        mm。已核对原工位、紧固工具、取轴路径和两条测线。
      </p>
      <details>
        <summary>工位与边界余量</summary>
        <table className="rv-table">
          <tbody>
            {Object.entries({ ...proof.checks, ...proof.channels }).map(([k, v]) => (
              <tr key={k}>
                <td>{part(k)}</td>
                <td>{v.lower.toFixed(4)} mm</td>
              </tr>
            ))}
          </tbody>
        </table>
        <small>复验摘要 {proof.receipt.slice(0, 12)}</small>
      </details>
      <p>下载包内含 reopen.json。接手需另备同一份 STEP 原件。</p>
      <button className="pr-link" onClick={() => exportTicket(r)}>
        单独下载接手记录
      </button>
    </>
  )
}
export default function Passage({ session, plan, brand, practice, original, saved, back }: Props) {
  const [form, edit] = useState<Form>(() => recall(saved?.request))
  const [file, choose] = useState<File>()
  const [sheet, open] = useState<{ scan: Scan; seed: Position }>()
  const [accepted, align] = useState<Adoption>()
  const [manual, free] = useState(false)
  const [requested, request] = useState(false)
  const requiresDatum = (!!saved?.datum || requested) && !manual && !accepted
  const [review, analyse] = useState<Preview>()
  const [signed, sign] = useState<Combined>()
  const [message, warn] = useState('')
  const [busy, wait] = useState('')
  const [agree, confirm] = useState(false)
  const [replacing, replace] = useState(false)
  const [before, show] = useState(true)
  const [veto, reject] = useState(false)
  const [t, move] = useState(13)
  const [focus, select] = useState(1)
  const active = useRef<AbortController | null>(null)
  const panel = useRef<HTMLDivElement>(null)
  const control = useRef<HTMLInputElement>(null)
  const url = practice ? '/api/practice/passage' : '/api/projects/support/incoming/joint/passage'
  const b = session.report.plan.basis
  const compare = !!review && review.after.width !== plan.width
  const p = !before && review ? review.candidate : plan
  const checkOnly = review?.mode === 'check' || form.instruction === '只检查装卸'
  const allowed =
    !!review && !checkOnly && !veto && review.after.state === 'clear' && (!compare || !before)
  const target = before ? review?.before : review?.after
  const at = frame(t)
  const event = [review?.before.exit, review?.before.entry].find(
    (e) => e && Math.abs(instant(e) - t) < 1e-6
  )
  const zone = event?.pose?.zone
  const geometry = useMemo(() => {
    const layers = assembly(session, p, before ? original : signed, t, false)
    const { x, opening } = frame(t)
    const points: XYZ[] = [
      [p.origin[0] + p.depth + x, -p.width / 2, 20],
      [b.skin, session.report.plan.origins[0][1] - 2, 34],
      [p.origin[0] + 2 + x, 6 + opening, 46],
    ]
    if (review) {
      points[2] = zone ? mid(zone) : mid(review.boundary.bounds)
      layers.chunks.push({ mesh: review.mesh, color: 0xae4962 })
      if (!before && compare) {
        layers.outlines.push(crossbar(plan))
        layers.outlineShift = [x, 0, 0]
      }
    }
    layers.probe = points
    return layers
  }, [before, compare, p, plan, session, review, t, original, signed, zone, b])
  useEffect(() => () => active.current?.abort(), [])
  function update(d: Partial<Form>) {
    if (busy) return
    edit((f) => ({ ...f, ...d }))
    warn('')
    confirm(false)
    reject(false)
    sign(undefined)
    analyse(undefined)
    show(true)
  }
  function jump(u: number) {
    move(u)
    show(true)
    select(2)
    confirm(false)
  }
  function cancel() {
    active.current?.abort()
    active.current = null
    wait('')
    confirm(false)
    warn('停止等待，原案保留。后台核查可能仍在完成。')
  }
  function detach(drop = false) {
    align(undefined)
    free(drop)
    request(false)
    update({})
  }
  async function locate() {
    if (active.current || !file) return
    const ctrl = new AbortController()
    active.current = ctrl
    warn('')
    wait('识别来件与工位基准')
    try {
      const hash = await fingerprint(file)
      if (saved && !replacing && saved.request.pose.sha256 !== hash)
        throw Error('摘要与接手原件不一致。请重新选择，或明确按新边界核对。')
      const pose = placement(form, session.source, plan, b.revision, hash).pose
      const res = await fetch(url + '/datum', {
        method: 'POST',
        signal: ctrl.signal,
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Cad-Intent': 'local-workbench',
          'X-Cad-Placement': header({
            source: session.source,
            pose,
            reference: saved?.datum?.reference,
          }),
        },
        body: file,
      })
      const scan = await res.json()
      if (ctrl.signal.aborted) return
      if (!res.ok)
        throw Error(typeof scan.detail === 'string' ? scan.detail : '无法提取基准，请核对边界件和工位。')
      if (scan.part?.sha256 !== hash || !scan.fixed || !scan.mesh || !scan.basis)
        throw Error('基准与当前边界不一致')
      request(true)
      free(false)
      open({ scan, seed: pose })
    } catch (err) {
      if (!ctrl.signal.aborted)
        warn(err instanceof Error && !(err instanceof SyntaxError) ? err.message : '读取未完成')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
      }
    }
  }
  async function send(run = false) {
    if (active.current || !file || requiresDatum || (run && (!review || !allowed || !agree))) return
    const ctrl = new AbortController()
    active.current = ctrl
    warn('')
    wait(run ? '复验工位、实体、通道与装卸' : '核对边界与两段运动')
    try {
      const hash = await fingerprint(file)
      if (saved && !replacing && saved.request.pose.sha256 !== hash)
        throw Error('摘要与接手原件不一致。请重新选择，或明确按新边界核对。')
      const req = {
        ...placement(form, session.source, plan, b.revision, hash),
        alignment: accepted?.binding,
        reference: accepted?.reference,
      }
      const res = await fetch(url, {
        method: 'POST',
        signal: ctrl.signal,
        headers: {
          'Content-Type': 'application/octet-stream',
          'X-Cad-Intent': 'local-workbench',
          'X-Cad-Placement': header(
            run
              ? { ...req, run: { preview: review!.preview, confirmed: true, trial: true, grip: true } }
              : req
          ),
        },
        body: file,
      })
      const data = await res.json()
      if (ctrl.signal.aborted) return
      if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请检查原件、位姿与许可')
      if (run) {
        if (
          data.passage?.review?.preview !== review?.preview ||
          data.state !== 'conditional' ||
          !data.archive ||
          !data.ticket
        )
          throw Error('复验未对应当前预览')
        sign(data)
        show(false)
      } else {
        if (data.boundary?.sha256 !== hash || !data.mesh || data.request.parent !== plan.preview)
          throw Error('边界摘要或原案不一致')
        analyse(data)
        show(true)
        select(2)
        move(data.before.exit ? instant(data.before.exit) : 13)
      }
      panel.current?.scrollTo(0, 0)
    } catch (err) {
      if (!ctrl.signal.aborted)
        warn(err instanceof Error && !(err instanceof SyntaxError) ? err.message : '核查未完成，请重试')
    } finally {
      if (active.current === ctrl) {
        active.current = null
        wait('')
        confirm(false)
      }
    }
  }
  function field(k: Exclude<keyof Form, 'locked'>, text: string, max = 8, numeric = true) {
    return (
      <label>
        {text}
        <input
          type="text"
          aria-label={text}
          value={form[k]}
          maxLength={max}
          inputMode={numeric ? 'decimal' : 'text'}
          onChange={(e) => update({ [k]: e.target.value })}
        />
      </label>
    )
  }
  if (sheet && file)
    return (
      <Datum
        brand={brand}
        url={url}
        source={session.source}
        base={session.initial.base}
        scan={sheet.scan}
        seed={sheet.seed}
        previous={saved?.datum}
        lastPose={saved?.datum ? saved.request.pose : undefined}
        file={file.name}
        owner={form.owner}
        edition={form.edition}
        accepted={accepted}
        back={() => open(undefined)}
        adopt={(v) => {
          align(v)
          update(Object.fromEntries(axes.map((k) => [k, decimal(v.target[k])])))
          open(undefined)
        }}
      />
    )
  const marks = [
    '托翼 ' + p.width + ' mm',
    '定位硬点',
    review ? (zone ? '原版冲突' : '边界件') : '夹持许可',
  ]
  function context() {
    if (focus === 0)
      return (
        <>
          仅允许托翼沿 Y 对称收窄至 {plan.minWidth} mm。厚度 {plan.depth} mm，抓柄与托底位置不动。
        </>
      )
    if (focus === 1)
      return (
        <>
          工位 R{b.revision} · {b.codes.join('、')} 孔距 {b.pitch} mm。两块间距 {plan.spacing} mm，台肩{' '}
          {plan.land} mm。原孔组、安装件、两处定位均不改。
        </>
      )
    if (review)
      return (
        <>
          {form.owner} · {form.edition} · 只读。
          {zone
            ? '原版交叠区中心 ' + mid(zone).map(format).join(' / ') + ' mm。'
            : '总装坐标，位置与方向需现场确认。'}
        </>
      )
    return (
      <>
        {plan.inputs.owner} · X ≤ {plan.limit}，Y ±{plan.inputs.side}，Z ≤ {plan.inputs.top}{' '}
        mm。夹指与顶面止挡受控。
      </>
    )
  }
  const motion = (
    <>
      <div className="pr-row sd-motion">
        <div className="pr-options">
          {(
            [
              [0, '交入'],
              [11, '落座'],
              [21, '拔出'],
              [24, '松指'],
            ] as const
          ).map(([n, label]) => (
            <button key={n} aria-pressed={t === n} onClick={() => move(n)}>
              {label}
            </button>
          ))}
          {review?.before.exit && (
            <button onClick={() => jump(instant(review.before.exit!))}>原版首阻</button>
          )}
        </div>
        <strong>
          +X {format(at.x)} · 单指 {format(at.opening)} mm
        </strong>
      </div>
      <input
        type="range"
        aria-label="装卸动作进度"
        min="0"
        max="24"
        step="any"
        value={t}
        onChange={(e) => move(+e.target.value)}
      />
      <div className="sd-line">
        <b>
          {at.stage[1]} · {p.width} mm
        </b>
        {event && before
          ? '原版首触附近'
          : target
            ? '全程 · ' + why[target.state] + (compare && !before ? ' · 虚线为原宽' : '')
            : '尚未分析现场边界'}
      </div>
    </>
  )
  return (
    <div className="pr-shell at-shell pf-shell lc-shell rv-shell sd-shell ps-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>装卸核查</b>
        <span className="pr-sub">
          {practice ? '合成练习' : '项目只读'} · 工位 R{b.revision}
        </span>
        <div className="pr-actions">
          <button onClick={back}>
            <ArrowLeft size={15} />
            {saved ? '返回变更' : '返回托架'}
          </button>
        </div>
      </header>
      <div className="pr-body">
        <LocatorView
          initial={session.initial}
          plan={session.report.plan}
          result={session.report}
          rig={{
            layers: geometry,
            boundary: !!review,
            blocked: false,
            strip: motion,
            draw: (pose) => <Markers pose={pose} focus={focus} labels={marks} select={select} />,
          }}
        />
        <aside className="pr-panel" aria-label="现场边界核查">
          <div className="pr-scroll" ref={panel}>
            <fieldset disabled={!!busy}>
              {review ? (
                <>
                  {signed && before && compare && (
                    <p className="pr-warn">正在查看原宽，切回已复验的试案后可下载。</p>
                  )}
                  {signed ? <Readback r={signed} /> : <Findings item={review} jump={jump} />}
                  {signed && (
                    <details>
                      <summary>原版与运动依据</summary>
                      <Findings item={review} jump={jump} />
                    </details>
                  )}
                  <div className="sd-focus" aria-live="polite">
                    {context()}
                  </div>
                  <details>
                    <summary>来源、许可与总装矩阵</summary>
                    <p>
                      {form.owner} · {form.edition} · {review.boundary.faces} 面 ·{' '}
                      {review.boundary.volume} mm³
                    </p>
                    <p className="ps-hash">SHA-256 {review.boundary.sha256}</p>
                    <p>
                      局部范围 {review.boundary.local.join(' / ')}
                      <br />
                      总装范围 {review.boundary.bounds.join(' / ')} mm
                    </p>
                    <table className="rv-table" aria-label="局部到总装变换">
                      <tbody>
                        {[0, 1, 2].map((i) => (
                          <tr key={i}>
                            {review.boundary.matrix.slice(i * 4, i * 4 + 4).map((v, j) => (
                              <td key={j}>{format(v)}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    <p>按列向量换到总装系，最后一列为平移 mm。全精度保存在包内。</p>
                    <p>
                      {plan.inputs.owner} · 许可 X ≤ {plan.limit}，Y ±{plan.inputs.side}，Z ≤{' '}
                      {plan.inputs.top} mm。{session.report.plan.setup.authority} ·
                      原孔组与两处定位固定。
                    </p>
                    <p>委托 · {form.instruction}</p>
                  </details>
                </>
              ) : (
                <>
                  <div className="pr-row">
                    <h2>{saved ? '重核现场边界' : '带入现场边界'}</h2>
                    <small>原件只读</small>
                  </div>
                  <p>一件毫米制 STEP 实体，限 2 MiB。先查运动，确认后复验整个工位。</p>
                  {saved && (
                    <>
                      <p>
                        上次摘要 {saved.request.pose.sha256.slice(0, 12)} · 需重选原件，旧结论未沿用。
                      </p>
                      <label className="rv-check">
                        <input
                          type="checkbox"
                          checked={replacing}
                          onChange={(e) => {
                            detach()
                            replace(e.target.checked)
                            update({ edition: e.target.checked ? '' : saved.request.edition })
                          }}
                        />
                        按新边界核对
                      </label>
                    </>
                  )}
                  <input
                    type="file"
                    hidden
                    aria-label="选择边界 STEP"
                    accept=".stp,.step"
                    ref={control}
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      e.target.value = ''
                      if (!f) return
                      detach()
                      choose(undefined)
                      if (!f.size || f.size > 2097152 || !/\.ste?p$/i.test(f.name))
                        warn('请选择 2 MiB 以内的 STEP 实体')
                      else choose(f)
                    }}
                  />
                  <button className="rv-file" onClick={() => control.current?.click()}>
                    <FileUp size={16} />
                    {file ? '更换边界件' : '选择边界 STEP'}
                  </button>
                  {file && (
                    <p className="ps-hash">
                      {file.name} · {file.size} B
                    </p>
                  )}
                  <div className="sd-grid">
                    {field('owner', '边界来源', 64, false)}
                    {field('edition', '来件版次', 32, false)}
                  </div>
                  {file && (
                    <button className="rv-file dt-start" onClick={() => void locate()}>
                      {accepted ? '复核基准' : '按基准定位'}
                    </button>
                  )}
                  {accepted ? (
                    <p className="dt-notice">
                      已采用{' '}
                      {accepted.binding.pairs.map((p) => 'P' + p.part + '→B' + p.base).join(' · ')}
                      。装卸待查。
                    </p>
                  ) : requiresDatum ? (
                    <p className="pr-warn">当前为初始摆放。请核对基准并重新确认。</p>
                  ) : null}
                  <p>先绕固定 X、Y、Z 轴旋转，再平移到总装系。</p>
                  <fieldset disabled={!!accepted} className="ps-axes">
                    {axes.map((k) => (
                      <div key={k}>
                        {field(k, k.toUpperCase() + (k.length === 1 ? ' mm' : ' °'), 16)}
                      </div>
                    ))}
                  </fieldset>
                  {(accepted || requiresDatum) && (
                    <button className="pr-link" onClick={() => detach(true)}>
                      放弃基准，手填位姿
                    </button>
                  )}
                  {practice && !accepted && !requiresDatum && (
                    <div className="pr-samples">
                      <button
                        onClick={() =>
                          update({
                            owner: '总装',
                            edition: 'R1',
                            x: '47',
                            y: '13.35',
                            z: '19',
                            rx: '0',
                            ry: '0',
                            rz: '0',
                          })
                        }
                      >
                        填直梁位姿
                      </button>
                      <button
                        onClick={() =>
                          update({
                            owner: '总装',
                            edition: 'R2',
                            x: '48.2',
                            y: '7',
                            z: '30',
                            rx: '0',
                            ry: '0',
                            rz: '90',
                          })
                        }
                      >
                        填缺口梁位姿
                      </button>
                    </div>
                  )}
                  {field('instruction', '设计委托', 96, false)}
                  <div className="pr-samples">
                    <button onClick={() => update({ instruction: task })}>允许收窄</button>
                    <button onClick={() => update({ instruction: '只检查装卸', manual: '' })}>
                      只检查装卸
                    </button>
                  </div>
                  <div className="sd-grid">
                    {field('clearance', '最小净空 mm')}
                    {!form.locked && !checkOnly && field('manual', '手调总宽 mm')}
                  </div>
                  <label className="rv-check">
                    <input
                      type="checkbox"
                      checked={form.locked}
                      onChange={(e) => update({ locked: e.target.checked, manual: '' })}
                    />
                    锁定托翼 {plan.width} mm
                  </label>
                  {!form.locked && !checkOnly && (
                    <p>
                      留空自动求解，手调 {plan.minWidth} – {plan.width} mm，步长 0.1 mm。
                    </p>
                  )}
                  <div className="sd-focus" aria-live="polite">
                    {context()}
                  </div>
                </>
              )}
            </fieldset>
          </div>
          <div className="pr-foot">
            {message && (
              <div role="alert" className="pr-warn">
                {message}
              </div>
            )}
            {busy ? (
              <div className="pr-row">
                <span role="status">
                  <LoaderCircle className="spin" size={16} /> {busy}
                </span>
                <button className="secondary" onClick={cancel}>
                  <Square size={13} />
                  停止等待
                </button>
              </div>
            ) : !review ? (
              <button
                className="primary"
                disabled={
                  !file ||
                  requiresDatum ||
                  !form.owner.trim() ||
                  !form.edition.trim() ||
                  !form.instruction.trim()
                }
                onClick={() => void send()}
              >
                分析装卸路径
              </button>
            ) : (
              <>
                {compare && (
                  <div className="pr-row">
                    <div className="pr-options">
                      <button
                        aria-pressed={before}
                        onClick={() => {
                          show(true)
                          confirm(false)
                        }}
                      >
                        原宽 {plan.width}
                      </button>
                      <button aria-pressed={!before} disabled={veto} onClick={() => show(false)}>
                        试案 {review.after.width}
                      </button>
                    </div>
                    {!signed && !veto && (
                      <button
                        className="pr-link"
                        onClick={() => {
                          reject(true)
                          show(true)
                          confirm(false)
                        }}
                      >
                        否决试案
                      </button>
                    )}
                  </div>
                )}
                {veto && <span role="status">已否决。保留原版，可改条件重新分析。</span>}
                {signed ? (
                  <small>仅证限定几何。完整夹具、接管后搬离、受力与制造待核。</small>
                ) : allowed ? (
                  <label className="at-agree">
                    <input type="checkbox" checked={agree} onChange={(e) => confirm(e.target.checked)} />
                    确认只读边界、临时空间与夹持接管假设，仅复验试装副本。完整夹具和受力待核。
                  </label>
                ) : (
                  !veto && (
                    <small>
                      {checkOnly
                        ? '仅检查运动，未复验工位。'
                        : review.after.state === 'clear'
                          ? '切换到试案后再确认。原工位尚待复验。'
                          : '当前仍受限，原案保留。'}
                    </small>
                  )
                )}
                <div className="pr-row">
                  <button
                    className="secondary"
                    onClick={() => {
                      update({})
                      panel.current?.scrollTo(0, 0)
                    }}
                  >
                    改条件或手调
                  </button>
                  {signed ? (
                    <button
                      className="primary"
                      disabled={before && compare}
                      onClick={() => download(signed, 'passage')}
                    >
                      <Download size={16} />
                      下载装卸包
                    </button>
                  ) : (
                    !checkOnly && (
                      <button
                        className="primary"
                        disabled={!allowed || !agree}
                        onClick={() => void send(true)}
                      >
                        复验工位与装卸
                      </button>
                    )
                  )}
                </div>
              </>
            )}
          </div>
        </aside>
      </div>
    </div>
  )
}
