import { Plus, ScanLine } from 'lucide-react'
import { fmt } from './Deviation'
import type { XYZ } from './model'
import type { Point } from './scene'
import './sight.css'

export type Sight = {
  x: string
  y: string
  z: string
  axis: string
  target: string
  yLow: string
  yHigh: string
  near: string
  far: string
  source: string
  confirmed: boolean
}
type State = 'pass' | 'review' | 'fail'
type Channel = { id: string; status: 'blocked' | 'review' | 'clear'; at?: number; point?: XYZ }
export type Shot = {
  at: number
  shift: XYZ
  origin: XYZ
  end: XYZ
  status: State
  reason: string
  distance?: number
  channels?: Channel[]
  block?: Channel
  deficit?: number
}
export type Reading = {
  status: State
  reason: string
  selected: number
  proof: string
  direction: XYZ
  samples: Shot[]
}

const labels: Record<string, string> = {
  away: '方向背离轴件',
  inside: '起点落入轴径范围',
  parallel: '平行轴线',
  miss: '未命中外圆',
  end: '越过圆柱侧面',
  edge: '临界待复核',
  below: '低于目标带',
  above: '高于目标带',
  short: '工作距离过短',
  long: '工作距离超限',
  unproven: '偏差区间待复核',
  blocked: '通道被挡',
  grazing: '通道贴近实体',
  hit: '测量几何通过',
}
const objects: Record<string, string> = {
  'site-seat': '支承座',
  'site-guide': '导向座',
  'site-pin': '定位销',
  'site-base': '基座',
  'neighbor-0': '固定邻件',
  head: '检测头自身',
}
export const sightLabel = (r: Reading | Shot) => labels[r.reason] ?? '待复核'
const display = (n: number) => String(Number(n.toFixed(7)))
const coords = (v: XYZ) => '(' + v.map(display).join(', ') + ')'
export function SightFields({
  value,
  multi,
  change,
  busy,
}: {
  value?: Sight
  multi?: number
  change: (v?: Sight) => void
  busy: boolean
}) {
  if (!value)
    return (
      <section className="nb-empty">
        <button
          className="incoming-text"
          disabled={busy}
          onClick={() =>
            change({
              x: '',
              y: '',
              z: '',
              target: '',
              axis: '',
              yLow: '',
              yHigh: '',
              near: '',
              far: '',
              source: '',
              confirmed: false,
            })
          }
        >
          <Plus size={15} />
          核查测量功能
        </button>
        <small>测量条件未声明</small>
      </section>
    )
  const v = value
  function set(k: keyof Sight, str: string) {
    change({ ...v, [k]: str, confirmed: false })
  }
  function field(
    k: 'x' | 'y' | 'z' | 'yLow' | 'yHigh' | 'near' | 'far' | 'source',
    label: string,
    hint: string
  ) {
    return (
      <label>
        {label}
        <input
          disabled={busy}
          placeholder={hint}
          value={v[k]}
          inputMode={k === 'source' ? 'text' : 'decimal'}
          maxLength={k === 'source' ? 64 : 13}
          onChange={(e) => set(k, e.target.value)}
        />
      </label>
    )
  }
  return (
    <section className="adj-fields dv-edit ms-edit">
      <div className="incoming-inline">
        <h3>
          <ScanLine size={15} />
          测量功能
        </h3>
        <button className="incoming-text" onClick={() => change()} disabled={busy}>
          {multi === 2 ? '移除此项并退回单点' : multi ? '移除此项' : '移除测量条件'}
        </button>
      </div>
      <p>填写新件表面的发出点和指向工件的方向。以下尺寸均为 mm。</p>
      <div className="adj-grid">
        {field('x', '局部 X', '如 0')}
        {field('y', '局部 Y', '如 6')}
        {field('z', '局部 Z', '如 3')}
      </div>
      <div className="dv-grid">
        <label>
          局部方向
          <select disabled={busy} value={v.axis} onChange={(e) => set('axis', e.target.value)}>
            <option value="">选择正向</option>
            {['+X', '-X', '+Y', '-Y', '+Z', '-Z'].map((a) => (
              <option key={a}>{a}</option>
            ))}
          </select>
        </label>
        <label>
          测量目标
          <select disabled={busy} value={v.target} onChange={(e) => set('target', e.target.value)}>
            <option value="">选择目标</option>
            <option value="seated-od">落座 Ø32 外圆</option>
          </select>
        </label>
        {field('yLow', '目标带总装 Y 下限', '如 -2')}
        {field('yHigh', '目标带总装 Y 上限', '如 2')}
        {field('near', '工作距离下限', '如 3')}
        {field('far', '工作距离上限', '如 7')}
      </div>
      {field('source', '测量依据', '如 检测方案 Q08')}
      <label className="cmp-confirm">
        <input
          type="checkbox"
          checked={v.confirmed}
          disabled={busy || Object.values(v).some((x) => typeof x === 'string' && !x.trim())}
          onChange={(e) => change({ ...v, confirmed: e.target.checked })}
        />
        已核对局部基准、轴件目标与工作距离
      </label>
    </section>
  )
}

export function SightInfo({
  value: r,
  spec,
  index,
  pick,
  active,
}: {
  value: Reading
  spec: Sight
  index?: number
  pick?: (index?: number) => void
  active?: boolean
}) {
  const i = index ?? r.selected,
    p = r.samples[i]
  return (
    <div className="dv-result ms-result">
      <div className="incoming-inline">
        <h3 className={r.status === 'pass' ? 'adj-pass' : 'adj-fail'}>{sightLabel(r)}</h3>
        {pick && (
          <button className="incoming-text" onClick={() => pick(active ? undefined : r.selected)}>
            {active ? '回到装卸' : '查看测量线'}
          </button>
        )}
      </div>
      <p>
        落座 Ø32 外圆 · 总装 Y {spec.yLow} 至 {spec.yHigh} mm
      </p>
      <p>
        工作距离 {p.distance == null ? '无有效命中' : display(p.distance) + ' mm'} · 要求 {spec.near} 至{' '}
        {spec.far} mm
      </p>
      {p.block && (
        <p className="adj-fail">
          {objects[p.block.id]}遮挡 · 距发出点 {display(p.block.at!)} mm
        </p>
      )}
      {p.deficit != null && (
        <p className="adj-fail">
          {sightLabel(p)} · 相差 {fmt(p.deficit)} mm
        </p>
      )}
      {r.samples.length > 1 && (
        <>
          {pick && (
            <div className="ms-tabs">
              {r.samples.map((s, n) => (
                <button key={n} aria-pressed={active && i === n} onClick={() => pick(n)}>
                  {s.at === 0 ? '公称点' : (s.at > 0 ? '+' : '') + fmt(s.at) + ' mm'}
                </button>
              ))}
            </div>
          )}
          <p>
            {r.proof === 'nested'
              ? '偏差与射线共线，整个区间通过。'
              : r.reason === 'unproven'
                ? '各点均通过，尚未证明整个偏差区间。'
                : '偏差范围未通过。'}
            当前{p.at === 0 ? '为公称点' : '偏差 ' + fmt(p.at) + ' mm'}。
          </p>
        </>
      )}
      <details>
        <summary>{spec.source} · 方向与通道</summary>
        <p>
          新件局部 ({spec.x}, {spec.y}, {spec.z}) · {spec.axis}
        </p>
        <p>
          总装发出点 {coords(p.origin)} mm · 方向 {coords(r.direction)}
        </p>
        {p.distance != null && <p>外圆交点 {coords(p.end)} mm</p>}
        {p.block?.point && <p>遮挡位置 {coords(p.block.point)} mm</p>}
        {p.channels?.map((c) => (
          <p className="dv-check" key={c.id}>
            <span>{objects[c.id]}</span>
            <span>
              {c.status === 'clear' ? '中心线畅通' : c.status === 'blocked' ? '遮挡' : '待复核'}
            </span>
          </p>
        ))}
        <p>只核查理想中心线，未验证光斑、实体探针或测量精度。</p>
      </details>
    </div>
  )
}

export function sightPoints(p: Shot, spec: Sight, z: number) {
  const points: XYZ[] = [p.origin, p.end, p.block?.point ?? p.end]
  for (const y of [spec.yLow, spec.yHigh]) {
    for (let i = 0; i < 48; i++) {
      const t = (i * Math.PI) / 24
      points.push([16 * Math.cos(t), Number(y), z + 16 * Math.sin(t)])
    }
  }
  return points
}

export function SightPath({ points, shot: p }: { points: Point[]; shot: Shot }) {
  if (points.length !== 99) return null
  const [a, b, c] = points
  const color = p.status === 'pass' ? '#00695b' : '#ac3917'
  const ring = (i: number) =>
    points
      .slice(i, i + 48)
      .map(([x, y]) => x + ',' + y)
      .join(' ')
  return (
    <svg className="route-trace" aria-label="测量中心线与目标带" fill="none" strokeLinecap="round">
      <g stroke="#0a677e" strokeWidth={1.5} strokeDasharray="4 4">
        <polygon points={ring(3)} />
        <polygon points={ring(51)} />
      </g>
      <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="white" strokeWidth={5} />
      <line
        x1={a[0]}
        y1={a[1]}
        x2={b[0]}
        y2={b[1]}
        stroke={color}
        strokeWidth={2.5}
        strokeDasharray={p.block || p.distance == null ? '3 4' : undefined}
      />
      {p.block && <line x1={a[0]} y1={a[1]} x2={c[0]} y2={c[1]} stroke={color} strokeWidth={2.5} />}
      <rect x={a[0] - 4} y={a[1] - 4} width={8} height={8} fill="white" stroke={color} strokeWidth={2} />
      {p.distance != null && (
        <circle cx={b[0]} cy={b[1]} r={4} stroke="white" strokeWidth={2} fill={color} />
      )}
      {p.block && (
        <g aria-label="遮挡点" transform={'translate(' + c[0] + ' ' + c[1] + ')'}>
          <circle r={7} fill="#983013" stroke="white" strokeWidth={2} />
          <path d="M-2 -2 L2 2 M2 -2 L-2 2" stroke="white" strokeWidth={2} />
        </g>
      )}
    </svg>
  )
}
