import type { Proof, Slot } from './dutyChangeStudy'
import { ChevronRight, Crosshair } from 'lucide-react'
import './positionGoal.css'

export type Draft = { index: number; text: string }
const mm = (n: number) => String(+n.toFixed(8))
const textOf = (id: string) =>
  (({ entry: '装入行程', stroke: '定位行程', clip: '止挡外伸' }) as Record<string, string>)[id] ??
  (id.startsWith('shoulder-') ? '台肩 ' + id.slice(9) : id)

export function GoalEditor({
  slots,
  targets,
  draft,
  edit,
  browse,
  busy,
  ready,
  index,
}: {
  slots: Slot[]
  targets: string[]
  draft?: Draft
  edit: (d?: Draft) => void
  browse: (i: number) => void
  busy: boolean
  ready: boolean
  index: number
}) {
  const blocked = !slots.every((s) => s.owner) || slots[0].owner === slots[1].owner
  if (blocked) return <p className="st-hint">反求定位余量需两项独立工位。请先核对分工。</p>
  if (!draft)
    return (
      <button disabled={busy} className="pg-open" onClick={() => edit({ index, text: '' })}>
        <Crosshair size={17} />
        按定位余量反求止挡
        <ChevronRight size={15} />
      </button>
    )
  return (
    <section aria-label="约束工位" className="pg-edit">
      <div className="du-line">
        <label>
          调整
          <select
            aria-label="求解工位"
            value={draft.index}
            disabled={busy}
            onChange={(e) => {
              const i = Number(e.target.value)
              edit({ ...draft, index: i })
              browse(i)
            }}
          >
            {slots.map((s, i) => (
              <option key={i} value={i}>
                工位 {s.owner} ·{' '}
                {s.choices.find((o) => o.land.key === targets[i])?.land.name ?? '待选段'}
              </option>
            ))}
          </select>
        </label>
        <span>{slots[1 - draft.index].owner} 保持原挡</span>
      </div>
      <textarea
        aria-label="定位委托"
        rows={2}
        maxLength={144}
        disabled={busy}
        value={draft.text}
        placeholder="尽量少改，定位余量至少留 0.5 mm"
        onChange={(e) => edit({ ...draft, text: e.target.value })}
      />
      <div className="du-line">
        <span>{ready ? '按本次委托试算，硬点另行确认' : '先对应两段外圆，再试算'}</span>
        <button className="dc-text" disabled={busy} onClick={() => edit()}>
          返回手动
        </button>
      </div>
    </section>
  )
}

export function GoalResult({ report: r }: { report: Proof['report'] }) {
  const g = r.objective!
  const s = r.slots[g.index],
    c = s.check!.report,
    p = s.byGoal?.report.proposal
  const limits = c.limits!,
    win = limits.window
  const rise = p ? +(p.y - c.original.center[1]).toFixed(8) : 0
  const motion =
    rise === 0 ? '保留原位' : '向 ' + (rise > 0 ? '+Y' : '−Y') + ' 移 ' + mm(Math.abs(rise)) + ' mm'
  const old = c.reach
  const q = r.query.goal!
  const area = g.allowedY
  const side = g.side === 'left' ? '左' : '右'
  const stops = (v: number) => (100 * (v - win![0])) / (win![1] - win![0])
  return (
    <section className="pg-answer" aria-label="余量试算结果">
      <p className="pg-brief">{q.text}</p>
      <p>
        工位 {g.owner} · {g.land} · {s.end.name} {side}定位 · 定位余量 ≥ {g.minimum} mm
      </p>
      {g.status === 'ready' && p && win && area && g.worst ? (
        <>
          <h2>
            止挡{motion}，{g.protected} 保持原挡
          </h2>
          <div className="pg-values">
            <span>外伸</span>
            <b>
              {old} → {p.reach} mm
            </b>
            <span>定位面 Y</span>
            <b>
              {mm(c.original.center[1] + c.original.end.at)} → {mm(p.y + s.end.at)} mm
            </b>
            <span>工件中点 Y</span>
            <b>
              {c.original.center[1]} → {p.y} mm
            </b>
          </div>
          <div aria-label="中点允许范围" className="pg-range">
            <div className="du-line">
              <span>
                {textOf(g.lower)}　{win[0]}
              </span>
              <span>
                {win[1]}　{textOf(g.upper)}
              </span>
            </div>
            <div aria-hidden="true" className="pg-band">
              <span
                style={{
                  left: stops(area[0]) + '%',
                  width: Math.max(0, stops(area[1]) - stops(area[0])) + '%',
                }}
              />
              <i style={{ left: stops(p.y) + '%' }} />
            </div>
            <p>
              中点可选 {area[0]} 至 {area[1]} mm · 实得余量 {p.slack} mm
            </p>
          </div>
          <p>
            最坏 {g.worst.ray} 距边 {g.worst.distance} mm，要求 ≥ {g.worst.reserve} mm。
          </p>
          {c.control?.scope === 'hard' && rise !== 0 && (
            <p className="dc-fail">项目硬点待核准。位移不能直接用作返修量。</p>
          )}
          <details className="pg-why">
            <summary>为什么选 {p.reach} mm</summary>
            <p>
              从中点允许范围两端各留 {g.minimum} mm，
              {rise === 0 ? '原位仍满足，保持现有外伸。' : '按 0.001 mm 步距选离原位最近的可行值。'}
            </p>
            <p>
              原位余量 {limits.slack ?? '未知'} mm · 本次最大可留 {g.maxReserve} mm。
            </p>
            {s.near?.report.proposal && (
              <p>
                仅按原要求最少改动，外伸 {s.near.report.proposal.reach} mm，余量{' '}
                {s.near.report.proposal.slack} mm。
              </p>
            )}
            {c.outcome === 'rebuild' && c.proposal && (
              <p>
                优先余量，外伸 {c.proposal.reach} mm，余量 {c.proposal.slack} mm。
              </p>
            )}
            <p>
              已查极限测线、装入位置、实体接触和原固定条件。保留另一工位的布置，按新件更新依据。实际加工和计量能力待复核。
            </p>
          </details>
        </>
      ) : (
        <div className="dc-fail" role="alert">
          <h2>
            {g.status === 'protected'
              ? '受保护的工位也需要处理'
              : g.status === 'insufficient'
                ? '定位余量不够'
                : '当前条件无法采用'}
          </h2>
          <p>
            {g.status === 'protected'
              ? '工位 ' + g.protected + ' 无法沿用原挡。请核对另一项，或返回手动暂缓。'
              : g.status === 'insufficient'
                ? '按现有约束与步距，最多可留 ' + (g.maxReserve ?? 0) + ' mm。请复核目标或变更条件。'
                : '检查定位侧、测量段、装卸和固定条件。可保留原设计并暂缓。'}
          </p>
        </div>
      )}
    </section>
  )
}
