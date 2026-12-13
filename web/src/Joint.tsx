import { useRef, useState, type ComponentProps } from 'react'
import { ArrowLeft, Download, FileUp, Drill } from 'lucide-react'
import type { Chain, ChainResult } from './Chain'
import Attitude from './Attitude'
import { moveMesh } from './attitudeData'
import { SupportView } from './SupportView'
import { fixedColor, include } from './Neighbor'
import { version, type MeshData, type Selection, type XYZ } from './model'
import type { ComparisonLayers } from './scene'
import { insertion, summarize } from './jointView'
import './joint.css'

const initial = {
  instruction: '只查上装',
  pitch: '22',
  axis: '',
  radial: '0.02',
  turn: '1.5',
  depth: '36',
  hardware: '',
  access: '',
  process: '',
  authority: '',
}
const example = '允许下装，两件可开孔，安装件可加宽至 28 mm'
const labels = {
  pitch: '孔距',
  axis: '孔组 X',
  radial: '单件孔位径向偏差',
  turn: '允许转角上限 °',
  depth: '基座下净深',
  hardware: '紧固件依据',
  process: '孔加工依据',
  access: '通道依据',
  authority: '连接许可依据',
}
const reasons: Record<string, string> = {
  permission: '未允许从下方装入、开孔及加宽。',
  span: '安装件所需宽度超过授权。',
  foot: '安装件孔边净料不足 1 mm。',
  side: '侧边净料不足 1 mm。',
  base: '基座右侧孔边净料不足 1 mm。',
  roof: '盲孔底部剩余厚度不足 1 mm。',
  band: '孔组侵入原 16 mm 支承带。',
  seat: '基座孔过于靠近支承座。',
  outside: '头部超出外侧界限。',
  ring: '头下承压环宽不足 0.5 mm。',
  head: '紧固件头部到基座右缘不足 0.1 mm。',
  fit: '肩部单边余隙小于 0.02 mm。',
  turn: '当前间隙无法保证转角上限。',
  depth: '进给起点余量低于 0.5 mm。',
}
type Layout = {
  digest: string
  top: { deficit: number; available: number }
  maxWidth: number
  span: number
  pitch: number
  axis: number
  range: number[]
  fit: number
  play: number
  room: number
  blocked: string[]
  misses: string[]
  web: Record<string, number>
}
type Basis = Omit<typeof initial, 'axis'> & {
  axis: string | null
  parent: Pick<ChainResult, 'request' | 'receipt'>
}
type JointResult = {
  layout: Layout
  request: { basis: Basis; confirmed: true; preview: string }
  source: Omit<ChainResult, 'head' | 'meshes'>
  state: 'pass' | 'review' | 'fail'
  head: number
  receipt: string
  unproven: string[]
  meshes: Record<'carrier' | 'base' | 'fastener' | 'driver' | 'floor', MeshData>
  proof: {
    positions: { origin: XYZ; annulus: number; floor: { status: string } }[]
    contact: number
    protected: number
    rays: { code: string; status: string }[]
    certificates: Record<string, { lower: number; safe: boolean }>
  }
}
const views = ['进给通道', '孔组与轴肩', '基座孔位', '总装位置']
const fmt = (v: number) => String(Number(v.toFixed(5)))

export function Joint({
  brand,
  item,
  state,
  report,
  neighbor,
  head,
  x,
  station,
  back,
  chain,
}: Omit<ComponentProps<typeof Chain>, 'primary'> & { chain?: ChainResult }) {
  const [held, openHeld] = useState(false)
  const [draft, update] = useState(initial)
  const [basis, setBasis] = useState<Basis>()
  const [layout, analyze] = useState<Layout>()
  const [result, show] = useState<JointResult>()
  const [resumed, resume] = useState<JointResult['source']>()
  const [confirmed, confirm] = useState(false)
  const [cpu, setCpu] = useState(false)
  const [view, changeView] = useState(0)
  const [feed, move] = useState(0)
  const [busy, work] = useState('')
  const [message, tell] = useState('')
  const [error, warn] = useState('')
  const [selection, select] = useState<Selection>({ slot: 'single', face: 'part' })
  const file = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLElement>(null)
  const stale = Math.max(head, chain?.head ?? 0, result?.head ?? 0) !== item.placement.base
  const source = result?.source ?? resumed ?? chain
  const same = !!chain && chain.receipt === source?.receipt
  const editable = !!source && !stale
  const ready = Object.entries(draft).every(([k, v]) => k === 'axis' || v.trim())
  const plan = layout
  const limits = source?.plan
  const sizing = source && limits?.[source.request.choice]
  const reset = () => {
    analyze(undefined)
    show(undefined)
    setBasis(undefined)
    confirm(false)
    tell('')
    warn('')
    changeView(0)
    move(0)
  }
  async function send(action: 'preview' | 'verify' | 'export' | 'reopen', zip?: File) {
    if (busy) return
    const fresh = source && {
      ...draft,
      axis: draft.axis.trim() || null,
      parent: { request: source.request, receipt: source.receipt },
    }
    const body =
      action === 'preview'
        ? { basis: fresh, x }
        : action === 'export'
          ? { request: result?.request, receipt: result?.receipt }
          : { basis, confirmed, preview: plan?.digest }
    warn('')
    tell('')
    work(
      {
        preview: '计算边距',
        verify: '重建两件并复核原工位',
        export: '复核连接并打包',
        reopen: '核对原始工位与连接',
      }[action]
    )
    if (panel.current) panel.current.scrollTop = 0
    try {
      if (zip && zip.size > 2097152) throw Error('连接包超过 2 MiB。')
      const r = await fetch(
        '/api/projects/support/incoming/joint' + (action === 'verify' ? '' : '/' + action),
        {
          method: 'POST',
          headers: {
            'X-Cad-Intent': 'local-workbench',
            'Content-Type': zip ? 'application/zip' : 'application/json',
          },
          body: zip ?? JSON.stringify(body),
        }
      )
      if (!r.ok) {
        const err = await r.json().catch(() => null)
        throw Error(typeof err?.detail === 'string' ? err.detail : '请核对尺寸、来源与对应工位。')
      }
      if (action === 'export') {
        const url = URL.createObjectURL(await r.blob())
        const link = document.createElement('a')
        link.href = url
        link.download = 'joint-' + result!.receipt.slice(0, 10) + '.zip'
        link.click()
        window.setTimeout(() => URL.revokeObjectURL(url), 10000)
        tell('已导出安装件、基座、F2 占位体和复核依据。')
      } else if (action === 'preview') {
        setBasis(fresh)
        analyze(await r.json())
        confirm(false)
      } else {
        const next: JointResult = await r.json()
        const origin = next.source.request.basis.parent.request
        if (
          origin.review.id !== item.ref.id ||
          origin.review.seal !== item.ref.seal ||
          origin.station !== station ||
          next.source.source.pose.x !== x
        )
          throw Error('请先选择连接包对应的原评估和测量工位。')
        if (!zip && next.layout.digest !== plan?.digest) throw Error('与分析依据不一致，请重新核对。')
        if (zip) {
          tell('连接包已按原工位复算。')
          const { parent, axis, ...fields } = next.request.basis
          if (parent.receipt !== next.source.receipt) throw Error('原尺寸链记录不一致。')
          resume(next.source)
          update({ ...fields, axis: axis ?? '' })
        }
        show(next)
        setBasis(next.request.basis)
        analyze(next.layout)
        confirm(true)
        changeView(0)
        move(0)
      }
    } catch (e) {
      warn(e instanceof Error ? e.message : '核查失败，请重试。')
    } finally {
      work('')
    }
  }
  const shift: XYZ = [x - item.placement.x, 0, 0]
  const world: ComparisonLayers['chunks'] = [
    { mesh: report.mesh, color: 0x248c9c, shift },
    ...(neighbor ? [{ mesh: neighbor, color: fixedColor }] : []),
  ]
  let bounds = include(
    report.bounds.map((v, i) => (i % 3 === 0 ? v + shift[0] : v)),
    item.adjustment?.neighbors?.[0]?.bounds
  )
  const layers: ComparisonLayers = { local: false, chunks: world, outlines: [] }
  let note = '检测头与原支承带锁定'
  let probe = '连接孔轴'
  if (result && plan && basis) {
    const m = result.meshes
    const floorZ = 20 - Number(basis.depth)
    const cx = plan.axis,
      y = plan.pitch / 2
    const base = { mesh: m.base, color: 0x91a3b8 }
    const carrier = { mesh: m.carrier, color: 0x4568bd }
    const drivers = view === 0
    const positions = result.proof.positions.map((p) => insertion(p.origin, drivers ? feed : 14))
    layers.local = view !== 3
    layers.chunks = view === 3 ? [...world, base, carrier] : view === 2 ? [base] : []
    if (view === 1) layers.outlines = [m.base, m.carrier]
    if (drivers) layers.chunks.push({ mesh: m.floor, color: plan.room < 0.5 ? 0xe47741 : 0x91a3b8 })
    if (view !== 2)
      for (const origin of positions) {
        layers.chunks.push({ mesh: m.fastener, shift: origin, color: 0xb47626 })
        if (drivers)
          layers.chunks.push({
            mesh: m.driver,
            shift: origin,
            color: plan.room + feed < 0 ? 0xc94c25 : 0x13858a,
          })
      }
    if (drivers) {
      layers.outlines = [m.base]
      bounds = [cx - 7, -y - 6, Math.min(floorZ - 1, -13), cx + 7, y + 6, 35]
      layers.probe = [
        [cx, -y, floorZ],
        [cx, -y, feed - 12],
      ]
      probe = '工具到下方边界'
      note = '当前有向净距 ' + fmt(plan.room + feed) + ' mm'
    } else if (view === 2) {
      bounds = [cx - 12, -20, 19, cx + 10, 20, 31]
      layers.probe = [
        [cx, -y, 30],
        [cx, y, 30],
      ]
      probe = '基座两孔中心距'
      note = '基座孔距 ' + fmt(plan.pitch) + ' mm'
    } else {
      bounds =
        view === 3
          ? include(bounds, [-36, -24, 18, 40, 24, 76])
          : [cx - 8, -y - 5, 17, cx + 8, y + 5, 36]
      layers.probe = [
        [cx, -y, 18],
        [cx, -y, 34],
      ]
      note = '共同轴线 X ' + fmt(cx) + ' · Y ±' + fmt(y)
    }
  } else if (same && chain) {
    const parent = chain.meshes[0]
    layers.chunks.push({ mesh: parent.base, color: 0x91a3b8 }, { mesh: parent.carrier, color: 0x4568bd })
    bounds = include(bounds, [-36, -24, 20, 40, 24, 76])
    if (sizing && limits) {
      const l = limits.face - sizing.toe
      layers.probe = [
        [l, -8, 30 + sizing.wall],
        [limits.face, -8, 30 + sizing.wall],
      ]
      probe = '原底脚上装宽度'
      note = '立板前可用 ' + fmt(sizing.toe) + ' mm'
    }
  }
  const passed = result?.state === 'pass'
  if (held && passed && plan && limits && !stale)
    return (
      <Attitude
        brand={brand}
        compare
        initial={{
          ...result.meshes,
          head: moveMesh(report.mesh, [1, 0, 0, shift[0], 0, 1, 0, 0, 0, 0, 1, 0]),
          ...(neighbor ? { neighbor } : {}),
        }}
        pitch={plan.pitch}
        play={plan.play}
        axis={plan.axis}
        mount={limits.inputs.mount}
        codes={result.proof.rays.map((r) => r.code)}
        parent={{ request: result.request, receipt: result.receipt }}
        back={() => openHeld(false)}
      />
    )
  return (
    <div className="shell seats incoming carrier chain joint">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <button className="seat-back" disabled={!!busy} onClick={back}>
          <ArrowLeft size={16} />
          返回尺寸链
        </button>
        <b>基座连接</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          <input
            ref={file}
            hidden
            type="file"
            accept=".zip"
            onChange={(ev) => {
              const f = ev.target.files?.[0]
              ev.target.value = ''
              if (f) void send('reopen', f)
            }}
          />
          <button className="secondary" disabled={!!busy} onClick={() => file.current?.click()}>
            <FileUp size={15} />
            重开连接包
          </button>
          <button
            className="primary"
            disabled={!passed || stale || !!busy}
            onClick={() => send('export')}
          >
            <Download size={15} />
            导出连接包
          </button>
        </div>
      </header>
      <main className="incoming-main">
        <SupportView
          part={state.instances[32]}
          boundary={state.boundary}
          selection={selection}
          onSelect={select}
          onCpu={setCpu}
          installed
          onToggle={() => {}}
          sample={0}
          obstacle={false}
          incoming={{
            mesh: report.mesh,
            bounds,
            hardware: state.stop,
            released: false,
            conflict: '',
            reveal: false,
            replacementBase: !!result || same,
            probeLabel: probe,
            layers,
          }}
        >
          <div className="incoming-view" aria-live="polite">
            <b>{result ? views[view] : same ? '原安装件 · 公称位置' : '原评估 · 仅显示边界件'}</b>
            <span>{note}</span>
            {result && (
              <span>
                {
                  [
                    '金色紧固件 · 两处进给同时显示',
                    '已隐去实体表面',
                    '仅显示开孔基座',
                    '两处连接已就位',
                  ][view]
                }
              </span>
            )}
          </div>
        </SupportView>
        <aside ref={panel} aria-label="基座连接">
          <section className="ch-intro">
            <div className="incoming-inline">
              <h2>
                <Drill size={16} />
                底脚与基座
              </h2>
              {plan && editable && (
                <button className="incoming-text" disabled={!!busy} onClick={reset}>
                  修改连接条件
                </button>
              )}
            </div>
            <p>
              {item.title} · {station === 'single' ? '单点' : '工位 ' + station}{' '}
              {sizing && ' · 最小贴合 ' + fmt(sizing.width) + ' mm'}
            </p>
            {!source && <p>可重开本工位的原始连接包。新设计请先通过安装尺寸链核查。</p>}
            {stale && <p className="incoming-alert">工位已变更，仅复算历史设计。</p>}
            {message && <p role="status">{message}</p>}
            {busy && <p role="status">{busy}…</p>}
            {error && <p role="alert">{error}</p>}
          </section>
          {editable && !plan && (
            <section className="ch-editor">
              <label>
                连接委托
                <textarea
                  rows={2}
                  maxLength={110}
                  disabled={!!busy}
                  value={draft.instruction}
                  onChange={(e) => update({ ...draft, instruction: e.target.value, authority: '' })}
                />
              </label>
              <div className="cr-mark">
                {['只查上装', example].map((s, i) => (
                  <button
                    key={s}
                    disabled={!!busy}
                    onClick={() => update({ ...draft, instruction: s, authority: '' })}
                  >
                    {i ? '下装委托示例' : '只查上装'}
                  </button>
                ))}
              </div>
              <p>保护 Y ±8 的支承带。上方若放不下，比较从下方装入一对 F2 带肩紧固件。尺寸单位为 mm。</p>
              <div className="cr-fields">
                {(Object.keys(labels) as (keyof typeof labels)[]).map((k, i) => (
                  <label key={k}>
                    {labels[k]}
                    <input
                      disabled={!!busy}
                      value={draft[k]}
                      inputMode={i < 5 ? 'decimal' : 'text'}
                      maxLength={64}
                      placeholder={k === 'axis' ? '自动选位' : i >= 5 ? '文件与版次' : undefined}
                      onChange={(e) => update({ ...draft, [k]: e.target.value })}
                    />
                  </label>
                ))}
              </div>
              <p>净深由基座底面 Z 20 向下量。两件的孔位偏差分别计入，输入单边半径。</p>
              <details>
                <summary>F2 练习规格与适用范围</summary>
                <p>
                  肩 Ø2.40 ±0.01，通孔 Ø2.80 ±0.02，头 Ø4.4，工具 Ø5。盲孔用 Ø2 深 4
                  的螺纹包络。按外部工装定位，肩部限制转动。尚需校核预紧与保持能力。
                </p>
              </details>
              <div className="ch-actions">
                <button className="primary" disabled={!ready || !!busy} onClick={() => send('preview')}>
                  分析连接
                </button>
              </div>
            </section>
          )}
          {plan && basis && (
            <>
              {result && (
                <section className="ch-proof">
                  <div className="incoming-inline">
                    <h3 className={passed ? 'incoming-ok' : 'incoming-alert'}>
                      {passed
                        ? '连接几何通过'
                        : result.state === 'review'
                          ? '连接证据不足'
                          : '连接条件不满足'}
                    </h3>
                    <small>F2 · 两处</small>
                  </div>
                  {passed && !stale && (
                    <button disabled={!!busy} className="secondary" onClick={() => openHeld(true)}>
                      核查测量姿态
                    </button>
                  )}
                  <div className="cr-mark">
                    {views.map((name, i) => (
                      <button key={name} aria-pressed={view === i} onClick={() => changeView(i)}>
                        {name}
                      </button>
                    ))}
                  </div>
                  {view === 0 ? (
                    <div className="joint-feed">
                      <label>
                        装入行程 <b>{feed} / 14 mm</b>
                        <input
                          aria-label="装入行程"
                          type="range"
                          min="0"
                          max="14"
                          step="0.5"
                          value={feed}
                          onChange={(e) => move(Number(e.target.value))}
                        />
                      </label>
                      <p>
                        {summarize(plan.room + feed)}。
                        {result.proof.positions[0].floor.status === 'interference'
                          ? '起点包络与边界实体相交。'
                          : '按完整直线行程判定。'}
                      </p>
                    </div>
                  ) : view === 1 ? (
                    <p>
                      肩 Ø2.4，孔 Ø2.8。盲孔深 4，公称旋入 3，孔底留 1。头下贴合{' '}
                      {fmt(result.proof.positions[0].annulus)} mm² / 处。
                    </p>
                  ) : view === 2 ? (
                    <p>
                      孔组 X {plan.axis} · Y ±{plan.pitch / 2}。两孔均贯穿基座。右侧最小净料{' '}
                      {plan.web.base} mm。
                    </p>
                  ) : (
                    <p>
                      公称贴合面积 {fmt(result.proof.contact)} mm²，原支承带保留{' '}
                      {fmt(result.proof.protected)} mm²。检测头与邻件保持原位。
                    </p>
                  )}
                  {result.unproven.length > 0 && (
                    <p className="incoming-alert">
                      待证实　{result.unproven.map((k) => reasons[k] ?? k).join('、')}
                    </p>
                  )}
                  <details>
                    <summary>取轴、固定边界与测量</summary>
                    <p>原尺寸链已复算。加宽后的安装件重新检查最长测量线，工具和紧固件按包络核查。</p>
                    <p>
                      {result.proof.rays
                        .map((r) => r.code + ' ' + (r.status === 'clear' ? '畅通' : '待查'))
                        .join(' · ')}
                    </p>
                    {Object.entries(result.proof.certificates)
                      .sort(([a], [b]) => a.localeCompare(b))
                      .map(([key, r]) => (
                        <p className={r.safe ? '' : 'incoming-alert'} key={key}>
                          {summarizeObject(key)}　下界 {fmt(r.lower)} mm
                        </p>
                      ))}
                  </details>
                </section>
              )}
              <section className="ch-analysis">
                {!result && (
                  <>
                    <h3>原底脚能从上方装入吗</h3>
                    <p>
                      上方可用 {plan.top.available}，孔半径 1.4、净料 1 和工具半径 2.5 合计至少 4.9。
                      {plan.top.deficit > 0 ? (
                        <strong className="incoming-alert">还差 {fmt(plan.top.deficit)} mm。</strong>
                      ) : (
                        '还需验证装入空间。'
                      )}{' '}
                      原支承带内不允许开孔。
                    </p>
                  </>
                )}
                <h3>下装方案 · {result ? '已复核' : '尺寸预览'}</h3>
                <div className="ch-size">
                  <span>
                    总宽 <b>{plan.span}</b>
                  </span>
                  <span>
                    孔组 X <b>{plan.axis}</b>
                  </span>
                  <span>
                    孔距 <b>{plan.pitch}</b>
                  </span>
                </div>
                <div className="ch-metrics">
                  <div>
                    <small>单边余隙</small>
                    <b className={plan.fit < 0.02 ? 'incoming-alert' : ''}>{fmt(plan.fit)}</b>
                  </div>
                  <div>
                    <small>转角上界</small>
                    <b className={plan.misses.includes('turn') ? 'incoming-alert' : ''}>
                      {fmt(plan.play)}°
                    </b>
                  </div>
                  <div>
                    <small>起点净距</small>
                    <b className={plan.room < 0.5 ? 'incoming-alert' : ''}>{fmt(plan.room)}</b>
                  </div>
                </div>
                <p>
                  基座孔到右边净料 {plan.web.base}。安装件从 16 加宽至 {plan.span}，侧边净料{' '}
                  {plan.web.side}。
                  {plan.range[0] <= plan.range[1]
                    ? '孔组 X 范围 ' + plan.range.map(fmt).join(' 至 ') + '。'
                    : '孔组 X 无可用位置。'}
                </p>
                {[...plan.blocked, ...plan.misses].map((k) => (
                  <p key={k} className="incoming-alert">
                    {reasons[k]}
                    {k === 'depth' && '至少需 32.5 mm。'}
                    {k === 'permission' && '需改型时，请修改委托并提供依据。'}
                  </p>
                ))}
                <details>
                  <summary>核算过程和依据</summary>
                  {sizing && (
                    <p>
                      与原件相比，两件合计净增约{' '}
                      {Math.round(
                        (plan.span - 16) * sizing.wall * (46 + sizing.toe) - Math.PI * (8 + 39.2)
                      )}{' '}
                      mm³，未计紧固件。原 Y ±8 支承带不钻孔。
                    </p>
                  )}
                  <p>
                    盲孔到内外缘净料下界 {plan.web.foot}，孔底剩余厚度下界 {plan.web.roof}。头下最小环宽{' '}
                    {plan.web.ring}。均为 mm。
                  </p>
                  <p>
                    最小径向余隙 = 0.185 − 共同偏移 {limits?.inputs.mount} − 2 × {basis.radial}
                    。每件孔位误差按径向上限计。
                  </p>
                  <p>
                    按双肩中心距计算转角上界 2 × asin((0.215 + 2 × {basis.radial}) / {basis.pitch})。要求
                    ≤ {basis.turn}°。装入时由外部工装定位，不能用肩部间隙保证测量精度。
                  </p>
                  <p>
                    从 Z 20 下方进入。螺杆 13、导入间距 1、头高 2、工具 16，共占深 32，另需 0.5。可用{' '}
                    {basis.depth}。
                  </p>
                  <p>
                    {basis.instruction} · {basis.hardware} · {basis.process} · {basis.access} ·{' '}
                    {basis.authority}
                  </p>
                </details>
                {!result && editable && plan.blocked.length === 0 && (
                  <>
                    <label className="cr-check">
                      <input
                        type="checkbox"
                        disabled={!!busy}
                        checked={confirmed}
                        onChange={(e) => confirm(e.target.checked)}
                      />
                      已确认开孔、加宽、下装许可与练习规格
                    </label>
                    <div className="ch-actions">
                      <button
                        className="primary"
                        disabled={!!busy || !confirmed}
                        onClick={() => send('verify')}
                      >
                        重建并核查连接
                      </button>
                    </div>
                  </>
                )}
              </section>
            </>
          )}
          <p className="incoming-note">
            仅为几何候选。偏差按孔位和原 X
            尺寸链计。实际螺纹、夹紧与定位保持、材料、强度、装配顺序及测量精度待核。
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
        <span className="foot-right">
          工位只读 <i /> mm
        </span>
      </footer>
    </div>
  )
}

function summarizeObject(key: string) {
  const [part, obj, leg] = key.split('-')
  const name: Record<string, string> = {
    carrier: '安装件',
    driver0: '工具 1',
    driver1: '工具 2',
    seat: '支承座',
    head: '检测头',
    shaft: '轴件',
    neighbor: '固定邻件',
    pin: '定位销',
    retracted: '退回销',
    guide: '导向座',
  }
  return (
    (name[part] ?? part) +
    ' · ' +
    (obj === 'leg' ? '取轴第 ' + (Number(leg) + 1) + ' 段' : (name[obj] ?? obj))
  )
}
