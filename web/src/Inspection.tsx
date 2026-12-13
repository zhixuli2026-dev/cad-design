import { useState } from 'react'
import { Plus, Check, CircleAlert } from 'lucide-react'
import { SightFields, SightInfo, sightLabel } from './Sight'
import type { Sight } from './Sight'
import { groupReady, midpoint } from './coverage'
import type { Duty, Inspection, Coverage, Position, Stored } from './coverage'
import './inspection.css'

const ownerNames = { A: '工位 A', B: '工位 B', either: '可分配', pending: '待定' }
const draft = (sight: Sight): Duty => ({ code: '', revision: '', owner: 'pending', sight })
export function InspectionFields({
  value,
  group,
  busy,
  update,
}: {
  value?: Sight
  group?: Inspection
  busy: boolean
  update: (v?: Sight, g?: Inspection) => void
}) {
  const [tab, pick] = useState(0)
  const k = Math.min(tab, (group?.tasks.length ?? 1) - 1)
  function add(v: Sight) {
    const copy = draft({ ...v, source: '', confirmed: false })
    if (!group) {
      pick(0)
      update(undefined, { mode: 'same', source: '', confirmed: false, tasks: [draft(v), copy] })
    } else {
      pick(group.tasks.length)
      update(undefined, { ...group, confirmed: false, tasks: [...group.tasks, copy] })
    }
  }
  if (!group)
    return (
      <>
        <SightFields value={value} busy={busy} change={(v) => update(v)} />
        {value && (
          <div className="ip-add">
            <button type="button" className="incoming-text" disabled={busy} onClick={() => add(value)}>
              <Plus size={14} />
              增加测点与分工
            </button>
          </div>
        )}
      </>
    )
  const t = group.tasks[k]
  const change = (patch: Partial<Inspection>) =>
    update(undefined, { ...group, confirmed: false, ...patch })
  function revise(patch: Partial<Duty>) {
    change({ tasks: group!.tasks.map((d, i) => (i === k ? { ...d, ...patch } : d)) })
  }
  function remove() {
    const rest = group!.tasks.filter((_, i) => i !== k)
    pick(0)
    if (rest.length === 1) update({ ...rest[0].sight, confirmed: false })
    else change({ tasks: rest })
  }
  return (
    <>
      <section className="adj-fields ip-edit">
        <div className="incoming-inline">
          <h3>检测分工</h3>
          {group.tasks.length < 4 && (
            <button className="incoming-text" disabled={busy} onClick={() => add(t.sight)}>
              增加测点
            </button>
          )}
        </div>
        <label>
          布置要求
          <select
            disabled={busy}
            value={group.mode}
            onChange={(e) => change({ mode: e.target.value as Inspection['mode'] })}
          >
            <option value="same">全部在同一安装位置完成</option>
            <option value="split">允许两处独立布置</option>
          </select>
        </label>
        <label>
          分工依据
          <input
            disabled={busy}
            value={group.source}
            maxLength={64}
            placeholder="如 分工纪要 M12"
            onChange={(e) => change({ source: e.target.value })}
          />
        </label>
        <p>工位 A、B 采用相同工位条件，分别布置。未核查多头共存。待定项只给建议。</p>
        <div className="ms-tabs">
          {group.tasks.map((d, i) => (
            <button
              key={i}
              type="button"
              disabled={busy}
              aria-pressed={k === i}
              aria-label={'编辑测点 ' + (i + 1)}
              onClick={() => pick(i)}
            >
              {d.code || '测点 ' + (i + 1)}{' '}
              {d.sight.confirmed && d.revision.trim() && d.code.trim() ? '✓' : '·'}
            </button>
          ))}
        </div>
        <div className="adj-grid">
          <label>
            任务编号
            <input
              value={t.code}
              maxLength={20}
              disabled={busy}
              placeholder="P01"
              onChange={(e) => revise({ code: e.target.value.toUpperCase() })}
            />
          </label>
          <label>
            要求版次
            <input
              value={t.revision}
              maxLength={24}
              disabled={busy}
              placeholder="R1"
              onChange={(e) => revise({ revision: e.target.value })}
            />
          </label>
          <label>
            工位归属
            <select
              value={t.owner}
              disabled={busy}
              onChange={(e) => revise({ owner: e.target.value as Duty['owner'] })}
            >
              {Object.entries(ownerNames).map(([id, n]) => (
                <option value={id} key={id}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </div>
        {t.code && group.tasks.some((d, i) => i !== k && t.code.trim() === d.code.trim()) && (
          <p className="adj-fail">任务编号重复，请核对。</p>
        )}
      </section>
      <SightFields
        value={t.sight}
        busy={busy}
        multi={group.tasks.length}
        change={(v) => (v ? revise({ sight: v }) : remove())}
      />
      <section className="adj-fields ip-confirm">
        {!groupReady(group) && (
          <p>每项需核对测量条件、版次与唯一编号。编号可用大写字母、数字和 . _ -，请以字母或数字开头。</p>
        )}
        <label className="cmp-confirm">
          <input
            type="checkbox"
            disabled={busy || !groupReady(group)}
            checked={group.confirmed}
            onChange={(e) => change({ confirmed: e.target.checked })}
          />
          已核对 {group.tasks.length} 项任务、归属和布置要求
        </label>
      </section>
    </>
  )
}

const labels = {
  ready: '分工方案通过',
  conflict: '同位要求与指定分工冲突',
  pending: '可行分工待确认',
  review: '仍有条件待复核',
  uncovered: '有任务尚未覆盖',
  disjoint: '各项可达，未找到共同位置',
  capacity: '现有分工下无法覆盖全部任务',
}
const mm = (v: number) => v + ' mm'
export function CoveragePanel({
  spec,
  result,
  rows,
  active,
  task,
  manual,
  disabled,
  pick,
  trial,
}: {
  spec: Inspection
  result: Coverage
  rows: Position[]
  active: number
  task: number
  manual: string | null
  disabled: boolean
  pick: (i: number, j: number) => void
  trial: (n: number) => void
}) {
  const ok = result.state === 'ready'
  const point = midpoint(result.state, rows, manual)
  const list = (indices: number[]) => indices.map((i) => rows[i].offset).join('、') + ' mm'
  return (
    <section className={'adj-answer ip-result ' + (ok ? '' : 'adj-none')} role="status">
      <h3>
        {ok ? <Check size={17} /> : <CircleAlert size={16} />}
        {labels[result.state]}
      </h3>
      <p>
        {spec.mode === 'same' ? '同位完成' : '允许独立布置'} · {spec.source}
      </p>
      <p>
        已查 {rows.length} 个位置 · 全部测点共同通过
        {result.common.length ? ' ' + list(result.common) : ' 0 处'}
      </p>
      {result.pending.length > 0 && <p>归属待定 · {result.pending.join('、')}，需明确授权后重算。</p>}
      {result.uncovered.length > 0 && <p>未证实可用 · {result.uncovered.join('、')}</p>}
      {result.layouts.map((l) => (
        <button
          className="ip-layout"
          key={l.station}
          disabled={disabled}
          onClick={() =>
            pick(
              l.index,
              result.tasks.findIndex((t) => t.code === l.codes[0])
            )
          }
        >
          {!ok && '建议 · '}工位 {l.station} · {mm(rows[l.index].offset)}　{l.codes.join('、')}
        </button>
      ))}
      {point !== undefined && (
        <p className="adj-probe">
          相邻位置受不同量程限制。
          <button className="incoming-text" disabled={disabled} onClick={() => trial(point)}>
            补查 {mm(point)}
          </button>
        </p>
      )}
      <div className="ip-matrix">
        <table>
          <caption>选中单元格查看测量线 · 位移 mm</caption>
          <thead>
            <tr>
              <th scope="col">任务</th>
              {rows.map((r, i) => (
                <th scope="col" key={i}>
                  {r.offset || '原位'}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {spec.tasks.map((d, k) => (
              <tr key={d.code}>
                <th scope="row">
                  {d.code}
                  <small>
                    {ownerNames[d.owner]} · {d.revision}
                  </small>
                </th>
                {rows.map((r, i) => {
                  const v = r.readings![k]
                  const title = result.tasks[k].review.includes(i)
                    ? '待核'
                    : !r.mechanical
                      ? '机械'
                      : v.status === 'pass'
                        ? '通过'
                        : '未过'
                  return (
                    <td key={i}>
                      <button
                        type="button"
                        data-state={title}
                        aria-pressed={i === active && task === k}
                        aria-label={d.code + ' 位移 ' + r.offset + ' mm ' + title}
                        title={sightLabel(v)}
                        disabled={disabled}
                        onClick={() => pick(i, k)}
                      >
                        {title}
                      </button>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p>「机械」表示装卸、偏差或直移未通过。每处独立核查，不含多头共存。</p>
    </section>
  )
}
export function PastInspection({ spec, saved }: { spec: Inspection; saved: Stored }) {
  const indices = [...new Set(saved.coverage.layouts.map((l) => l.index))].sort((a, b) => a - b)
  return (
    <details className="ip-past">
      <summary>检测分工 · {spec.source}</summary>
      <p>{spec.mode === 'same' ? '同位完成' : '允许独立布置'} · 原工位复核 · 未核查多头共存</p>
      {saved.coverage.layouts.map((l) => {
        const pos = saved.positions[indices.indexOf(l.index)]
        return (
          <div key={l.station}>
            <h3>
              工位 {l.station} · {mm(pos.offset)} · {l.codes.join('、')}
            </h3>
            <p>
              总装原点 ({pos.pose.x}, {pos.pose.y}, {pos.pose.z}) mm
            </p>
            {l.codes.map((code) => {
              const t = spec.tasks.find((d) => d.code === code)!
              return (
                <details key={code}>
                  <summary>
                    {code} · {t.revision} · {t.sight.source} · {ownerNames[t.owner]}
                  </summary>
                  <SightInfo value={pos.readings.find((r) => r.code === code)!} spec={t.sight} />
                </details>
              )
            })}
          </div>
        )
      })}
    </details>
  )
}
