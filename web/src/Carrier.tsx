import { useState, useRef } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, Download, FileUp, Box, ScanLine } from 'lucide-react'
import { SupportView } from './SupportView'
import { version, type MeshData, type Selection, type XYZ } from './model'
import { include, marker, type Contact, fixedColor } from './Neighbor'
import { sightPoints, type Shot, type Sight } from './Sight'
import type { Item } from './ReviewPanel'
import type { State, Report } from './Incoming'
import './carrier.css'

const service = '/api/projects/support/incoming/carrier'
const initial = {
  headSource: '',
  baseSource: '',
  outside: '40',
  bearing: '5',
  wall: '6',
  toe: '3',
  confirmed: false,
}
type Request = typeof initial & { station: 'single' | 'A' | 'B'; review: Item['ref'] }
export type Trial = {
  request: Request
  receipt: string
  mesh: MeshData
  nominal: boolean
  head: number
  suggestion: null | { wall: number; toe: number }
  geometry: {
    bounds: number[]
    volume: number
    areas: { head: number; base: number }
    contacts: Record<string, Contact & { required?: number }>
    segments: { gap: number; meets: boolean }[]
    issues: string[]
    station: { shaftZ: number }
    rays: {
      code: string
      source: Sight
      origin: XYZ
      end: XYZ
      distance: number
      channel: { status: 'blocked' | 'review' | 'clear'; id: string; gap?: number; point?: XYZ }
    }[]
  }
}
const names: Record<string, string> = {
  seat: '支承座',
  shaft: '落座轴',
  guide: '导向座',
  pin: '定位销',
  retracted: '退回销',
  neighbor: '固定邻件',
  head: '检测头',
  base: '基座',
  bearing: '贴合宽度不足',
  outside: '越过外侧上限',
  path: '取轴路径净空不足',
}
const display = (n: number) => Number(n.toFixed(6))
function start(x: number) {
  const face = x + 6
  return {
    ...initial,
    wall: String(Math.max(4, Math.min(6, Math.floor((40 - face) * 100 + 1e-8) / 100))),
    toe: String(Math.min(8, Math.max(1, Math.floor((face - 31) * 100 + 1e-8) / 100))),
  }
}

export function Carrier({
  brand,
  item,
  report,
  state,
  head,
  neighbor,
  back,
}: {
  brand: ReactNode
  item: Item
  report: Report
  state: State
  head: number
  neighbor?: MeshData
  back: () => void
}) {
  const [chain, openChain] = useState<typeof import('./Chain')>()
  async function loadChain() {
    if (busy) return
    setBusy('加载尺寸链')
    setError('')
    try {
      openChain(await import('./Chain'))
    } catch {
      setError('未能加载尺寸链，请检查工作台连接后重试。')
    } finally {
      setBusy('')
    }
  }
  const trace = item.adjustment!
  const group = trace.inspection
  const sites = group?.coverage.layouts ?? [
    { station: 'single', index: trace.selected, codes: ['单点'] },
  ]
  const indices = [...new Set(sites.map((s) => s.index))].sort((a, b) => a - b)
  const [station, choose] = useState((sites.find((s) => s.index === trace.selected) ?? sites[0]).station)
  const site = sites.find((s) => s.station === station)!
  const x = group?.positions[indices.indexOf(site.index)].pose.x ?? item.placement.x
  const [draft, setDraft] = useState(() => start(x))
  const [trial, setTrial] = useState<Trial>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [note, tell] = useState('')
  const [focus, setFocus] = useState('seat')
  const [cpu, setCpu] = useState(false)
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const file = useRef<HTMLInputElement>(null)
  const g = trial?.geometry
  const stale = Math.max(head, trial?.head ?? 0) !== item.placement.base
  const face = display(x + 6)
  const ray = g?.rays.find((r) => focus === 'ray-' + r.code)
  const shot: Shot | undefined = ray
    ? {
        at: 0,
        shift: [0, 0, 0],
        origin: ray.origin,
        end: ray.end,
        distance: ray.distance,
        reason: 'hit',
        status: ray.channel.status === 'clear' ? 'pass' : 'fail',
        block: ray.channel.status === 'clear' ? undefined : ray.channel,
      }
    : undefined
  const seat = g?.contacts.seat
  const margins =
    trial?.nominal && g && seat
      ? [
          seat.gap === 1 && '支承座净空',
          g.areas.base === Number(draft.bearing) * 16 && '贴合宽度',
          g.bounds[3] === Number(draft.outside) && '外侧空间',
        ].filter(Boolean)
      : []
  const suggested = trial?.suggestion
  const shift: XYZ = [x - item.placement.x, 0, 0]
  function modify(patch: Partial<typeof draft>) {
    setDraft({ ...draft, confirmed: false, ...patch })
    setTrial(undefined)
    setError('')
    setFocus('seat')
    tell('')
  }
  function edit(key: keyof Omit<typeof initial, 'confirmed'>, value: string) {
    modify({ [key]: value, confirmed: (key === 'wall' || key === 'toe') && draft.confirmed })
  }
  async function run(action: 'build' | 'repair' | 'export' | 'reopen', archive?: File) {
    if (busy) return
    const sizes =
      action === 'repair' && suggested
        ? { wall: String(suggested.wall), toe: String(suggested.toe) }
        : {}
    const request = {
      ...draft,
      ...sizes,
      review: item.ref,
      station,
      interface: 'rear-x-5',
      pad: 'base-top-30',
      joint: 'face-pad',
    }
    if (action === 'build' || action === 'repair') modify({ ...draft, ...sizes })
    setBusy(
      {
        build: '正在重建和核查',
        repair: '正在核查建议尺寸',
        export: '正在复算交接包',
        reopen: '正在核实原包',
      }[action]
    )
    setError('')
    tell('')
    try {
      if (archive && archive.size > 2 * 1024 * 1024) throw Error('安装件包超过 2 MiB')
      const exporting = action === 'export'
      const res = await fetch(service + (archive ? '/reopen' : exporting ? '/export' : ''), {
        method: 'POST',
        headers: {
          'X-Cad-Intent': 'local-workbench',
          'Content-Type': archive ? 'application/zip' : 'application/json',
        },
        body:
          archive ??
          JSON.stringify(exporting ? { request: trial!.request, receipt: trial!.receipt } : request),
      })
      if (!res.ok) {
        const reason = await res.json().catch(() => null)
        throw Error(typeof reason?.detail === 'string' ? reason.detail : '请核对工位、输入范围与依据。')
      }
      if (exporting) {
        const url = URL.createObjectURL(await res.blob())
        const link = document.createElement('a')
        link.href = url
        link.download = 'carrier-' + station + '-' + trial!.receipt.slice(0, 10) + '.zip'
        link.click()
        window.setTimeout(() => URL.revokeObjectURL(url), 10000)
        tell('已导出原生件、STEP 和复核记录。')
        return
      }
      const data: Trial = await res.json()
      const req = data.request
      if (req.review.id !== item.ref.id || req.review.seal !== item.ref.seal)
        throw Error('原包属于另一条评估，请先打开对应记录。')
      choose(req.station)
      const { headSource, baseSource, wall, toe, bearing, outside, confirmed } = req
      setDraft({ headSource, baseSource, wall, toe, bearing, outside, confirmed })
      setTrial(data)
      setFocus('seat')
      tell(archive ? '原包已复算，结果一致。' : action === 'repair' ? '已采用建议尺寸重算。' : '')
    } catch (e) {
      setError(e instanceof Error ? e.message : '无法核实，请重试。')
    } finally {
      setBusy('')
    }
  }
  const dims = [
    ['outside', '外侧上限 X', '36–48'],
    ['bearing', '贴合宽度下限', '1–8'],
    ['wall', '板厚', '4–8'],
    ['toe', '底脚内伸', '1–8'],
  ] as const
  const viewBounds = report.bounds.map((v, i) => (i % 3 === 0 ? v + shift[0] : v))
  if (chain)
    return (
      <chain.Chain
        brand={brand}
        item={item}
        report={report}
        state={state}
        head={head}
        x={x}
        primary={trial}
        station={station}
        neighbor={neighbor}
        back={() => openChain(undefined)}
      />
    )
  return (
    <div className="shell seats incoming carrier">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <button className="seat-back" disabled={!!busy} onClick={back}>
          <ArrowLeft size={16} />
          返回评估
        </button>
        <b>检测头安装件</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          <input
            type="file"
            accept=".zip"
            hidden
            ref={file}
            onChange={(e) => {
              const a = e.target.files?.[0]
              e.target.value = ''
              if (a) void run('reopen', a)
            }}
          />
          <button className="secondary" disabled={!!busy} onClick={() => file.current?.click()}>
            <FileUp size={15} />
            重开安装件包
          </button>
          <button
            className="primary"
            disabled={!!busy || stale || !trial?.nominal}
            onClick={() => run('export')}
          >
            <Download size={15} />
            导出设计包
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
            bounds: include(include(viewBounds, trace.neighbors?.[0]?.bounds), g?.bounds),
            hardware: state.stop,
            released: false,
            conflict: seat && !seat.passed ? 'site-seat' : '',
            reveal: false,
            shot,
            probeLabel: '底脚至支承座',
            layers: {
              local: false,
              chunks: [
                { mesh: report.mesh, color: 0x248c9c, shift },
                ...(neighbor ? [{ mesh: neighbor, color: fixedColor }] : []),
                ...(trial ? [{ mesh: trial.mesh, color: trial.nominal ? 0x4568bd : 0xe47741 }] : []),
              ],
              outlines: [],
              probe: shot && ray && g ? sightPoints(shot, ray.source, g.station.shaftZ) : marker(seat),
            },
          }}
        >
          <div className="incoming-view" aria-live="polite">
            <b>
              {station === 'single' ? '单点' : '工位 ' + station} · {site.codes.join(' / ')}
            </b>
            <span>
              {ray
                ? ray.code + ' 工作距离 ' + display(ray.distance) + ' mm'
                : seat
                  ? '支承座 ' +
                    (seat.status === 'interference'
                      ? '干涉 ' + display(seat.volume) + ' mm³'
                      : '净空 ' + display(seat.gap) + ' mm')
                  : '检测头原点 X ' + display(x) + ' mm'}
            </span>
            <span>青色 检测头{trial ? (trial.nominal ? '　蓝色 安装件' : '　橙色 安装件') : ''}</span>
          </div>
        </SupportView>
        <aside aria-label="安装件设计">
          <section>
            <div className="incoming-inline">
              <h2>
                <Box size={17} />L 形安装件
              </h2>
              <small>公称草案 · mm</small>
            </div>
            <p>
              {item.title} · {trace.request.inspection?.source ?? trace.request.sight?.source}
            </p>
            {sites.length > 1 ? (
              <label>
                分工位置
                <select
                  disabled={!!busy}
                  value={station}
                  onChange={(e) => {
                    const next = sites.find((s) => s.station === e.target.value)!
                    choose(next.station)
                    modify(start(group!.positions[indices.indexOf(next.index)].pose.x))
                  }}
                >
                  {sites.map((s) => (
                    <option key={s.station} value={s.station}>
                      {s.station} · {s.codes.join(' / ')}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
            <p>
              贴面 X {face} · Ø5 通孔轴线沿 X，Y 0，Z 67
              <br />
              基座顶面 Z 30 · 接合区 Y ±8 · 面接合假设
            </p>
            <button disabled={!!busy} className="incoming-text" onClick={loadChain}>
              安装尺寸链
            </button>
            {stale && <p role="alert">当前工位已改变，仅能复算历史包。</p>}
          </section>
          <section>
            <div className="cr-fields">
              {(['headSource', 'baseSource'] as const).map((key, i) => (
                <label key={key}>
                  {i ? '基座与空间依据' : '检测头接口依据'}
                  <input
                    disabled={stale || !!busy}
                    placeholder={i ? '布置图及版次' : '接口图及版次'}
                    value={draft[key]}
                    maxLength={64}
                    onChange={(e) => edit(key, e.target.value)}
                  />
                </label>
              ))}
              {dims.map(([key, label, range]) => (
                <label key={key}>
                  {label} <small>{range}</small>
                  <input
                    disabled={stale || !!busy}
                    inputMode="decimal"
                    aria-label={label + ' mm'}
                    value={draft[key]}
                    onChange={(e) => edit(key, e.target.value)}
                  />
                </label>
              ))}
            </div>
            <label className="cr-check">
              <input
                type="checkbox"
                checked={draft.confirmed}
                disabled={!!busy || stale || !draft.headSource.trim() || !draft.baseSource.trim()}
                onChange={(e) => modify({ confirmed: e.target.checked })}
              />
              已核对接口、空间、贴合要求和连接假设
            </label>
            <button
              className="primary incoming-wide"
              disabled={!!busy || stale || !draft.confirmed}
              onClick={() => run('build')}
            >
              {busy || '生成并核查'}
            </button>
            {error && <p role="alert">{error}</p>}
            {note && <p role="status">{note}</p>}
          </section>
          {g && trial && seat && (
            <section className="cr-proof">
              <h3 className={trial.nominal ? 'incoming-ok' : 'incoming-alert'}>
                <ScanLine size={16} />
                {trial.nominal ? '公称几何通过' : '需要改型'}
                <small>OCCT · 1 个实体</small>
              </h3>
              {!trial.nominal && (
                <p className="incoming-alert">
                  {g.issues
                    .map((id) =>
                      id.startsWith('ray-')
                        ? id.slice(4) + ' 通道待查'
                        : id === 'seat'
                          ? seat.status === 'interference'
                            ? '支承座干涉 ' + display(seat.volume) + ' mm³'
                            : '支承座净空不足 1 mm'
                          : (names[id] ?? id) + (id === 'neighbor' ? '净空不满足要求' : '')
                    )
                    .join(' · ')}
                </p>
              )}
              {!trial.nominal &&
                (suggested &&
                (suggested.wall !== Number(draft.wall) || suggested.toe !== Number(draft.toe)) ? (
                  <>
                    <p>
                      保留支承座 1 mm 净空，试用板厚 {suggested.wall}、底脚内伸 {suggested.toe} mm。
                    </p>
                    <button
                      className="secondary"
                      disabled={stale || !!busy}
                      onClick={() => run('repair')}
                    >
                      按建议重算
                    </button>
                  </>
                ) : (
                  <p>请复核空间和支承要求，当前没有其他建议尺寸。</p>
                ))}
              <p>
                贴合面积　检测头 {display(g.areas.head)} · 基座 {display(g.areas.base)} mm²
                <br />
                取轴最小净空 {display(Math.min(...g.segments.map((s) => s.gap)))} mm · 目标 ≥{' '}
                {trace.target} mm
              </p>
              {margins.length > 0 && (
                <p className="incoming-alert">{margins.join('、')}已到边界，未留偏差余量。</p>
              )}
              <div className="cr-mark">
                <button aria-pressed={focus === 'seat'} onClick={() => setFocus('seat')}>
                  支承座 {seat.status === 'interference' ? '干涉' : display(seat.gap) + ' mm'}
                </button>
                {g.rays.map((r) => (
                  <button
                    key={r.code}
                    aria-pressed={focus === 'ray-' + r.code}
                    onClick={() => setFocus('ray-' + r.code)}
                  >
                    {r.code} {r.channel.status === 'clear' ? '通畅' : '待查'}
                  </button>
                ))}
              </div>
              {ray && (
                <p>
                  {ray.source.source} · 测量线至安装件{' '}
                  {ray.channel.gap != null ? display(ray.channel.gap) + ' mm' : '待核'}
                </p>
              )}
              <details>
                <summary>实体和净空明细</summary>
                体积 {display(g.volume)} mm³ · X {display(g.bounds[0])} 至 {display(g.bounds[3])}
                {Object.entries(g.contacts).map(([id, q]) => (
                  <div key={id}>
                    {names[id] ?? id}　
                    {q.status === 'interference'
                      ? '干涉 ' + display(q.volume) + ' mm³'
                      : q.status === 'contact'
                        ? '接触'
                        : display(q.gap) + ' mm'}
                    {q.required != null ? ' / 目标 ≥ ' + q.required + ' mm' : ''}
                  </div>
                ))}
                <small>回执 {trial.receipt}</small>
              </details>
            </section>
          )}
          <p className="incoming-note">
            只核查当前工位的公称几何。紧固与防转、制造、刚度、测量能力、安装顺序、带件调节及偏差仍待验证。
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
          工位只读 <i /> mm
        </span>
      </footer>
    </div>
  )
}
