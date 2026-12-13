import { Plus, Ruler } from 'lucide-react'
import type { Relation, XYZ } from './model'
import './deviation.css'

export type Deviation = {
  axis: string
  datum: string
  source: string
  low: string
  high: string
  scope: string
  confirmed: boolean
}
type Outcome = 'pass' | 'review' | 'fail' | 'skipped' | 'outside'
type Check = {
  id: string
  status: Outcome
  required: number
  lower?: number
  gap?: number
  at?: number
  deficit?: number
  unresolved?: number[]
}
export type RangeResult = Partial<Check> & {
  status: Outcome
  physical: [number, number]
  reserve: number
  checks?: Check[]
  shift?: XYZ
  witness?: Relation & {
    exactGap: number
    closest?: [XYZ, XYZ]
    zone?: number[]
    sample?: { point: [number, number] } | null
  }
}
const labels = {
  pass: '区间通过',
  review: '区间待复核',
  fail: '偏差后失效',
  outside: '超出许可',
  skipped: '公称未过，未查偏差',
}
const axes = ['+X', '-X', '+Y', '-Y', '+Z', '-Z']
const hardware: Record<string, string> = {
  'site-seat': '支承座',
  'site-base': '基座',
  'site-shaft': '落座轴件',
  'site-guide': '导向座',
  'site-pin': '定位销',
  'site-retracted': '退回的销',
  'neighbor-0': '固定邻件',
  permission: '实际位置',
}
function title(key = '') {
  if (key.startsWith('leg-')) return '取轴第 ' + (Number(key.slice(4)) + 1) + ' 段'
  if (key.startsWith('sample-')) return '节点 ' + (Number(key.slice(7)) + 1)
  return hardware[key] ?? key
}
export const fmt = (n: number) => String(Number(n.toFixed(9)))
const signed = (n: number) => (n > 0 ? '+' : '') + fmt(n)
const loss = (n: number) => (n < 1e-7 ? '不足 0.0000001 mm' : fmt(n) + ' mm')
export function summary(r: RangeResult) {
  if (r.status === 'fail') return title(r.id) + (r.deficit ? ' · 缺 ' + loss(r.deficit) : ' · 未分离')
  if (r.status === 'outside') return '越界 ' + loss(r.deficit!)
  if (r.status === 'pass') return '区间通过 · ' + title(r.id)
  return labels[r.status]
}
export function DeviationFields({
  value,
  change,
  busy,
  direction,
}: {
  value?: Deviation
  change: (v?: Deviation) => void
  busy: boolean
  direction: string
}) {
  if (!value)
    return (
      <section className="nb-empty">
        <button
          className="incoming-text"
          onClick={() =>
            change({ datum: '', axis: '', low: '', high: '', source: '', scope: '', confirmed: false })
          }
          disabled={busy}
        >
          <Plus size={15} />
          校核安装偏差
        </button>
        <small>当前只查公称值</small>
      </section>
    )
  const v = value
  function set(key: keyof Deviation, text: string) {
    change({ ...v, [key]: text, confirmed: false })
  }
  function field(key: 'datum' | 'source' | 'low' | 'high', label: string, example: string) {
    const number = key === 'low' || key === 'high'
    return (
      <label>
        {label}
        <input
          value={v[key]}
          disabled={busy}
          inputMode={number ? 'decimal' : 'text'}
          maxLength={number ? 13 : 64}
          onChange={(e) => set(key, e.target.value)}
          placeholder={example}
        />
      </label>
    )
  }
  const mismatch = !!(v.axis && direction && v.axis[1] !== direction[1])
  return (
    <section className="adj-fields dv-edit">
      <div className="incoming-inline">
        <h3>
          <Ruler size={15} />
          新件安装偏差
        </h3>
        <button className="incoming-text" onClick={() => change()} disabled={busy}>
          只查公称值
        </button>
      </div>
      <p>相对每个公称安装点，只沿总装中的一根轴变化。</p>
      <div className="dv-grid">
        {field('datum', '安装基准', '如 安装面 A')}
        <label>
          偏差正向
          <select value={v.axis} disabled={busy} onChange={(e) => set('axis', e.target.value)}>
            <option value="">选择轴向</option>
            {axes.map((a) => (
              <option key={a} disabled={!!direction && a[1] !== direction[1]}>
                {a}
              </option>
            ))}
          </select>
        </label>
        {field('low', '下偏差 mm', '如 -0.2')}
        {field('high', '上偏差 mm', '如 +0.2')}
      </div>
      {field('source', '偏差来源', '如 装配规范 P04')}
      <label>
        调整许可约束
        <select value={v.scope} onChange={(e) => set('scope', e.target.value)} disabled={busy}>
          <option value="">按许可依据选择</option>
          <option value="actual">所有实际位置都在许可内</option>
          <option value="nominal">仅限公称点，允许偏差跨界</option>
        </select>
      </label>
      {mismatch && <p role="alert">偏差正向与试移方向须同轴。</p>}
      <label className="cmp-confirm">
        <input
          type="checkbox"
          checked={v.confirmed}
          disabled={busy || mismatch || Object.values(v).some((x) => typeof x === 'string' && !x.trim())}
          onChange={(e) => change({ ...v, confirmed: e.target.checked })}
        />
        已核对基准、偏差正向及许可范围
      </label>
    </section>
  )
}

export function DeviationInfo({
  result: r,
  spec,
  active,
  toggle,
}: {
  result: RangeResult
  spec: Deviation
  active?: boolean
  toggle?: () => void
}) {
  return (
    <div className="dv-result">
      <div className="incoming-inline">
        <h3 className={r.status === 'pass' ? 'adj-pass' : 'adj-fail'}>{labels[r.status]}</h3>
        {r.shift && toggle && (
          <button className="incoming-text" aria-pressed={active} onClick={toggle}>
            {active ? '回到公称' : '查看偏差位姿'}
          </button>
        )}
      </div>
      <p>
        {spec.datum} · {spec.axis} {spec.low} 至 {spec.high} mm · {spec.source}
      </p>
      <p>
        沿试移方向实际位移 {r.physical.map(fmt).join(' 至 ')} mm ·{' '}
        {spec.scope === 'actual' ? '约束实际位置' : '只约束公称点'}
      </p>
      {r.status === 'pass' && (
        <p>
          {title(r.id)} · 净空保守下界 {fmt(r.lower!)} mm
          {r.required ? '，要求 ≥ ' + r.required + ' mm' : '，要求分离'}
        </p>
      )}
      {r.status === 'outside' && (
        <p className="adj-fail">实际位置越界 {loss(r.deficit!)}，未做区间几何验证。</p>
      )}
      {r.status === 'review' && (
        <p className="adj-fail">
          {title(r.id)} · {r.unresolved?.map(fmt).join(' 至 ')} mm
          尚不能证明通过。请复核安装偏差或增加余量。
        </p>
      )}
      {r.at != null && r.witness && (
        <p>
          复核点 {spec.axis} {signed(r.at)} mm · {title(r.id)}
          {r.witness.status === 'interference'
            ? '交叠 ' + r.witness.volume + ' mm³'
            : r.witness.status === 'contact'
              ? '接触'
              : '净空 ' + fmt(r.witness.exactGap) + ' mm'}
          {r.deficit ? '，缺 ' + loss(r.deficit) : ''}
        </p>
      )}
      {r.checks && (
        <details>
          <summary>区间依据 · {r.checks.length} 项</summary>
          <p>
            按距离随位移的最大变化逐段给出下界，另保留 {r.reserve} mm 计算余量。复核点仅为一个实算位置。
          </p>
          {r.checks.map((c) => (
            <p className="dv-check" key={c.id}>
              <span>{title(c.id)}</span>
              <span>{c.status === 'pass' ? '下界 ' + fmt(c.lower!) + ' mm' : labels[c.status]}</span>
            </p>
          ))}
        </details>
      )}
    </div>
  )
}
