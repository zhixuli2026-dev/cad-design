import { useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Download, FileUp, Ruler } from 'lucide-react'
import { SupportView } from './SupportView'
import { version, type MeshData, type Selection, type XYZ } from './model'
import { fixedColor, include, marker, type Contact } from './Neighbor'
import { sightPoints, type Shot } from './Sight'
import type { Item } from './ReviewPanel'
import type { Report, State } from './Incoming'
import type { Trial } from './Carrier'
import { limitProbe, margins } from './limitProbe'
import './chain.css'
import { Joint } from './Joint'

const service = '/api/projects/support/incoming/chain'
const locked = '检测头和邻件不动，只改底脚'
const allowed = '检测头和邻件不动，底脚可调，基座最多加长 1 mm，板厚最多减薄 0.5 mm'
const initial = {
  instruction: locked,
  datum: 'base-left-x',
  mount: '0.1',
  toeTol: '0.1',
  wallTol: '0.05',
  baseTol: '0.05',
  reserve: '0.1',
  process: '',
  assembly: '',
  edge: '',
  authority: '',
}
const dims = [
  ['mount', '共同安装 ±'],
  ['toeTol', '内伸加工 ±'],
  ['wallTol', '板厚加工 ±'],
  ['baseTol', '基座长度 ±'],
  ['reserve', '额外预留'],
] as const
const sources = [
  ['assembly', '装配依据'],
  ['process', '加工依据'],
  ['edge', '基座边界依据'],
  ['authority', '改型许可依据'],
] as const
type Parent = Pick<Trial, 'request' | 'receipt'>
type Basis = typeof initial & {
  parent: Parent
  manual: { wall: string; toe: string; extra: string } | null
}
type Choice = 'original' | 'proposal' | 'manual'
type Values = {
  wall: number
  toe: number
  extra: number
  inner: number[]
  edge: number[]
  gap: number
  width: number
  outside: number
  margins: { seat: number; bearing: number; outside: number }
  interval: number[]
  shortfall: number
  reserveMiss: string[]
  baseVolumeAdded: number
}
type Plan = {
  face: number
  original: Values
  proposal: Values | null
  manual: Values | null
  inputs: {
    mount: number
    toe: number
    wall: number
    base: number
    reserve: number
    bearing: number
    outside: number
  }
  permission: { extend: number; thin: number }
  need: { extra: number; thin: number; blocked: string[] }
  digest: string
}
type View = {
  name: string
  offset: number
  bounds: number[]
  base: number[]
  width: number
  wall: number
  toe: number
  bore: number[]
  seat: Contact
  rays: (Shot & { code: string })[]
}
export type ChainResult = {
  request: { choice: Choice; preview: string; basis: Basis; confirmed: true }
  plan: Plan
  receipt: string
  head: number
  state: 'pass' | 'review' | 'fail'
  failed: string[]
  unproven: string[]
  source: { pose: { x: number } }
  proof: {
    cases: View[]
    certificates: Record<string, { safe: boolean; lower: number; required: number }>
  }
  meshes: { carrier: MeshData; base: MeshData }[]
}
const title = { original: '原件', proposal: '建议改型', manual: '手动方案' }
const labels: Record<string, string> = {
  seat: '支承座净空',
  bearing: '贴合宽度',
  outside: '外侧空间',
  extend: '基座加长许可不足',
  thin: '板厚减薄许可不足',
  space: '基座可用空间不足',
  wall: '板厚公差带越界',
  toe: '内伸没有可行值',
}
const names = ['公称位置', '最靠近支承座', '最小贴合', '最外侧']
const fmt = (n: number) => String(Number(n.toFixed(5)))
const range = (v: number[]) => fmt(v[0]) + ' 至 ' + fmt(v[1])
function reason(id: string) {
  if (id.startsWith('ray-')) return id.slice(4) + ' 测量条件'
  if (id.startsWith('reserve-')) return labels[id.slice(8)] + '预留不足'
  if (labels[id]) return labels[id]
  const [object, feature, leg] = id.split('-')
  const parts: Record<string, string> = {
    head: '检测头',
    carrier: '安装件',
    base: '基座',
    land: '加长区',
    neighbor: '固定邻件',
    shaft: '落座轴',
    pin: '定位销',
    retracted: '退回销',
    guide: '导向座',
    seat: '支承座',
  }
  return (
    (parts[object] ?? object) +
    ' · ' +
    (feature === 'leg' ? '取轴段 ' + (Number(leg) + 1) : (parts[feature] ?? feature))
  )
}
function Size({ value: v }: { value: Values }) {
  return (
    <div className="ch-size">
      <span>
        板厚 <b>{v.wall}</b>
      </span>
      <span>
        内伸 <b>{v.toe}</b>
      </span>
      <span>
        基座 <b>+{v.extra}</b>
      </span>
    </div>
  )
}
function Formula({ v, plan }: { v: Values; plan: Plan }) {
  const a = plan.inputs
  return (
    <details className="ch-formula">
      <summary>查看最坏情况计算</summary>
      <p>
        内缘 X = {fmt(plan.face)} ± {a.mount} − ({v.toe} ± {a.toe})，范围 {range(v.inner)}。支承座外缘 X
        30。最小有向间距 {fmt(v.gap)} mm。
      </p>
      <p>
        基座右边缘 X {range(v.edge)}。最小有效宽度取两者较小值，底脚全宽{' '}
        {fmt(v.wall + v.toe - a.wall - a.toe)}，基座内可用宽度 {fmt(v.edge[0] - v.inner[1])}
        。底脚两端共用一次安装偏移，计算全宽时抵消。
      </p>
      <p>
        最外侧 X {fmt(v.outside)}。净空 ≥ 1，贴合 ≥ {a.bearing}，外侧 X ≤ {a.outside}。三项分别再留{' '}
        {a.reserve} mm。
      </p>
      <p>
        含预留的内伸下限 {fmt(v.interval[0])}，上限 {fmt(v.interval[1])}
        。板厚和基座还需单独满足外侧上限。
      </p>
    </details>
  )
}

export function Chain({
  brand,
  item,
  state,
  report,
  neighbor,
  head,
  primary,
  x,
  station,
  back,
}: {
  brand: ReactNode
  item: Item
  state: State
  report: Report
  neighbor?: MeshData
  head: number
  primary?: Trial
  x: number
  station: string
  back: () => void
}) {
  const [parent, setParent] = useState<Parent | undefined>(() =>
    primary?.nominal ? { request: primary.request, receipt: primary.receipt } : undefined
  )
  const [draft, setDraft] = useState(initial)
  const [useManual, enableManual] = useState(false)
  const [manual, setManual] = useState({
    wall: primary?.request.wall ?? '',
    toe: primary?.request.toe ?? '',
    extra: '0',
  })
  const [editing, edit] = useState(true)
  const [confirmed, confirm] = useState(false)
  const [plan, setPlan] = useState<Plan>()
  const [result, show] = useState<ChainResult>()
  const [joint, setJoint] = useState(false)
  const [index, setIndex] = useState(0)
  const [code, setCode] = useState('')
  const [busy, working] = useState('')
  const [error, warn] = useState('')
  const [note, tell] = useState('')
  const [cpu, setCpu] = useState(false)
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const file = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLElement>(null)
  if (joint)
    return (
      <Joint
        {...{ brand, item, state, report, neighbor, head, x, station }}
        chain={result?.state === 'pass' ? result : undefined}
        back={() => setJoint(false)}
      />
    )
  const trace = item.adjustment!
  const stale = Math.max(head, result?.head ?? 0) !== item.placement.base
  function reset() {
    confirm(false)
    setPlan(undefined)
    show(undefined)
    warn('')
    tell('')
    setIndex(0)
    setCode('')
  }
  function change(patch: Partial<typeof initial>) {
    setDraft({ ...draft, ...patch })
    reset()
  }
  function focus(i: number) {
    setIndex(i)
    setCode('')
  }
  async function send(action: 'preview' | 'export' | 'reopen' | Choice, archive?: File) {
    if (busy) return
    const isExport = action === 'export'
    const preview = action === 'preview'
    const basis = { ...draft, manual: useManual ? manual : null, parent }
    const body = preview
      ? { basis, x }
      : isExport
        ? { request: result!.request, receipt: result!.receipt }
        : { basis, choice: action, preview: plan?.digest, confirmed }
    warn('')
    tell('')
    if (!isExport && !archive) {
      show(undefined)
      focus(0)
    }
    if (preview) {
      setPlan(undefined)
      confirm(false)
    }
    working(
      isExport ? '复算原生件' : preview ? '计算尺寸链' : archive ? '核对原工位' : '重建与核查极限位置'
    )
    try {
      if (archive && archive.size > 2 * 1024 * 1024) throw Error('尺寸链包超过 2 MiB')
      const res = await fetch(
        service + (archive ? '/reopen' : isExport ? '/export' : preview ? '/preview' : ''),
        {
          method: 'POST',
          headers: {
            'X-Cad-Intent': 'local-workbench',
            'Content-Type': archive ? 'application/zip' : 'application/json',
          },
          body: archive ?? JSON.stringify(body),
        }
      )
      if (!res.ok) {
        const response = await res.json().catch(() => null)
        throw Error(typeof response?.detail === 'string' ? response.detail : '请核对原评估与输入条件。')
      }
      if (isExport) {
        const url = URL.createObjectURL(await res.blob())
        const link = document.createElement('a')
        link.href = url
        link.download = 'mount-chain-' + result!.receipt.slice(0, 10) + '.zip'
        link.click()
        window.setTimeout(() => URL.revokeObjectURL(url), 10000)
        tell('已导出两件原生模型、STEP 与尺寸链记录。')
        return
      }
      if (preview) {
        setPlan(await res.json())
        edit(false)
      } else {
        const data: ChainResult = await res.json()
        const { parent: saved, manual: m, ...fields } = data.request.basis
        if (
          saved.request.review.id !== item.ref.id ||
          saved.request.review.seal !== item.ref.seal ||
          saved.request.station !== station ||
          data.source.pose.x !== x
        )
          throw Error('请先打开原评估并选择对应工位。')
        if (!archive && data.plan.digest !== plan?.digest) throw Error('核查依据已变，请重新分析。')
        if (archive) {
          setParent(saved)
          setDraft(fields)
          enableManual(!!m)
          setManual(m ?? { wall: saved.request.wall, toe: saved.request.toe, extra: '0' })
          tell('原始设计包已按历史工位复算。')
        }
        setPlan(data.plan)
        show(data)
        edit(false)
        confirm(true)
        focus(1)
      }
      if (panel.current) panel.current.scrollTop = 0
    } catch (e) {
      warn(e instanceof Error ? e.message : '核查未完成，请重试。')
    } finally {
      working('')
    }
  }
  const view = result?.proof.cases[index]
  const meshes = result?.meshes[index]
  const shift: XYZ = [x - item.placement.x + (view?.offset ?? 0), 0, 0]
  const active = result?.request.choice
  const picked = plan && active ? plan[active] : undefined
  const shot = view?.rays.find((r) => r.code === code)
  const spec = trace.request.inspection?.tasks.find((t) => t.code === code)?.sight ?? trace.request.sight
  const bounds = report.bounds.map((v, i) => (i % 3 === 0 ? v + shift[0] : v))
  const reference = include(bounds, trace.neighbors?.[0]?.bounds)
  const failed = result?.state === 'fail'
  const limit =
    view && plan && (index === 2 || index === 3)
      ? limitProbe(index === 2 ? 'bearing' : 'outside', view.bounds, view.base, plan.inputs.outside)
      : undefined
  const witness: XYZ[] | undefined =
    shot && spec ? sightPoints(shot, spec, report.station.shaftZ) : (limit?.points ?? marker(view?.seat))
  const valid =
    !stale &&
    !!parent &&
    !busy &&
    sources.every(([k]) => draft[k].trim()) &&
    dims.every(([k]) => draft[k].trim()) &&
    draft.instruction.trim()
  const unitName = station === 'single' ? '单点' : '工位 ' + station
  return (
    <div className="shell seats incoming carrier chain">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <button className="seat-back" disabled={!!busy} onClick={back}>
          <ArrowLeft size={16} />
          返回安装件
        </button>
        <b>安装尺寸链</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          <input
            ref={file}
            hidden
            type="file"
            accept=".zip"
            onChange={(ev) => {
              const a = ev.target.files?.[0]
              ev.target.value = ''
              if (a) void send('reopen', a)
            }}
          />
          <button className="secondary" disabled={!!busy} onClick={() => file.current?.click()}>
            <FileUp size={15} />
            重开尺寸链包
          </button>
          <button
            className="primary"
            disabled={!!busy || stale || result?.state !== 'pass'}
            onClick={() => send('export')}
          >
            <Download size={15} />
            导出改型包
          </button>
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
            mesh: report.mesh,
            bounds: include(include(reference, view?.bounds ?? primary?.geometry.bounds), view?.base),
            hardware: state.stop,
            released: false,
            conflict: view && view.seat.gap < 1 ? 'site-seat' : '',
            reveal: false,
            shot,
            replacementBase: !!meshes,
            probeLabel: limit?.label ?? '底脚至支承座',
            layers: {
              local: false,
              chunks: [
                { mesh: report.mesh, color: 0x248c9c, shift },
                ...(neighbor ? [{ mesh: neighbor, color: fixedColor }] : []),
                ...(meshes
                  ? [
                      { mesh: meshes.base, color: 0x91a3b8 },
                      { mesh: meshes.carrier, color: failed ? 0xe47741 : 0x4568bd },
                    ]
                  : primary?.nominal
                    ? [{ mesh: primary.mesh, color: 0x4568bd }]
                    : []),
              ],
              outlines: [],
              probe: witness,
            },
          }}
        >
          <div className="incoming-view" aria-live="polite">
            <b>
              {unitName} · {view ? names[index] : primary?.nominal ? '原安装件' : '原评估'}
            </b>
            {view ? (
              <>
                <span>
                  共同偏移 {view.offset} mm · 内缘 X {fmt(view.bounds[0])}
                </span>
                <span>
                  {shot
                    ? shot.code +
                      (shot.distance == null ? ' 交点未确认' : ' 工作距离 ' + fmt(shot.distance) + ' mm')
                    : index === 2
                      ? '贴合 ' + view.width + ' mm'
                      : index === 3
                        ? '外侧 X ' + fmt(Math.max(view.base[3], view.bounds[3]))
                        : view.seat.status === 'interference'
                          ? '干涉 ' + view.seat.volume + ' mm³'
                          : '支承座净空 ' + view.seat.gap + ' mm'}
                </span>
              </>
            ) : (
              <span>检测头原点 X {fmt(x)} mm</span>
            )}
          </div>
        </SupportView>
        <aside ref={panel} aria-label="安装尺寸链">
          <section className="ch-intro">
            <div className="incoming-inline">
              <h2>
                <Ruler size={16} />
                总装 X · 最坏情况
              </h2>
              {!editing && parent && !stale ? (
                <button
                  className="incoming-text"
                  disabled={!!busy}
                  onClick={() => {
                    reset()
                    edit(true)
                  }}
                >
                  修改条件
                </button>
              ) : (
                <small>尺寸 mm</small>
              )}
            </div>
            <p>
              {item.title} · {unitName}
              {parent ? ' · ' + parent.request.baseSource : ''}
            </p>
            {!parent && <p>可在这里重开同一工位的尺寸链包。首次分析请返回安装件，先完成公称核查。</p>}
            <button className="incoming-text" disabled={!!busy} onClick={() => setJoint(true)}>
              {result?.state === 'pass' ? '设计基座连接' : '查看已有连接包'}
            </button>
            {stale && <p className="incoming-alert">工位已变化，仅复核历史包。</p>}
            {busy && <p role="status">{busy}…</p>}
            {error && <p role="alert">{error}</p>}
            {note && <p role="status">{note}</p>}
          </section>
          {parent && editing && !stale && (
            <section className="ch-editor">
              <label>
                设计委托
                <textarea
                  rows={3}
                  value={draft.instruction}
                  maxLength={140}
                  disabled={!!busy}
                  onChange={(e) => change({ instruction: e.target.value })}
                />
              </label>
              <div className="cr-mark">
                <button disabled={!!busy} onClick={() => change({ instruction: locked, authority: '' })}>
                  仅底脚
                </button>
                <button
                  disabled={!!busy}
                  onClick={() => change({ instruction: allowed, authority: '' })}
                >
                  改型委托示例
                </button>
              </div>
              <p>固定检测头公称位置和邻件。未写明的改动保持锁定。基座左端 X −36 为基准，向右为正。</p>
              <div className="cr-fields">
                {dims.map(([key, label]) => (
                  <label key={key}>
                    {label}
                    <input
                      value={draft[key]}
                      disabled={!!busy}
                      inputMode="decimal"
                      onChange={(e) => change({ [key]: e.target.value })}
                    />
                  </label>
                ))}
                <small>对称极限。头和板一起移动。预留同时用于三项边界。</small>
                {sources.map(([key, label]) => (
                  <label key={key}>
                    {label}
                    <input
                      value={draft[key]}
                      maxLength={64}
                      placeholder="文件与版次"
                      disabled={!!busy}
                      onChange={(e) => change({ [key]: e.target.value })}
                    />
                  </label>
                ))}
              </div>
              <label className="cr-check">
                <input
                  type="checkbox"
                  checked={useManual}
                  disabled={!!busy}
                  onChange={(e) => {
                    enableManual(e.target.checked)
                    reset()
                  }}
                />
                另验手动尺寸
              </label>
              {useManual && (
                <div className="cr-fields">
                  {(['wall', 'toe', 'extra'] as const).map((key, i) => (
                    <label key={key}>
                      {['手动板厚', '手动内伸', '手动加长'][i]}
                      <input
                        disabled={!!busy}
                        inputMode="decimal"
                        value={manual[key]}
                        onChange={(e) => {
                          setManual({ ...manual, [key]: e.target.value })
                          reset()
                        }}
                      />
                    </label>
                  ))}
                </div>
              )}
              <button
                className="primary incoming-wide"
                disabled={!valid}
                onClick={() => send('preview')}
              >
                分析尺寸链
              </button>
            </section>
          )}
          {plan && !editing && (
            <>
              {result && view && picked && active && (
                <section className="ch-proof">
                  <div className="incoming-inline">
                    <h3 className={result.state === 'pass' ? 'incoming-ok' : 'incoming-alert'}>
                      {result.state === 'pass'
                        ? 'X 尺寸链通过'
                        : failed
                          ? '极限条件不满足'
                          : '区间尚未证实'}
                    </h3>
                    <small>{title[active]} · OCCT</small>
                  </div>
                  <Size value={picked} />
                  {result.failed.length > 0 && (
                    <p className="incoming-alert">{result.failed.map(reason).join('、')}</p>
                  )}
                  {result.unproven.length > 0 && <p>待证实　{result.unproven.map(reason).join('、')}</p>}
                  <div className="ch-metrics">
                    {margins(picked.margins).map(([key, n]) => (
                      <div key={key}>
                        <small>{labels[key]}余量</small>
                        <b className={n < plan.inputs.reserve ? 'incoming-alert' : 'incoming-ok'}>
                          {n > 0 ? '+' : ''}
                          {fmt(n)}
                        </b>
                      </div>
                    ))}
                  </div>
                  <div className="cr-mark">
                    {names.map((name, i) => (
                      <button key={name} aria-pressed={index === i && !shot} onClick={() => focus(i)}>
                        {name}
                      </button>
                    ))}
                  </div>
                  <p>
                    贴合 {view.width} · 右边缘 X {view.base[3]} · 孔轴 Y 0 / Z 67
                  </p>
                  <div className="cr-mark">
                    {view.rays.map((r) => (
                      <button
                        key={r.code}
                        aria-pressed={code === r.code}
                        onClick={() => setCode(r.code)}
                      >
                        {r.code}{' '}
                        {r.status === 'pass' ? '通过' : r.status === 'review' ? '待核' : '未通过'}
                      </button>
                    ))}
                  </div>
                  {shot && spec && (
                    <p>
                      {spec.source} ·{' '}
                      {shot.distance == null
                        ? '交点未确认'
                        : '工作距离 ' + fmt(shot.distance) + ' / ' + spec.near + ' 至 ' + spec.far}
                    </p>
                  )}
                  <Formula v={picked} plan={plan} />
                  <details>
                    <summary>取轴与边界净空下界</summary>
                    {Object.entries(result.proof.certificates).map(([key, v]) => (
                      <div className={v.safe ? '' : 'incoming-alert'} key={key}>
                        {reason(key)}　{fmt(v.lower)} / 要求 {v.required || '分离'}
                      </div>
                    ))}
                    <small>保守包络可能包含实际无材料处。回执 {result.receipt}</small>
                  </details>
                </section>
              )}
              <section className="ch-analysis">
                <h3>{result ? '改型依据' : '分析预览 · 尚未重建'}</h3>
                <p>
                  检测头和邻件锁定。基座最多加长 {plan.permission.extend}，板厚最多减薄{' '}
                  {plan.permission.thin}。预留 {plan.inputs.reserve}。
                </p>
                <Size value={plan.original} />
                <p>
                  原件最小净空 {fmt(plan.original.gap)} · 最小贴合 {fmt(plan.original.width)} · 最外侧 X{' '}
                  {fmt(plan.original.outside)}
                </p>
                <p className={plan.original.shortfall > 0 ? 'incoming-alert' : ''}>
                  {plan.original.shortfall > 0
                    ? '内伸下限 ' +
                      fmt(plan.original.interval[0]) +
                      ' 高于上限 ' +
                      fmt(plan.original.interval[1]) +
                      '，缺 ' +
                      fmt(plan.original.shortfall) +
                      ' mm。'
                    : '原件按净空与贴合允许内伸 ' + range(plan.original.interval) + ' mm。'}
                </p>
                {!result && <Formula v={plan.original} plan={plan} />}
                {!plan.proposal ? (
                  <p className="incoming-alert">
                    {plan.need.blocked.map((k) => labels[k]).join('、')}。按当前要求需加长至少{' '}
                    {plan.need.extra}、减薄至少 {plan.need.thin}。请和基座及结构负责人核对。
                  </p>
                ) : (
                  <>
                    <h3>
                      建议尺寸 <small>基座毛坯 +{plan.proposal.baseVolumeAdded} mm³</small>
                    </h3>
                    <Size value={plan.proposal} />
                    <p>先满足三项预留，优先少减薄、少加长。板厚变化需复核刚度和加工工艺。</p>
                  </>
                )}
                {plan.manual && (
                  <>
                    <h3>手动尺寸</h3>
                    <Size value={plan.manual} />
                  </>
                )}
                <details>
                  <summary>委托、偏差和来源</summary>
                  {draft.instruction}
                  <p>{dims.map(([k, v]) => v + draft[k]).join(' · ')}</p>
                  <p>{sources.map(([k, v]) => v + ' ' + draft[k]).join(' · ')}</p>
                </details>
                {!stale && (
                  <>
                    <label className="cr-check">
                      <input
                        type="checkbox"
                        checked={confirmed}
                        disabled={!!busy}
                        onChange={(e) => {
                          confirm(e.target.checked)
                          show(undefined)
                          tell('')
                          focus(0)
                        }}
                      />
                      已核对硬点、偏差来源和公称改型许可
                    </label>
                    <div className="ch-actions">
                      {(['original', 'proposal', 'manual'] as const).map(
                        (key) =>
                          plan[key] && (
                            <button
                              className={key === 'proposal' ? 'primary' : 'secondary'}
                              key={key}
                              disabled={!confirmed || !!busy}
                              onClick={() => send(key)}
                            >
                              核查{title[key]}
                            </button>
                          )
                      )}
                    </div>
                  </>
                )}
              </section>
            </>
          )}
          <p className="incoming-note">
            仅验证总装 X
            方向。基座为矩形毛坯候选，紧固、防转、加工、刚度、其他方向公差、带件调节与测量精度待核。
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
          青色 检测头 <i /> {failed ? '橙色' : '蓝色'} 安装件
        </span>
        <span className="foot-right">
          工位只读 <i /> mm
        </span>
      </footer>
    </div>
  )
}
