import { Route as RouteIcon } from 'lucide-react'
import type { Relation } from './model'
import './route.css'

type Point = [number, number]
type Body = 'head' | 'seat' | 'base'
type Check = Relation & { ok: boolean; release?: boolean }
type Leg = {
  checks: Record<Body, Check>
  critical: Body
  focus: Relation & { point: Point }
  ok: boolean
}
type Path = { points: Point[]; segments: Leg[]; length: number; limiting: number; ok: boolean }
export type Route = {
  lipBand: Point
  suggestion: {
    edge: number
    half: number
    reserve: number
    angle: number
    lift: number
    offset: number
  }
  basis: string
  clearance: number
  lift: number
  offset: number
  straight: Path
  detour: Path
}
export type Trial = { base: number; before: string; proof: string; result: Route }
export type Draft = { clearance: string; lift: string; offset: string }
export type Cursor = { path: 'straight' | 'detour'; distance: number; index?: number }
export type Motion = { points: Point[]; position: Point; blocked: boolean }
export const routeDraft = (r?: Route | null): Draft => ({
  clearance: String(r?.clearance ?? 1),
  lift: r ? String(r.lift) : '',
  offset: r ? String(r.offset) : '',
})
const names: Record<Body, string> = { seat: '座', head: '检测头', base: '基座' }
const bodies: Body[] = ['head', 'seat', 'base']
const moves = ['离座', '让位', '上提', '回中']
const mm = (x: number) => Number(x.toFixed(3))
const interval = (a: Point, b: Point) => Math.abs(b[0] - a[0]) + Math.abs(b[1] - a[1])
function at(path: Path, index: number) {
  const p = path.points
  let d = interval(p[index], path.segments[index].focus.point)
  for (let i = 0; i < index; i++) d += interval(p[i], p[i + 1])
  return d
}
export function viewRoute(r: Route, path: Cursor['path'] = 'detour'): Cursor {
  const selected = r[path]
  if (path === 'detour' && selected.ok) {
    return { path, distance: r.offset + r.straight.segments[0].focus.point[1] }
  }
  return { path, distance: at(selected, selected.limiting), index: selected.limiting }
}

export function motionAt(report: Route, cursor: Cursor) {
  const path = report[cursor.path],
    p = path.points
  let remaining = Math.max(0, Math.min(path.length, cursor.distance)),
    i = 0
  while (i < p.length - 2 && remaining > interval(p[i], p[i + 1])) {
    remaining -= interval(p[i], p[i + 1])
    i++
  }
  const ratio = remaining / interval(p[i], p[i + 1])
  const position: Point = [
    p[i][0] + (p[i + 1][0] - p[i][0]) * ratio,
    p[i][1] + (p[i + 1][1] - p[i][1]) * ratio,
  ]
  const index = cursor.index ?? i
  const [lo, hi] = report.lipBand
  const blocked =
    position[0] + report.suggestion.half >= report.suggestion.edge - 1e-6 &&
    position[1] >= lo - 1e-6 &&
    position[1] <= hi + 1e-6
  return { motion: { points: p, position, blocked }, index }
}

export function RoutePanel({
  available,
  selectB,
  draft,
  edit,
  calculate,
  report,
  trial,
  retired,
  cursor,
  move,
  busy,
}: {
  available: boolean
  selectB: () => void
  draft: Draft
  edit: (v: Draft) => void
  calculate: (manual: boolean) => void
  report?: Route | null
  trial: boolean
  retired: boolean
  cursor: Cursor
  move: (v: Cursor) => void
  busy: boolean
}) {
  const path = report?.[cursor.path]
  const sample = report && motionAt(report, cursor)
  const leg = sample && path?.segments[sample.index]
  const straight = cursor.path === 'straight'
  const s = report?.suggestion
  const limiting = path?.segments[path.limiting].focus
  const field = (key: keyof Draft, label: string, max: number) => (
    <label>
      {label}
      <input
        aria-label={label}
        type="number"
        min={0.1}
        max={max}
        step="0.1"
        disabled={busy}
        placeholder="自动"
        value={draft[key]}
        onChange={(e) => edit({ ...draft, [key]: e.target.value })}
      />
    </label>
  )
  if (!available)
    return (
      <section>
        <h3>
          <RouteIcon size={16} />
          Ø32 取轴路径
        </h3>
        <p>此演练要解决检测头 B 的折边在取轴中途挡住 Ø32 的问题。当前工位尚未采用 B。</p>
        <button className="secondary" disabled={busy} onClick={selectB}>
          先查检测头 B
        </button>
        <p>可先比较，再决定是否接收边界。接收后回到取轴路径推算绕让。</p>
      </section>
    )
  return (
    <>
      <section className="route-editor">
        <h3>
          <RouteIcon size={16} />
          Ø32 取轴 <small>演练条件 · mm</small>
        </h3>
        <div className="route-fields">
          {field('clearance', '目标净空', 5)}
          {field('lift', '首抬 +Z', 63.9)}
          {field('offset', '让位 −Y', 24)}
        </div>
        <div className="route-buttons">
          <button
            className="secondary"
            disabled={busy || !draft.clearance}
            onClick={() => calculate(false)}
          >
            推算绕让
          </button>
          <button
            className="secondary"
            disabled={busy || !draft.clearance || !draft.lift || !draft.offset}
            onClick={() => calculate(true)}
          >
            按手改复核
          </button>
        </div>
        {!report && (
          <p>从折边位置和座的夹角推算首抬、让位量。轴向回中，终点抬高 64 mm。净空为演练假设，可改。</p>
        )}
      </section>
      {report && path && sample && leg && s && (
        <>
          <section className="route-result">
            <h3>
              {trial ? '只查结果' : retired ? '旧路径已重查' : '已采用绕让'}{' '}
              <small>净空要求 ≥ {report.clearance} mm</small>
            </h3>
            <div className="seat-switch" aria-label="比较取轴路径">
              <button aria-pressed={straight} onClick={() => move(viewRoute(report, 'straight'))}>
                直上 · {report.straight.length} mm
              </button>
              <button aria-pressed={!straight} onClick={() => move(viewRoute(report))}>
                绕让 · {report.detour.length} mm
              </button>
            </div>
            <p className={path.ok ? 'route-pass' : 'out'}>
              {path.ok
                ? '公称扫掠达标'
                : path.segments.some((x) => x.focus.status === 'interference')
                  ? '段内干涉'
                  : path.segments.some((x) => x.focus.status === 'contact')
                    ? '非预期接触'
                    : '净空不足'}{' '}
              ·{' '}
              {straight
                ? '首尾与检测头分离'
                : '单程增加 ' + mm(path.length - report.straight.length) + ' mm'}
            </p>
            {straight && (
              <p className="out">
                触及折边　+{mm(report.lipBand[0])} 至 +{mm(report.lipBand[1])} mm
              </p>
            )}
            {!path.ok && limiting?.status === 'separate' && (
              <p className="out">
                最小间隙 {limiting.gap.toFixed(3)} mm，尚缺{' '}
                {(report.clearance - limiting.gap).toFixed(3)} mm。
              </p>
            )}
            <div className="route-progress">
              <span>
                ΔY {mm(sample.motion.position[0])}　ΔZ {mm(sample.motion.position[1])} mm
              </span>
              <button onClick={() => move(viewRoute(report, cursor.path))}>
                定位{path.ok ? '折边' : '风险'}
              </button>
            </div>
            <input
              className="route-slider"
              type="range"
              aria-label="沿路径查看位置"
              min="0"
              max={path.length}
              step="0.1"
              value={cursor.distance}
              onChange={(e) => move({ path: cursor.path, distance: Number(e.target.value) })}
            />
            <div className="route-ends">
              <button onClick={() => move({ path: cursor.path, distance: 0 })}>落座</button>
              <span>轴端轨迹 · 反向装回</span>
              <button onClick={() => move({ path: cursor.path, distance: path.length })}>取出</button>
            </div>
            <table aria-label="逐段最小间隙">
              <thead>
                <tr>
                  <th>段 / mm</th>
                  {bodies.map((b) => (
                    <th key={b}>{names[b]}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {path.segments.map((row, i) => (
                  <tr key={i} className={i === sample.index ? 'route-current' : ''}>
                    <td>
                      <button
                        aria-label={'定位' + (straight ? '直上' : moves[i]) + '段'}
                        onClick={() => move({ path: cursor.path, distance: at(path, i), index: i })}
                      >
                        {straight ? '直上' : moves[i]}
                      </button>
                    </td>
                    {bodies.map((b) => {
                      const r = row.checks[b]
                      return (
                        <td key={b} className={!r.ok ? 'out' : ''} title={r.gap.toFixed(6) + ' mm'}>
                          {r.release
                            ? '离座'
                            : r.status === 'interference'
                              ? '干涉'
                              : r.status === 'contact'
                                ? '接触'
                                : r.gap.toFixed(3)}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
            <p>
              本段受{leg.critical === 'seat' ? '支承座' : names[leg.critical]}限制。
              {leg.focus.status === 'interference'
                ? '扫掠交叠 ' +
                  mm(leg.checks[leg.critical].volume) +
                  ' mm³，定位处轴件交叠 ' +
                  mm(leg.focus.volume) +
                  ' mm³。'
                : leg.focus.status === 'contact'
                  ? '净空为零。'
                  : '段内最小工作间隙 ' + leg.focus.gap.toFixed(6) + ' mm。'}
            </p>
            {retired && !trial && (
              <p className="out">原依据已变，旧路径未沿用。请重新确认条件并复核。</p>
            )}
            <details>
              <summary>推算依据与动作顺序</summary>
              <p>
                工件端面 Y={s.half}，折边始于 Y={s.edge} mm。目标另加 {s.reserve} mm
                演练余量。首抬由余量与目标之和除以 sin({s.angle / 2}°)，让位由 {s.half} − {s.edge}{' '}
                加上两者之和。向上取整，建议抬 {s.lift}、退 {s.offset} mm。
              </p>
              <p>
                当前绕让先抬 {report.lift}，沿 −Y 退 {report.offset}，再抬到 +64，最后沿 +Y 回中，单位
                mm。余量只用于建议，按输入净空复核。
              </p>
            </details>
          </section>
        </>
      )}
      <section className="route-limit">
        <p>
          仅离座、落座允许与座从接触过渡。转向前须满足净空。只核公称轴件、检测头
          B、座与基座。抓手、管线、动态公差及现场边界待检。
        </p>
      </section>
    </>
  )
}
