import type { Comparison, Notice, Precedent, Slot } from './dutyChangeStudy'
import { recordURL } from './recordStudy'
import './precedent.css'

const sourceLink = (p: Precedent) => recordURL() + '&duties=' + encodeURIComponent(p.source.id)
const limit = (s: string) =>
  (({ entry: '装入行程', stroke: '定位行程', clip: '止挡外伸' }) as Record<string, string>)[s] ??
  (s.startsWith('shoulder-') ? '台肩 ' + s.slice(9) : s)
export function instruction(p: Precedent) {
  return (
    p.protected +
    ' 保持不变，' +
    p.owner +
    ' 定位余量至少 ' +
    p.minimum.toFixed(6).replace(/\.?0+$/, '') +
    ' mm'
  )
}

function Source({ p }: { p: Precedent }) {
  return (
    <a target="_blank" href={sourceLink(p)} rel="noreferrer">
      查看第 {p.revision} 版依据
    </a>
  )
}

export function LastDecision({
  notice,
  slots,
  targets,
  busy,
  ignore,
  refer,
}: {
  notice: Notice
  slots: Slot[]
  targets: string[]
  busy: boolean
  ignore: () => void
  refer: (p: Precedent, edit: boolean) => void
}) {
  if (notice.status === 'unavailable')
    return <p className="st-hint">历史依据不完整。请按当前工件独立复核。</p>
  const p = notice.basis,
    s = slots[p.index],
    c = s.check?.report
  const mismatch = slots.findIndex(
    (row, i) => targets[i] && !row.choices.some((v) => v.land.key === targets[i] && v.overlap > 0)
  )
  const issue =
    notice.status === 'reassigned'
      ? '分工已变。请先核对谁负责这两段外圆。'
      : notice.status === 'edited'
        ? '关联工位已改版。请按当前接口重新确定要求。'
        : notice.status === 'ambiguous' || mismatch !== -1
          ? '请核对工位 ' +
            slots[mismatch !== -1 ? mismatch : notice.clarify!].owner +
            ' 要测哪段外圆。新旧段不能唯一对应，请独立复核。'
          : null
  return (
    <section className="pd-note" aria-label="上次设计依据">
      <div className="pd-row">
        <strong>上次的设计依据</strong>
        <Source p={p} />
      </div>
      <p>
        工位 {p.owner} · {p.land} 外伸 {p.before} → {p.after} mm，{p.protected} 保持原挡。
      </p>
      <p>
        当时定位余量 ≥ {p.minimum} mm，实得 {p.achieved} mm。
      </p>
      <details>
        <summary>当时的限制与适用范围</summary>
        <p>
          {limit(p.lower)} 与 {limit(p.upper)} 限制中点 Y 在 {p.window.join(' 至 ')} mm。
          {p.amended ? '当时单独核准了硬点变更。' : ''}设计已采用，实物待核。
        </p>
        <p>
          原件局部 +{p.axis} 对齐总装 +Y。来件 {p.workpiece.slice(0, 10)}。上次要求不会自动生效。
        </p>
      </details>
      {issue ? (
        <p className="pd-warning">{issue}</p>
      ) : (
        <>
          <p className="pd-actual">
            本次{c?.control?.scope === 'hard' ? '硬点' : '原挡'} {p.after} mm ·{' '}
            {targets.every(Boolean) ? '可按新件复算' : '先核对两项外圆'}
          </p>
          <div className="pd-row">
            <button
              className="dc-text"
              disabled={busy || !targets.every(Boolean)}
              onClick={() => refer(p, false)}
            >
              按上次目标试算
            </button>
            <button className="dc-text" disabled={busy} onClick={() => refer(p, true)}>
              改目标再算
            </button>
            <button disabled={busy} onClick={ignore}>
              忽略先例
            </button>
          </div>
        </>
      )}
    </section>
  )
}
export function DecisionDelta({ entry, minimum }: { entry: Comparison; minimum: number }) {
  const p = entry.basis
  return (
    <section className="pd-note" aria-label="本次与先例对照">
      <div className="pd-row">
        <strong>
          工位 {p.owner} ·{' '}
          {entry.result === 'keep'
            ? '已有位置达标'
            : entry.result === 'adjust'
              ? '原位余量不足'
              : '尚不能采用'}
        </strong>
        <Source p={p} />
      </div>
      <p>
        {entry.changedGoal
          ? '要求 ' + p.minimum + ' → ' + minimum + ' mm'
          : '两次均要求 ≥ ' + minimum + ' mm'}{' '}
        · 原挡外伸 {p.after} mm
      </p>
      <p>
        上次实得 {p.achieved} mm，本次原位
        {entry.atCurrent === null ? '无可行区间' : '余量 ' + entry.atCurrent + ' mm'}。
      </p>
      <details>
        <summary>中点范围怎样变了</summary>
        <p>
          上次 {p.window.join(' 至 ')} mm · 本次{' '}
          {entry.currentWindow ? entry.currentWindow.join(' 至 ') + ' mm' : '无可行区间'}。
        </p>
        <p>引用的是已采用的设计。此前的核准仅对原版生效。</p>
      </details>
    </section>
  )
}
