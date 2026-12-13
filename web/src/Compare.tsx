import { useEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, ArrowDownUp, Check, CircleAlert, Download, Layers, ScanLine, X } from 'lucide-react'
import { version } from './model'
import type { MeshData, Selection, Relation } from './model'
import type { Report, State } from './Incoming'
import { SupportView } from './SupportView'
import { checked, get, service, shortDate } from './ReviewPanel'
import type { Item } from './ReviewPanel'
import { Adjustment } from './Adjustment'
import './comparison.css'

type Side = 'before' | 'after'
type View = Side | 'difference'
type Zone = { volume: number; bounds: number[]; overlap: Record<string, number>; mesh: MeshData }
type Pair = [number, number]
type Static = { point: Pair; before: Relation; after: Relation }
type Result = {
  basis: string
  before: Report
  after: Report
  added: number
  removed: number
  shared: number
  sharedMesh: MeshData | null
  plus: Zone[]
  minus: Zone[]
  positions: (Static | null)[]
}
export type RecordPair = { before: Item; after: Item; reference: Side; result: Result; state: State }
type Listing = { items: (Item | { broken: true; id: string })[]; next: string | null; head: number }
type CheckRow = {
  name: string
  id: string
  before: Relation
  after: Relation
  point: Pair
  released: boolean
  static?: Static | null
}
const labels: Record<string, string> = {
  seat: '支承座',
  base: '基座',
  shaft: '轴件落座',
  guide: '导向座',
  pin: '销定位',
  retracted: '销退回',
}
const directions = { before: '旧件', after: '新件' }
const modes = { before: '旧件', difference: '差异', after: '新件' }
const addColor = 0xf07429,
  cutColor = 0x1885ad,
  material = 0xb2c1d4
const locationOf = (record: Item) => {
  const p = record.placement
  return '(' + [p.x, p.y, p.z].join(', ') + ') mm · (' + [p.rx, p.ry, p.rz].join(', ') + ')°'
}
const pointLabel = (point: Pair) => 'Y ' + point[0] + ' · Z ' + point[1]
function metric(r: Relation) {
  return r.status === 'interference'
    ? '干涉 ' + r.volume + ' mm³'
    : r.status === 'contact'
      ? '接触'
      : ('meets' in r && !r.meets ? '不足 ' : '分离 ') + r.gap + ' mm'
}
function checks(result: Result): CheckRow[] {
  const a = result.before,
    b = result.after
  return [
    ...a.segments.map((leg, i) => ({
      name: '第 ' + (i + 1) + ' 段',
      id: 'leg-' + i,
      before: leg,
      after: b.segments[i],
      point: result.positions[i]?.point ?? leg.start,
      static: result.positions[i],
      released: true,
    })),
    ...Object.keys(a.installed).map((k) => ({
      name: labels[k],
      id: k,
      before: a.installed[k],
      after: b.installed[k],
      point: [0, 0] as Pair,
      released: k === 'retracted',
    })),
    ...a.samples.map((r, i) => ({
      name: pointLabel(r.point),
      id: 'sample-' + i,
      before: r,
      after: b.samples[i],
      point: r.point,
      released: true,
    })),
  ]
}
const severity = (r: Relation) =>
  r.status === 'interference' ? 3 : r.status === 'contact' ? 2 : 'meets' in r && !r.meets ? 1 : 0
function critical(rows: CheckRow[]) {
  return [...rows].sort(
    (a, b) =>
      severity(b.after) - severity(a.after) ||
      severity(b.before) - severity(a.before) ||
      a.after.gap - b.after.gap
  )[0]
}
function combined(a: number[], b: number[]) {
  return a.map((n, i) => (i < 3 ? Math.min(n, b[i]) : Math.max(n, b[i])))
}
function exportData(record: RecordPair) {
  const data = {
    format: 'cad-design/revision-1',
    before: record.before,
    after: record.after,
    reference: record.reference,
    sameDatum: true,
    result: record.result,
  }
  const json = JSON.stringify(data, (k, v) => (k === 'mesh' || k === 'sharedMesh' ? undefined : v), 2)
  const anchor = document.createElement('a')
  anchor.href = URL.createObjectURL(new Blob([json + '\n'], { type: 'application/json' }))
  anchor.download = 'STEP-compare-' + record.result.basis.slice(0, 12) + '.json'
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(anchor.href), 10000)
}

function Choices({
  initial,
  suffix,
  finish,
}: {
  initial: State
  suffix: string
  finish: (d: RecordPair) => void
}) {
  const [items, setItems] = useState<Item[]>([])
  const [next, setNext] = useState<string | null>(null)
  const [broken, setBroken] = useState(false)
  const [first, selectFirst] = useState('')
  const [second, selectSecond] = useState('')
  const [reference, refer] = useState<Side>('before')
  const [approved, approve] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const controller = useRef<AbortController | null>(null)
  const before = items.find((i) => i.ref.id === first)
  const after = items.find((i) => i.ref.id === second)
  async function load(cursor?: string) {
    controller.current?.abort()
    const ctl = new AbortController()
    controller.current = ctl
    setLoading(true)
    fail('')
    try {
      const page = await get<Listing>(service + (cursor ? '?before=' + cursor : ''), ctl.signal)
      if (ctl.signal.aborted) return
      if (initial.revision !== page.head) throw Error('工位已变化，请刷新页面后再比对。')
      const good = page.items.filter((r): r is Item => 'ref' in r)
      setBroken((last) => (!!cursor && last) || good.length < page.items.length)
      setItems((list) => (cursor ? [...list, ...good] : good))
      setNext(page.next)
    } catch (e) {
      if (!ctl.signal.aborted) fail(e instanceof Error ? e.message : '无法读取记录。')
    } finally {
      if (controller.current === ctl) setLoading(false)
    }
  }
  useEffect(() => {
    void load()
    return () => controller.current?.abort()
  }, [])
  async function compare() {
    if (!before || !after || !approved || first === second || busy) return
    const ctl = new AbortController()
    controller.current = ctl
    wait(true)
    fail('')
    try {
      const response = await checked(
        await fetch('/api/projects/support/incoming/compare', {
          method: 'POST',
          signal: ctl.signal,
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({
            before: before.ref,
            after: after.ref,
            reference,
            base: initial.revision,
            sameDatum: approved,
          }),
        })
      )
      const record: RecordPair = await response.json()
      if (ctl.signal.aborted || controller.current !== ctl) return
      if (
        record.before.ref.seal !== before.ref.seal ||
        record.after.ref.seal !== after.ref.seal ||
        record.state.revision !== initial.revision ||
        record.result.before.sha256 !== before.placement.sha256 ||
        record.result.after.sha256 !== after.placement.sha256 ||
        record.reference !== reference
      )
        throw Error('复核依据已变化，请重新选择。')
      finish(record)
    } catch (e) {
      if (!ctl.signal.aborted) fail(e instanceof Error ? e.message : '未能完成复核。')
    } finally {
      if (controller.current === ctl) wait(false)
    }
  }
  function cancel() {
    controller.current?.abort()
    controller.current = null
    wait(false)
    fail('已取消，本次结果不会显示。')
  }
  useEffect(() => {
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape' && busy) cancel()
    }
    window.addEventListener('keydown', escape)
    return () => window.removeEventListener('keydown', escape)
  }, [busy])
  return (
    <>
      <div className="incoming-inline">
        <h2>
          <Layers size={17} />
          选择两份评估
        </h2>
        <button
          disabled={busy || loading}
          className="incoming-text"
          onClick={() => {
            selectFirst('')
            selectSecond('')
            approve(false)
            void load()
          }}
        >
          刷新列表
        </button>
      </div>
      <div className="cmp-choices">
        {loading && !items.length ? (
          <p role="status">读取本项目记录…</p>
        ) : items.length < 2 && !next ? (
          <>
            <p>需要两条已保存的 STEP 评估。先在评估页试放并明确保存，再回来刷新列表。</p>
            <a
              className="incoming-text"
              href={'?support=1&incoming=1' + suffix}
              target="_blank"
              rel="noopener"
            >
              去试放 STEP
            </a>
          </>
        ) : (
          <>
            {(['before', 'after'] as Side[]).map((side) => {
              const a = side === 'before'
              const i = a ? before : after
              return (
                <div key={side}>
                  <div className="incoming-inline">
                    <label htmlFor={'cmp-' + side}>{directions[side]}</label>
                    {a && (
                      <button
                        className="incoming-text"
                        disabled={busy || !before || !after}
                        onClick={() => {
                          selectFirst(second)
                          selectSecond(first)
                          approve(false)
                          fail('')
                        }}
                      >
                        <ArrowDownUp size={14} /> 调换
                      </button>
                    )}
                  </div>
                  <select
                    disabled={busy}
                    id={'cmp-' + side}
                    value={a ? first : second}
                    onChange={(e) => {
                      ;(a ? selectFirst : selectSecond)(e.currentTarget.value)
                      approve(false)
                      fail('')
                    }}
                  >
                    <option value="">请选择记录</option>
                    {items.map((row) => (
                      <option
                        key={row.ref.id}
                        value={row.ref.id}
                        disabled={row.ref.id === (a ? second : first)}
                      >
                        {row.title} · {row.issue} · {version(row.placement.base)} · {shortDate(row)} ·{' '}
                        {row.ref.id.slice(0, 6)}
                      </option>
                    ))}
                  </select>
                  {i && (
                    <p>
                      {i.source} · {i.placement.sha256.slice(0, 12)}
                      <br />
                      {locationOf(i)}
                    </p>
                  )}
                </div>
              )
            })}
          </>
        )}
        {broken && <p>已跳过校验失败的记录。</p>}
        {next && (
          <button disabled={busy || loading} className="incoming-text" onClick={() => void load(next)}>
            载入更多记录
          </button>
        )}
      </div>
      {before && after && (
        <div className="cmp-rules">
          <h3>共同参考位置 · {version(initial.revision)}</h3>
          <p>两件都在当前 Ø32 工位计算。仅套用选中记录的位姿，不套用原工位。</p>
          <div className="cmp-switch">
            {(['before', 'after'] as Side[]).map((side) => (
              <button
                key={side}
                disabled={busy}
                aria-pressed={reference === side}
                onClick={() => {
                  refer(side)
                  approve(false)
                }}
              >
                以{directions[side]}位姿
              </button>
            ))}
          </div>
          <p>{locationOf(reference === 'before' ? before : after)}</p>
          <label className="cmp-confirm">
            <input
              type="checkbox"
              disabled={busy}
              checked={approved}
              onChange={(e) => approve(e.target.checked)}
            />
            我已核对两件的局部原点和轴向一致
          </label>
          {busy ? (
            <div className="incoming-inline">
              <span role="status">正在求差并复核装卸…</span>
              <button className="secondary" onClick={cancel}>
                <X size={14} />
                取消比对
              </button>
            </div>
          ) : (
            <button
              className="primary incoming-wide"
              disabled={!approved || loading}
              onClick={() => void compare()}
            >
              <ScanLine size={16} />
              比对实体与装卸
            </button>
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <p className="incoming-note">
        局部基准不一致时请先向上游核对。当前仅检查实体形状与公称装卸，不识别新基准或推断尺寸链。
      </p>
    </>
  )
}
type Change = Zone & { name: string; color: number; id: string }
function Summary({
  record,
  rows,
  zones,
  row,
  zone,
  onCheck,
  onZone,
  onReset,
  onAdjust,
}: {
  record: RecordPair
  rows: CheckRow[]
  zones: Change[]
  row: CheckRow
  zone?: Change
  onCheck: (r: CheckRow) => void
  onZone: (z: Change) => void
  onReset: () => void
  onAdjust: () => void
}) {
  const d = record.result,
    a = record.before,
    b = record.after
  const changed = d.added > 0 || d.removed > 0
  const key = critical(rows)
  const sameBytes = a.placement.sha256 === b.placement.sha256
  const samePose = locationOf(a) === locationOf(b)
  const names = Object.fromEntries(rows.map((r) => [r.id, r.name]))
  return (
    <>
      <div className="cmp-basis">
        <div className="incoming-inline">
          <h2>
            {a.issue} → {b.issue}
          </h2>
          <button className="incoming-text" onClick={onReset}>
            重新选择
          </button>
        </div>
        <p>
          {a.title} → {b.title}
        </p>
        <p>
          按{directions[record.reference]}位姿 · {version(record.state.revision)} 重算
          <br />
          {locationOf(record[record.reference])}
        </p>
        <details>
          <summary>核对两份原始评估</summary>
          {[a, b].map((i) => (
            <div key={i.ref.id}>
              <p>
                {i.source} · {i.issue} · {version(i.placement.base)} · {shortDate(i)}
              </p>
              <p>{locationOf(i)}</p>
              <code>{i.placement.sha256}</code>
            </div>
          ))}
        </details>
      </div>
      <div className="cmp-summary">
        <h3>
          {changed ? '实体改形' : '未检出实体差异'}
          {changed && d.added === d.removed && ' · 总体积相同'}
        </h3>
        <p>
          {sameBytes ? '文件相同' : '文件字节不同'} · {samePose ? '原位姿相同' : '原位姿不同'} ·{' '}
          {a.placement.base === b.placement.base ? '原工位相同' : '原工位不同'}
        </p>
        <div className="cmp-totals">
          <b>加料 {d.added} mm³</b>
          <b>减料 {d.removed} mm³</b>
        </div>
        <p>共同体积 {d.shared} mm³</p>
        {!d.shared && <p className="incoming-alert">两件没有共同材料，请再次核对原点和轴向。</p>}
        <p className={severity(key.after) ? 'cmp-warn' : 'cmp-ok'}>
          {severity(key.after) ? <CircleAlert size={15} /> : <Check size={15} />}
          {key.name} · {metric(key.before)} → {metric(key.after)}
        </p>
        {d.after.samples.every((p) => p.status === 'separate') &&
          d.after.segments.some((r) => r.status === 'interference') && (
            <p>新件 {d.after.samples.length} 个节点均分离，途中仍干涉。</p>
          )}
        {samePose || record.reference === 'after' ? (
          <button className="secondary adj-action" onClick={onAdjust}>
            试算新件避让 <span aria-hidden="true">→</span>
          </button>
        ) : (
          <p>要试算避让，请先以新件位姿重新比对。</p>
        )}
      </div>
      {!!zones.length && (
        <section className="cmp-regions">
          <h3>
            变化区域<small>点选查看总装范围</small>
          </h3>
          {zones.map((z) => (
            <button
              key={z.id}
              className="cmp-region"
              aria-pressed={zone?.id === z.id}
              onClick={() => onZone(z)}
            >
              <span>
                <i className={z.id.startsWith('plus') ? 'cmp-dot-add' : 'cmp-dot-cut'} />
                {z.name}
              </span>
              <b>{z.volume} mm³</b>
              <small>
                {Object.keys(z.overlap).length
                  ? Object.entries(z.overlap)
                      .map(([id, v]) => names[id] + ' 交叠 ' + v + ' mm³')
                      .join('，')
                  : '未检出安装或整段扫掠交叠'}
              </small>
              {zone?.id === z.id && (
                <small className="cmp-box">
                  {['X', 'Y', 'Z']
                    .map((axis, i) => axis + ' ' + z.bounds[i] + ' 至 ' + z.bounds[i + 3])
                    .join('，')}{' '}
                  mm
                </small>
              )}
            </button>
          ))}
        </section>
      )}
      {['连续扫掠', '安装关系', '检查节点'].map((name, i) => (
        <section className="cmp-rows" key={name}>
          <h3>
            {name}
            <small>
              {i === 0
                ? d.after.station.adopted
                  ? '已采用 · 目标 ' + d.after.station.target + ' mm'
                  : '+Z 直升 64 mm'
                : i === 2
                  ? 'Y、Z 位移 · mm'
                  : '与外来件'}
            </small>
          </h3>
          <div className="cmp-line">
            <small>对象</small>
            <small>旧件</small>
            <small>新件</small>
          </div>
          {rows
            .filter((r) => (r.id.startsWith('leg-') ? 0 : r.id.startsWith('sample-') ? 2 : 1) === i)
            .map((r) => (
              <button
                key={r.id}
                className="cmp-line"
                aria-pressed={!zone && r.id === row.id}
                onClick={() => onCheck(r)}
              >
                <span>{r.name}</span>
                {[r.before, r.after].map((sample, k) => (
                  <span key={k} className={severity(sample) ? 'cmp-warn' : ''}>
                    {metric(sample)}
                  </span>
                ))}
                {i === 0 && r.id === row.id && r.static && (
                  <small>
                    同位复现 · {pointLabel(r.point)} mm
                    <br />
                    {metric(r.static.before)} → {metric(r.static.after)}
                  </small>
                )}
              </button>
            ))}
        </section>
      ))}
      <p className="incoming-note">
        体积按实体求交，间隙按最近距离。差区交叠指该区与对应工位对象或整段扫掠体的交集。未校核夹爪、工艺和尺寸链。
      </p>
    </>
  )
}

export function Compare({
  brand,
  initial,
  suffix,
}: {
  brand: ReactNode
  initial: State
  suffix: string
}) {
  const [cpu, setCpu] = useState(false)
  const [adjust, setAdjust] = useState(false)
  const [record, setRecord] = useState<RecordPair>()
  const [mode, setMode] = useState<View>('difference')
  const [local, focus] = useState(true)
  const [pick, select] = useState('')
  const [area, highlight] = useState('')
  const [selection, setSelection] = useState<Selection>({ slot: 'single', face: 'part' })
  const list = useRef<HTMLElement>(null)
  const state = record?.state ?? initial
  const data = record?.result
  const rows = data ? checks(data) : []
  const row = rows.find((r) => r.id === pick) ?? (rows.length ? critical(rows) : undefined)
  const zones: Change[] = data
    ? [
        ...data.plus.map((r, i) => ({
          ...r,
          id: 'plus' + i,
          name: '加料区 ' + (i + 1),
          color: addColor,
        })),
        ...data.minus.map((r, i) => ({
          ...r,
          id: 'minus' + i,
          name: '减料区 ' + (i + 1),
          color: cutColor,
        })),
      ]
    : []
  const zone = zones.find((z) => z.id === area)
  const chunks = data
    ? mode === 'difference'
      ? [
          ...(data.sharedMesh ? [{ mesh: data.sharedMesh, color: material }] : []),
          ...zones.map((z) => ({ mesh: z.mesh, color: zone && zone.id !== z.id ? material : z.color })),
        ]
      : [{ mesh: data[mode].mesh, color: material }]
    : []
  const outlines =
    mode === 'difference' ? (zone ? [zone.mesh] : local ? [] : zones.map((z) => z.mesh)) : []
  const label = local ? '零件对照' : '工位复查'
  function show(view: View) {
    setMode(view)
    highlight('')
  }
  function place(value: boolean) {
    focus(value)
    highlight('')
  }
  function change(data?: RecordPair) {
    setRecord(data)
    place(true)
    show('difference')
    select('')
    list.current?.scrollTo(0, 0)
  }
  const staticPair = row?.static
  const problem = row && (mode === 'before' ? row.before : row.after)
  const risk = !!problem && severity(problem) >= 2
  const showMotion = row && !local && (row.id.startsWith('leg-') || row.id.startsWith('sample-'))
  if (adjust && record)
    return <Adjustment record={record} brand={brand} onExit={() => setAdjust(false)} />
  const mark = row?.static === null ? '未找到复现点，显示段首' : '轴件位移'
  return (
    <div className="shell seats incoming compare">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <a className="seat-back" href={'?support=1&incoming=1' + suffix}>
          <ArrowLeft size={16} />
          STEP 评估
        </a>
        <b>改版比对</b>
        <code>{version(state.revision)}</code>
        <div className="header-actions">
          {record ? (
            <button className="secondary" onClick={() => exportData(record)}>
              <Download size={15} />
              导出比对
            </button>
          ) : (
            <span>Ø32 · 只读</span>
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
          incoming={
            data && row
              ? {
                  mesh: data.after.mesh,
                  bounds: combined(data.before.bounds, data.after.bounds),
                  hardware: state.stop,
                  released: row.released,
                  conflict: risk && row.static !== null ? 'site-' + row.id : '',
                  reveal: false,
                  layers: { chunks, outlines, local },
                }
              : undefined
          }
          stop={
            !record && state.stop
              ? { r: state.stop, dy: 0, dz: 0, slide: 0, risk: false, label: '定位' }
              : undefined
          }
          motion={
            showMotion && data && row
              ? {
                  points: data.after.station.points,
                  position: row.point,
                  blocked: risk && row.static !== null,
                }
              : undefined
          }
        >
          <div className="incoming-view">
            {!record ? (
              <>
                <strong>当前工位 · {version(initial.revision)}</strong>
                <span>Ø32 · 原检测头</span>
              </>
            ) : (
              <>
                <strong>
                  {label} · {zone?.name ?? modes[mode]}
                </strong>
                {local && mode === 'difference' && !!zones.length && (
                  <span className="cmp-legend">
                    <i className="cmp-dot-add" />
                    加料
                    <i className="cmp-dot-cut" />
                    减料
                  </span>
                )}
                {local && mode === 'difference' && !zones.length && <span>两件无可测增减料</span>}
                {zone && <span>紫色虚线为选中区域棱边</span>}
                {!local && row && (
                  <>
                    <span>
                      {row.name} · {mark} {pointLabel(row.point)} mm
                    </span>
                    {row.static !== null && (
                      <span>
                        {metric(staticPair?.before ?? row.before)} →{' '}
                        {metric(staticPair?.after ?? row.after)}
                      </span>
                    )}
                  </>
                )}
              </>
            )}
          </div>
          {record && (
            <div className="cmp-controls">
              <div className="cmp-switch" role="group" aria-label="显示范围">
                <button aria-pressed={local} onClick={() => place(true)}>
                  零件
                </button>
                <button aria-pressed={!local} onClick={() => place(false)}>
                  工位
                </button>
              </div>
              <div className="cmp-switch" role="group" aria-label="几何状态">
                {(['before', 'difference', 'after'] as View[]).map((view) => (
                  <button key={view} aria-pressed={mode === view} onClick={() => show(view)}>
                    {modes[view]}
                  </button>
                ))}
              </div>
            </div>
          )}
        </SupportView>
        <aside ref={list} aria-label="改版影响">
          {record && row ? (
            <Summary
              record={record}
              rows={rows}
              zones={zones}
              row={row}
              zone={zone}
              onReset={() => change()}
              onAdjust={() => setAdjust(true)}
              onCheck={(r) => {
                place(false)
                select(r.id)
                show('difference')
              }}
              onZone={(z) => {
                setMode('difference')
                focus(true)
                highlight(area === z.id ? '' : z.id)
              }}
            />
          ) : (
            <Choices initial={initial} finish={change} suffix={suffix} />
          )}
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
          只读比对
          <i />
          mm
        </span>
      </footer>
    </div>
  )
}
