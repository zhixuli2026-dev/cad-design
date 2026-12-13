import { ArrowRightFromLine, Plus } from 'lucide-react'
import { fmt } from './Deviation'
import type { Relation, XYZ } from './model'
import './travel.css'

export type Travel = {
  stage: string
  source: string
  clearance: string
  confirmed: boolean
}
type Check = {
  id: string
  status: 'fail' | 'pass' | 'review'
  start: number
  finish: number
  gap: number
  at: number
  lower?: number
  deficit?: number
  unresolved?: [number, number]
}
export type Trip = Check & {
  distance: number
  required: number
  checks: Check[]
  where: 'start' | 'inside' | 'finish'
  shift: XYZ
  witness: Relation & { exactGap: number; closest?: [XYZ, XYZ]; zone?: number[] }
}
export type Result = Trip | { status: 'stationary'; distance: 0 }
const subjects: Record<string, string> = {
  'site-shaft': '落座轴件',
  'site-seat': '支承座',
  'site-base': '基座',
  'site-guide': '导向座',
  'site-pin': '定位销',
  'neighbor-0': '固定邻件',
}
const locations = { start: '起点', inside: '途中', finish: '到位' }
export function transitLabel(t: Trip) {
  if (t.status === 'pass') return '全程通过'
  if (t.status === 'review') return '直移待复核'
  return (
    locations[t.where] +
    (t.witness.status === 'interference' ? '干涉' : t.witness.status === 'contact' ? '接触' : '净空不足')
  )
}
export function TravelFields({
  value,
  change,
  busy,
  stop,
  neighbor,
  direction,
}: {
  value?: Travel
  change: (v?: Travel) => void
  busy: boolean
  stop: boolean
  neighbor?: string
  direction: string
}) {
  if (!value)
    return (
      <section className="nb-empty">
        <button
          disabled={busy}
          className="incoming-text"
          onClick={() => change({ stage: '', source: '', clearance: '', confirmed: false })}
        >
          <Plus size={15} />
          核查现场直移
        </button>
        <small>当前只查终态</small>
      </section>
    )
  const v = value
  function set(key: string, text: string) {
    change({ ...v, [key]: text, confirmed: false })
  }
  return (
    <section className="adj-fields dv-edit tr-edit">
      <div className="incoming-inline">
        <h3>
          <ArrowRightFromLine size={15} />
          现场直移
        </h3>
        <button disabled={busy} className="incoming-text" onClick={() => change()}>
          只查终态
        </button>
      </div>
      <p>
        直线移动新件。支承座、基座{stop ? '、导向座和定位销' : ''}
        {neighbor ? '、' + neighbor : ''}保持静止。
      </p>
      <label>
        调节工序
        <select disabled={busy} value={v.stage} onChange={(e) => set('stage', e.target.value)}>
          <option value="">选择轴件与工装状态</option>
          <option value="seated">{stop ? '轴件落座 · 定位销在位' : '轴件落座'}</option>
        </select>
      </label>
      <div className="dv-grid">
        <label>
          过程净空 mm
          <input
            disabled={busy}
            value={v.clearance}
            maxLength={12}
            inputMode="decimal"
            placeholder="全程下限"
            onChange={(e) => set('clearance', e.target.value)}
          />
        </label>
        <label>
          工序来源
          <input
            disabled={busy}
            value={v.source}
            maxLength={64}
            placeholder="如 工序 S06"
            onChange={(e) => set('source', e.target.value)}
          />
        </label>
      </div>
      <label className="cmp-confirm">
        <input
          type="checkbox"
          checked={v.confirmed}
          disabled={busy || !direction || !v.source.trim() || !v.clearance.trim() || !v.stage}
          onChange={(e) => change({ ...v, confirmed: e.target.checked })}
        />
        已核对在场件和起点，沿{direction || '下方所选方向'}直移至公称位置
      </label>
    </section>
  )
}
export function TravelInfo({
  trip: t,
  spec,
  terminal,
  active = false,
  toggle,
}: {
  trip: Trip
  spec: Travel
  terminal: boolean
  active?: boolean
  toggle?: () => void
}) {
  const problem = t.status !== 'pass'
  const overlap = t.witness.status === 'interference'
  const pin = t.checks.some((c) => c.id === 'site-pin')
  return (
    <div className="dv-result tr-result">
      <div className="incoming-inline">
        <h3 className={problem ? 'adj-fail' : 'adj-pass'}>
          直移 {fmt(t.distance)} mm · {transitLabel(t)}
        </h3>
        {toggle && (
          <button className="incoming-text" aria-pressed={active} onClick={toggle}>
            {active ? '回到终态' : '查看行程点'}
          </button>
        )}
      </div>
      <p>
        终态{terminal ? '通过' : '未通过'} · 轴件落座{pin ? '，定位销在位' : ''} · 过程 ≥{' '}
        {spec.clearance} mm
      </p>
      <div className={'tr-bar ' + (problem ? 'tr-bad' : '')} aria-hidden="true">
        <i style={{ left: (100 * t.at) / t.distance + '%' }} />
      </div>
      <div className="dv-check">
        <small title={fmt(t.start) + ' mm'}>起点 {Number(t.start.toFixed(7))} mm</small>
        <small title={fmt(t.finish) + ' mm'}>到位 {Number(t.finish.toFixed(7))} mm</small>
      </div>
      <p>
        {subjects[t.id]} · 行程 {fmt(t.at)} mm 处
        {overlap
          ? '交叠 ' + fmt(t.witness.volume) + ' mm³'
          : t.witness.status === 'contact'
            ? '接触'
            : '实测 ' + fmt(t.gap) + ' mm'}
        {t.status === 'pass'
          ? '，全程下界 ' + fmt(t.lower!) + ' mm'
          : t.status === 'review'
            ? '，现有证据不足'
            : t.deficit && !overlap
              ? '，缺 ' + fmt(t.deficit) + ' mm'
              : ''}
        。
      </p>
      {t.status === 'fail' && (
        <p className="adj-fail">
          {t.where === 'start' ? '原位受阻，先核对初始装配和工序。' : '此行程不可直移。'}
          若拆下预置，装入路径仍未核查。
        </p>
      )}
      {t.status === 'review' && (
        <p>行程 {t.unresolved!.map(fmt).join(' 至 ')} mm 尚未证实，不建议直移。</p>
      )}
      <details>
        <summary>
          {spec.source} · {t.checks.length} 项过程依据
        </summary>
        {t.checks.map((c) => (
          <p className="dv-check" key={c.id}>
            <span>{subjects[c.id]}</span>
            <span>
              {c.status === 'pass'
                ? '下界 ' + fmt(c.lower!) + ' mm'
                : c.status === 'review'
                  ? '待复核'
                  : '行程 ' + fmt(c.at) + ' mm 处不足'}
            </span>
          </p>
        ))}
        <p>从原位到公称位置，未叠加运动误差。标记为实测点，未求首次接触或精确最小值。</p>
      </details>
    </div>
  )
}
