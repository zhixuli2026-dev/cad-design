import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, FileUp, LoaderCircle, FolderOpen } from 'lucide-react'
import { fileHeader, readLocalPart, type LocalPart } from './localStep'
import { api } from './practiceData'
import { assertEdition, assertPlan, recordURL, type Edition } from './recordStudy'
import {
  approval,
  compatible,
  labels,
  problem,
  route,
  verifyBoard,
  verifyProposal,
  type Board,
  type Owner,
  type Preview,
  type Query,
  type Report,
  type Request,
} from './dutyStudy'
import ShaftScene from './ShaftScene'
import { Assessment } from './StationStart'
import type { Side } from './startStudy'

type Props = { brand: ReactNode; base?: Board; close: (board?: Board) => void }
type Picks = {
  targets: (string | null)[]
  side: Side | null
  installations?: NonNullable<Query['picks']>['installations']
}
const initial: Picks = { targets: [null, null], side: null }
const replace = <T,>(a: T[], i: number, x: T) => a.map((v, k) => (k === i ? x : v))
const message = (e: unknown) => (e instanceof Error ? e.message : '工作台暂不可用，请重试。')
const unit = (p: number[] | null) => (p ? p.join(' 至 ') : '受阻')
const sideName = (s: string) => (s === 'left' ? '左端' : '右端')

async function send<T>(file: LocalPart, body: Query | Request, signal: AbortSignal) {
  const save = 'operation' in body
  const q = save ? body.query : body
  if (q.sha256 !== file.sha256 || q.size !== file.raw.size) throw Error('工件已变，请重新核对。')
  const res = await fetch('/api/practice/duties/' + (save ? 'save' : 'plan'), {
    method: 'POST',
    signal,
    headers: {
      'X-Cad-Intent': 'local-workbench',
      'Content-Type': 'application/octet-stream',
      'X-Cad-Placement': fileHeader(body),
    },
    body: file.raw,
  })
  const data = await res.json()
  if (!res.ok) throw Error(data.detail || '请核对分工与工程条件。')
  return data as T
}
async function original(base: Board, signal: AbortSignal) {
  const res = await fetch('/api/practice/duties/source', {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
    body: JSON.stringify(base.ref),
  })
  if (!res.ok) throw Error((await res.json()).detail || '无法重读原件。')
  const file = await readLocalPart(
    new File([await res.blob()], base.source.slice(0, 12) + '.step'),
    signal
  )
  if (file.sha256 !== base.source) throw Error('原件校验失败，不能沿用。')
  return file
}
export function Evidence({ report: r }: { report: Report }) {
  const [a, b] = r.tasks.map((t) => t.report)
  const ends = r.advice.ends
  if (!ends.length) return <p>按图样确认两个不同的 Ø{a.diameter} 外圆。可点模型或段名选择。</p>
  const ready = a.outcome === 'ready' && b.outcome === 'ready'
  return (
    <section className="du-reason">
      <h2>{ready ? '一次摆放无法覆盖两段' : '有测量任务受阻'}</h2>
      {ready ? (
        <p>
          按 {a.target?.name} 的位置靠挡，P01、P02 都落在 {a.target?.name}，会漏测同径的 {b.target?.name}
          。反向也一样。
        </p>
      ) : (
        r.tasks.map(({ report: t }) => (
          <p key={t.target!.key} className={t.outcome === 'blocked' ? 'wc-bad' : ''}>
            {t.target!.name} · {t.outcome === 'blocked' ? '受阻，请切到该段核对限制' : '单独可行'}
          </p>
        ))
      )}
      <table>
        <caption>总装 Y 轴 · 轴中点可行区间，mm</caption>
        <thead>
          <tr>
            <th>定位</th>
            <th>{a.target!.name}</th>
            <th>{b.target!.name}</th>
            <th>间隔</th>
          </tr>
        </thead>
        <tbody>
          {ends.map((e) => (
            <tr key={e.end.key}>
              <th>
                {e.end.name}
                {!e.permitted && ' 备查'}
              </th>
              <td>{unit(e.windows[0])}</td>
              <td>{unit(e.windows[1])}</td>
              <td>{e.gap ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {ready && (
        <p>
          {r.advice.commonSide
            ? '按所选外伸，两次摆放的中点相距 ' +
              ends.find((e) => e.end.key === a.chosen?.end.key)?.moves +
              ' mm。'
            : '两段建议的定位端不同。'}
          区间间隔只表示最小位置差，机构行程需另算。
        </p>
      )}
      {r.advice.route === 'incompatible' && (
        <p className="wc-bad">委托要求一次装夹。固定测线无法满足，需协调增加测头或更改要求。</p>
      )}
      {r.advice.route === 'datum' && (
        <p className="wc-bad">换位方案需要相同定位端。请指定一端后重算。</p>
      )}
      <details>
        <summary>比较换位与分工位</summary>
        <p>
          测线保持在 Y 0 和 2 mm，每个职责都需两点同时落在指定段，每侧留 0.5
          mm。按相同误差预算比较。备查端不参与本次选用。
        </p>
        <p>
          分给两套工位可省去同站换挡，需评估两套工装成本与量值一致性。共用一个工位要分两次靠挡，另查止挡更换、防错、重复定位与节拍。两件候选止挡不能同时装在同一孔位。
        </p>
        <p>尚未验证移动机构、夹紧变形及量具能力。</p>
      </details>
    </section>
  )
}

function Impact({ base, r }: { base: Board; r: Report }) {
  const changed = r.query.sha256 !== base.source
  return (
    <section className="du-impact">
      <b>{changed ? '来件已变，两项都要重新确认' : '核对原分工与本次设计'}</b>
      {r.tasks.map(({ report: t }, i) => {
        const old = base.proof.report.tasks.find((s) => s.report.target?.name === t.target?.name)?.report
        if (!t.target || !t.chosen) return null
        return (
          <p key={i}>
            {t.target.name} · 原
            {base.owners[base.targets.indexOf(t.target.name)]
              ? '工位 ' + base.owners[base.targets.indexOf(t.target.name)]
              : '未分配'}{' '}
            · {old ? old.chosen!.end.name + ' 外伸 ' + old.chosen!.reach + ' → ' : '新增 '}
            {t.chosen.end.name} {t.chosen.reach == null ? '受阻' : t.chosen.reach + ' mm'}
          </p>
        )
      })}
      {base.stations.map(
        (s) =>
          s && (
            <div key={s.item.ref.id}>
              {s.item.control?.scope === 'hard' && (
                <p className="wc-bad">
                  {s.item.land} 已锁定外伸 {s.item.report.reach}{' '}
                  mm。新建设计独立保存，不继承项目硬点。涉及该接口时请先在原工位核准变更。
                </p>
              )}
              {s.item.ref.id !== s.latest.id && (
                <p className="wc-bad">
                  {s.item.land} 工位已有后续版，未自动关联。可
                  <a href={recordURL(s.latest.id)} target="_blank" rel="noreferrer">
                    核对最新设计
                  </a>
                  后选用。
                </p>
              )}
            </div>
          )
      )}
      {changed && <p>已解除原有工位关联。编号相同也要在新工件上核对职责，旧文件只供历史版取回。</p>}
    </section>
  )
}

export default function DutyEditor({ brand, base, close }: Props) {
  const [brief, write] = useState(base?.form.query.brief ?? '')
  const [file, keep] = useState<LocalPart>()
  const [preview, show] = useState<Preview>()
  const [picks, select] = useState<Picks>(base?.form.query.picks ?? initial)
  const [owners, assign] = useState<Owner[]>([null, null])
  const [links, bind] = useState<(Edition | null)[]>([null, null])
  const [addresses, type] = useState(['', ''])
  const [part, focus] = useState(0),
    [ray, choose] = useState(0)
  const [title, name] = useState(base?.title ?? ''),
    [reason, note] = useState('')
  const [busy, wait] = useState(''),
    [error, warn] = useState('')
  const [dirty, mark] = useState(false),
    [review, check] = useState(false),
    [accept, agree] = useState(false)
  const [retry, remember] = useState<Request>()
  const input = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const active = useRef<AbortController | null>(null)
  function reset() {
    warn('')
    agree(false)
    remember(undefined)
  }
  function invalidate(p: Picks) {
    reset()
    mark(true)
    select(p)
    bind([null, null])
    type(['', ''])
  }
  async function perform(label: string, run: (signal: AbortSignal) => Promise<void>) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    warn('')
    wait(label)
    try {
      await run(c.signal)
    } catch (e) {
      if (!c.signal.aborted) warn(message(e))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  function compute(next?: File | 'resume') {
    if (next) {
      keep(undefined)
      show(undefined)
      focus(0)
      choose(0)
      if (next !== 'resume') {
        select(initial)
        note('')
      }
    }
    const controls = next && next !== 'resume' ? initial : picks
    invalidate(controls)
    void perform('核对两段测线、定位与安装条件…', async (signal) => {
      const f =
        next === 'resume'
          ? await original(base!, signal)
          : next
            ? await readLocalPart(next, signal)
            : file
      if (!f || signal.aborted) return
      keep(f)
      const basis = next === 'resume' ? base!.form.basis : preview?.workpiece.basis
      const q: Query = {
        brief: brief.trim(),
        sha256: f.sha256,
        size: f.raw.size,
        picks:
          (controls.targets.some(Boolean) || controls.side) && basis ? { ...controls, basis } : null,
      }
      const x = await send<Preview>(f, q, signal)
      if (signal.aborted) return
      verifyProposal(x, q)
      x.report.tasks.forEach((receipt, k) =>
        assertPlan({ ...x, ...receipt, ...x.scenes[k] }, receipt.report.query)
      )
      show(x)
      mark(false)
      const r = x.report
      const defaults = r.tasks.map(({ report: t }, i) => {
        const old = base?.stations.findIndex((s) => s && compatible(s.item, t))
        return (
          r.intent.owners[i] ??
          (old != null && old >= 0 && r.intent.route === 'open' ? base?.owners[old] : null) ??
          r.advice.owners[i]
        )
      })
      assign(defaults)
      bind(
        r.tasks.map(({ report: t }, i) =>
          defaults[i]
            ? (base?.stations.find((s) => s && s.item.ref.id === s.latest.id && compatible(s.item, t))
                ?.item ?? null)
            : null
        )
      )
      if (!title) name('Ø' + x.workpiece.diameter + ' · 两段外圆检测')
      panel.current?.scrollTo(0, 0)
    })
  }
  useEffect(() => {
    if (base) compute('resume')
    return () => active.current?.abort()
  }, [])
  const x = preview,
    r = x?.report,
    t = r?.tasks[part].report
  const scene = x?.scenes[part]
  const allowed = !dirty && r && ['split', 'relocate'].includes(r.advice.route)
  const key = dirty ? picks.targets[part] : t?.target?.key
  const target = t?.choices.find((l) => l.key === key)
  const installed = !dirty && t?.outcome === 'ready' && scene?.placed
  const issue = r ? problem(r, owners) : ''
  function pick(face: number) {
    if (!x || !r || busy || review) return
    const l = x.workpiece.part.lands.find((f) => f.face === face)
    const end = x.workpiece.part.planes.find((f) => f.face === face)
    if (end && end.side !== 'shoulder') return invalidate({ targets: picks.targets, side: end.side })
    if (!l || l.diameter !== x.workpiece.diameter) return warn('请选择测量外圆或最外端定位面。')
    if (picks.targets[1 - part] === l.key) return warn('另一项已选择这段，请核对重复职责。')
    invalidate({ side: picks.side, targets: replace(picks.targets, part, l.key) })
  }
  function lookup(i: number) {
    if (!r) return
    void perform('核对已有工位的设计依据…', async (signal) => {
      const address = addresses[i].trim()
      const id = address.includes('?')
        ? new URL(address, location.href).searchParams.get('records')
        : address
      if (!id || !/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/.test(id))
        throw Error('请粘贴工位详情页的地址。')
      const item = await api<Edition>('/records/' + id, signal)
      if (signal.aborted) return
      assertEdition(item, id)
      if (!compatible(item, r.tasks[i].report))
        throw Error('版本的原件、职责、定位或固定研究不同，请重新选用。')
      bind(replace(links, i, item))
      type(replace(addresses, i, ''))
    })
  }
  function save() {
    if (!x || !file || !accept || !allowed || busy || !review || issue) return
    void perform('复核原件，保存分工与所选工位…', async (signal) => {
      const cmd =
        retry ??
        approval(
          x,
          owners,
          links.map((e) => e?.ref ?? null),
          title,
          reason,
          base?.ref ?? null
        )
      remember(cmd)
      const result = await send<{ board: Board }>(file, cmd, signal)
      if (signal.aborted) return
      verifyBoard(result.board, cmd.operation, cmd)
      close(result.board)
    })
  }
  const status = busy ? (
    <p role="status" className="st-status">
      <LoaderCircle size={16} />
      {busy}
    </p>
  ) : error ? (
    <p className="wc-bad" role="alert">
      {error}
    </p>
  ) : null
  const requirements = (
    <div className="st-brief">
      <label htmlFor="du-brief">
        检测委托 <span>选填 · 本地解析</span>
      </label>
      <input
        id="du-brief"
        maxLength={144}
        disabled={!!busy}
        value={brief}
        placeholder="先测 Ø32 的 L2，再测 L4，左端定位"
        onChange={(e) => {
          write(e.target.value)
          invalidate(initial)
        }}
      />
      <details>
        <summary>分工、先后和限制怎么写</summary>
        <p>
          例如“测 L2 和 L4，一次装夹”“A 夹具测 L4，B 夹具测 L2”或“先测 L2，再测
          L4，同工位换位，右端定位”。
        </p>
        <p>
          工具可写“套筒
          Ø13，依次操作”。“依次操作”指工具顺序。要改变指定职责请先修改原文，编辑后需要重新选面或试算。
        </p>
      </details>
    </div>
  )
  return (
    <div className="pr-shell sr-shell co-shell sh-shell wc-shell st-shell du-shell">
      <input
        ref={input}
        type="file"
        hidden
        aria-label="分工的 STEP"
        accept=".step,.stp"
        disabled={!!busy || review}
        onChange={(e) => {
          const f = e.target.files?.[0]
          e.target.value = ''
          if (f) compute(f)
        }}
      />
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>{base ? '调整分工' : '新建分工'}</b>
        <span className="pr-sub">M12 · 两段外圆</span>
        <div className="pr-actions">
          <button disabled={review && !!busy} onClick={() => close()}>
            <ArrowLeft size={16} />
            分工记录
          </button>
        </div>
      </header>
      {!x || !t || !r || !scene || !file ? (
        <main className="st-intake">
          <div>
            <h1>两段外圆，能一次测完吗？</h1>
            <p>按同一份工件核对两项测量职责，比较换位和分工位。可以先写委托，也可以读件后选面。</p>
            {requirements}
            <button
              className="st-open"
              disabled={!!busy}
              onClick={() => input.current?.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                if (busy) return
                if (e.dataTransfer.files.length === 1) compute(e.dataTransfer.files[0])
                else warn('请一次选择一份 STEP。')
              }}
            >
              <FileUp size={26} />
              <b>选择本机 STEP</b>
              <span>{file?.name ?? '拖放到这里 · .stp / .step · 最大 2 MiB'}</span>
            </button>
            <p className="st-hint">
              总长 72 mm、至少有两段 Ø20 或两段 Ø32
              测量外圆的阶梯轴。文件交给当前工作台服务，确认分工后保存。
            </p>
            {status}
            {file && !busy && (
              <button className="primary st-start" onClick={() => compute()}>
                重新试算
              </button>
            )}
            {base && !busy && (
              <button className="st-start" onClick={() => compute('resume')}>
                重读已保存原件
              </button>
            )}
          </div>
        </main>
      ) : (
        <div className="pr-body">
          <section className="wc-scene">
            <div className="wc-switch" aria-label="当前测量职责">
              {r.tasks.map(({ report: s }, i) => (
                <button
                  key={i}
                  aria-label={'查看任务 ' + (i + 1)}
                  aria-pressed={part === i}
                  onClick={() => {
                    focus(i)
                    choose(0)
                  }}
                >
                  {r.intent.ordered ? (i ? '再测' : '先测') : '任务 ' + (i + 1)} ·{' '}
                  {dirty
                    ? (s.choices.find((c) => c.key === picks.targets[i])?.name ?? '待复核')
                    : (s.target?.name ?? '待选段')}
                </button>
              ))}
            </div>
            <ShaftScene
              data={x.data}
              result={x.result}
              shaft={x.workpiece}
              study={installed || { ...scene.centered, target: target ?? null }}
              index={ray}
              choose={choose}
              select={pick}
              compare={{
                old: false,
                first: true,
                stop: installed ? scene.stop : null,
                label: target
                  ? (dirty ? '待复算 ' : '测量段 ') + target.name
                  : '点选任务 ' + (part + 1) + ' 的外圆',
              }}
            />
          </section>
          <aside className="wc-panel" aria-label="测量分工方案" aria-busy={!!busy}>
            <div ref={panel} className="wc-scroll">
              <div className="wc-select">
                <b title={file.name}>{file.name}</b>
                {!review && (
                  <button className="wc-open" disabled={!!busy} onClick={() => input.current?.click()}>
                    <FolderOpen size={16} />
                    换文件
                  </button>
                )}
              </div>
              <p className="st-hint">
                局部 +{t.axis} 对齐总装 +Y · {file.sha256.slice(0, 12)} · 未保存
              </p>
              {review ? (
                <>
                  <h1>{labels[route(owners)]} · 确认范围</h1>
                  <p>
                    {brief || '按模型选面'} · {r.intent.ordered ? '按下列顺序测量' : '测量顺序未指定'}
                  </p>
                  {r.tasks.map(({ report: s }, i) => (
                    <section key={i} className="du-row">
                      <b>
                        {s.target!.name} · {owners[i] ? '工位 ' + owners[i] : '待分配'}
                      </b>
                      <p>
                        {s.chosen!.end.name} 定位，外伸 {s.chosen!.reach} mm。
                      </p>
                      <p>
                        {!owners[i]
                          ? '这项不建工位，分工保留缺项。'
                          : links[i]
                            ? '沿用 ' + links[i]!.title + ' 第 ' + links[i]!.revision + ' 版'
                            : '新建一份独立工位设计。'}
                      </p>
                    </section>
                  ))}
                  {base && <Impact base={base} r={r} />}
                  <label className="du-field">
                    分工名称
                    <input
                      maxLength={40}
                      disabled={!!busy || !!retry}
                      value={title}
                      onChange={(e) => {
                        name(e.target.value)
                        agree(false)
                      }}
                    />
                  </label>
                  <label className="du-field">
                    分工依据
                    <input
                      maxLength={156}
                      disabled={!!busy || !!retry}
                      value={reason}
                      placeholder="图号、评审结论或调整原因"
                      onChange={(e) => {
                        note(e.target.value)
                        agree(false)
                      }}
                    />
                  </label>
                  <label className="st-ack du-ack">
                    <input
                      type="checkbox"
                      disabled={!!busy || !!retry}
                      checked={accept}
                      onChange={(e) => agree(e.target.checked)}
                    />
                    我确认轴向、测量段、定位端和分工依据
                  </label>
                  <p>旧设计保留。换位仅保存两次摆放的设计，仍需复核机构、节拍与重复定位。</p>
                  {retry && !busy && <p>若提交结果不明确，可原样重试或回到分工记录核对。</p>}
                </>
              ) : (
                <>
                  {requirements}
                  {picks.installations && (
                    <p className="st-hint">
                      按已确认的安装位置重开。修改委托、目标段或定位端后，将按新条件重新设计。
                    </p>
                  )}
                  <h1>
                    任务 {part + 1} · 选择 Ø{t.diameter} 外圆
                  </h1>
                  <div className="st-lands">
                    {t.choices.map((l) => (
                      <button
                        key={l.key}
                        aria-label={'选择 ' + l.name}
                        aria-pressed={l.key === key}
                        disabled={!!busy}
                        onClick={() => pick(l.face)}
                      >
                        <b>{l.name}</b>
                        <span>
                          {l.low} 至 {l.high} mm
                        </span>
                      </button>
                    ))}
                  </div>
                  <label className="du-side">
                    共同定位端
                    <select
                      value={picks.side ?? ''}
                      disabled={!!busy}
                      onChange={(e) =>
                        invalidate({
                          targets: picks.targets,
                          side: (e.target.value || null) as Side | null,
                        })
                      }
                    >
                      <option value="">按委托或各自比较</option>
                      <option value="left">左端 −Y</option>
                      <option value="right">右端 +Y</option>
                    </select>
                  </label>
                  {dirty ? (
                    <p>条件已变，图中为初始位置。两项都复算后再分配。</p>
                  ) : (
                    <>
                      <Evidence report={r} />
                      {base && <Impact base={base} r={r} />}
                      {allowed && (
                        <section className="du-assign">
                          <h2>分配检测任务</h2>
                          <p>
                            {r.intent.ordered ? '按委托先后测量。' : '未指定测量先后。'}
                            {r.advice.route === 'split' ? '分两站可减少换挡。' : '换位可共用工位。'}
                            请确认设备与节拍。
                          </p>
                          {r.tasks.map(({ report: s }, i) => (
                            <div key={i} className="du-row">
                              <div className="du-side">
                                <button
                                  className="du-target"
                                  aria-pressed={i === part}
                                  onClick={() => {
                                    focus(i)
                                    choose(0)
                                  }}
                                >
                                  {s.target!.name} · {s.chosen!.end.name} · {s.chosen!.reach} mm
                                </button>
                                <select
                                  aria-label={s.target!.name + ' 的工位'}
                                  disabled={!!busy || !!r.intent.owners[i]}
                                  value={owners[i] ?? ''}
                                  onChange={(e) => {
                                    const v = (e.target.value || null) as Owner
                                    assign(replace(owners, i, v))
                                    reset()
                                    if (!v) {
                                      bind(replace(links, i, null))
                                      type(replace(addresses, i, ''))
                                    }
                                  }}
                                >
                                  <option value="">待分配</option>
                                  <option value="A">工位 A</option>
                                  <option value="B">工位 B</option>
                                </select>
                              </div>
                              <small>
                                {r.intent.owners[i] ? '委托指定' : '建议工位 ' + r.advice.owners[i]} ·{' '}
                                {sideName(s.chosen!.end.side)}定位，余 {s.chosen!.slack} mm
                              </small>
                              {owners[i] &&
                                (links[i] ? (
                                  <p>
                                    沿用{' '}
                                    <a
                                      href={recordURL(links[i]!.ref.id)}
                                      target="_blank"
                                      rel="noreferrer"
                                    >
                                      {links[i]!.title} 第 {links[i]!.revision} 版
                                    </a>{' '}
                                    {links[i]!.control?.scope === 'hard' ? '· 项目硬点 ' : ''}
                                    <button
                                      disabled={!!busy}
                                      onClick={() => bind(replace(links, i, null))}
                                    >
                                      改为新建
                                    </button>
                                  </p>
                                ) : (
                                  <details>
                                    <summary>新建设计 · 可选用已有工位</summary>
                                    <input
                                      aria-label={s.target!.name + ' 已有工位地址'}
                                      disabled={!!busy}
                                      placeholder="粘贴工位详情页地址"
                                      value={addresses[i]}
                                      onChange={(e) => type(replace(addresses, i, e.target.value))}
                                    />
                                    <button
                                      disabled={!!busy || !addresses[i].trim()}
                                      onClick={() => lookup(i)}
                                    >
                                      核对并选用
                                    </button>
                                  </details>
                                ))}
                            </div>
                          ))}
                          <p>
                            {issue ||
                              (route(owners) === 'partial'
                                ? '尚缺一项，可先保存已确认的分工。'
                                : route(owners) === 'relocate'
                                  ? '同站两次靠挡，需确认换挡机构。'
                                  : '各站按自己的定位方案出件。')}
                          </p>
                        </section>
                      )}
                      {t.chosen && (
                        <details open={!allowed} className="du-extra">
                          <summary>{t.target?.name} · 单项条件与校核</summary>
                          <Assessment r={t} />
                        </details>
                      )}
                    </>
                  )}
                </>
              )}
            </div>
            <footer>
              {status}
              {review ? (
                <>
                  <button
                    disabled={!!busy}
                    onClick={() => {
                      check(false)
                      reset()
                    }}
                  >
                    返回调整
                  </button>
                  <button
                    className="primary"
                    disabled={!!busy || !title.trim() || !reason.trim() || !accept}
                    onClick={save}
                  >
                    {retry ? '原样重试' : '确认保存分工'}
                  </button>
                </>
              ) : (
                <>
                  <button onClick={() => close()}>放弃试算</button>
                  {allowed ? (
                    <button
                      className="primary"
                      disabled={!!busy || !!issue || addresses.some((v) => v.trim())}
                      onClick={() => {
                        check(true)
                        reset()
                        panel.current?.scrollTo(0, 0)
                      }}
                    >
                      核对分工
                    </button>
                  ) : (
                    <button className="primary" disabled={!!busy || !dirty} onClick={() => compute()}>
                      试算两项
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
