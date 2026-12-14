import { fmt } from './datumData'
import { errors } from './guideData'
import {
  axes,
  scope,
  intent,
  statement,
  resetFields,
  axialFields,
  gripFields,
  trial,
  reasons,
  type Axis,
  type Board,
  type Details,
  type Draft,
  type Policy,
  type Variant,
} from './guideOptions'
import './guideOptions.css'
type FormProps = { value: Draft; edit: (v: Draft) => void; reference: Axis; practice?: boolean }

export function Options({ value, edit, reference, practice }: FormProps) {
  const { text, values } = value
  const policy = intent(text)
  const set = (patch: Partial<Details>) => edit({ ...value, values: { ...values, ...patch } })
  const update = (p: Policy, cut: boolean) => edit({ ...value, text: statement(p, cut) })
  function field(k: keyof Details, title: string, label = false) {
    return (
      <label>
        {title}
        <input
          aria-label={title}
          value={values[k]}
          maxLength={label ? 48 : 10}
          inputMode={label ? 'text' : 'decimal'}
          autoComplete="off"
          onChange={(e) => set({ [k]: e.target.value })}
        />
      </label>
    )
  }
  return (
    <div className="op-input">
      <div className="pr-row">
        <b>方向与改料权限</b>
        {practice && (
          <button
            className="pr-link"
            onClick={() =>
              edit({ text: statement('open', true), axes: [...axes], values: { ...trial } })
            }
          >
            填入比选示例
          </button>
        )}
      </div>
      <label>
        功能委托
        <textarea
          rows={2}
          aria-label="比选委托"
          value={text}
          maxLength={96}
          onChange={(e) => edit({ ...value, text: e.target.value })}
        />
      </label>
      <div className="pr-options">
        {(Object.keys(scope) as Policy[]).map((k) => (
          <button
            key={k}
            aria-pressed={policy?.policy === k}
            onClick={() => update(k, policy?.cut ?? false)}
          >
            {scope[k]}
          </button>
        ))}
      </div>
      {!policy ? (
        <p className="op-warn">请明确是否允许换向和去料。下方选项可重写委托。</p>
      ) : (
        <>
          {policy.policy !== 'fixed' && (
            <div className="op-axes">
              <span>{policy.policy === 'ask' ? '参考与待议' : '可选方向'}</span>
              {axes.map((a) => (
                <label key={a}>
                  <input
                    type="checkbox"
                    aria-label={'比较 ' + a}
                    checked={a === reference || value.axes.includes(a)}
                    disabled={a === reference}
                    onChange={(e) =>
                      edit({
                        ...value,
                        axes: e.target.checked ? [...value.axes, a] : value.axes.filter((x) => x !== a),
                      })
                    }
                  />
                  {a}
                </label>
              ))}
            </div>
          )}
          <label className="op-cut">
            <input
              type="checkbox"
              checked={policy.cut}
              onChange={(e) => update(policy.policy, e.target.checked)}
            />
            必要时只许缩短选定手柄端
          </label>
        </>
      )}
      <details>
        <summary>轴向极限 · {values.drawing || '未知'}</summary>
        <p>独立极值组合。最长轴伸要留在板内，最短行程要抽得出。</p>
        <div className="sd-grid">
          {field('drawing', '轴向图样', true)}
          {field('stroke', '行程来源', true)}
          {field('pinMin', '轴伸下限')}
          {field('pinMax', '轴伸上限')}
          {field('plateMin', '板厚下限')}
          {field('plateMax', '板厚上限')}
          {field('travelMin', '行程下限')}
          {field('travelMax', '行程上限')}
          {field('recess', '销顶最小内缩')}
        </div>
        <button className="pr-link" onClick={() => set(resetFields(axialFields))}>
          清空轴向条件
        </button>
      </details>
      <details>
        <summary>工具与操作窗口 · {values.owner || '未知'}</summary>
        <p>
          刚性工具贴在手柄端部下方，随端部移动。窗口是总装 XY 可用范围，四边均须留出通道净空。单位 mm。
        </p>
        {field('owner', '工具及窗口来源', true)}
        <div className="sd-grid">
          {field('bite', '向内搭接')}
          {field('overhang', '向外伸出')}
          {field('width', '工具宽度')}
          {field('drop', '下探深度')}
          {field('left', '窗口 X 下限')}
          {field('right', '窗口 X 上限')}
          {field('bottom', '窗口 Y 下限')}
          {field('top', '窗口 Y 上限')}
        </div>
        <button className="pr-link" onClick={() => set(resetFields(gripFields))}>
          清空工具条件
        </button>
      </details>
    </div>
  )
}

const distance = (n?: number | null) => (n == null ? '未知' : fmt(n) + ' mm')
type OutputProps = {
  locked: boolean
  board: Board
  current: Variant
  denied: Axis[]
  switchTo: (row: Variant) => void
}

export function OptionsResult({ locked, board, current, denied, switchTo }: OutputProps) {
  const { comparison: c } = board
  const { request: q, rules } = c
  const best = c.order.find((a) => !denied.includes(a))
  const ask = c.discuss && !denied.includes(c.discuss) ? c.discuss : null
  const get = (a: Axis) => c.rows.find((r) => r.axis === a)!
  const winner = best && get(best)
  const { review: r, grip: g, axial: a, adjacent } = current
  const next = r.after
  const k = current.axis
  const vetoed = denied.includes(k)
  const state = (row: Variant) =>
    locked && row.axis === k
      ? '已复验'
      : denied.includes(row.axis)
        ? '已否决'
        : row.state === 'ask'
          ? '待协商'
          : row.state === 'blocked'
            ? '受限'
            : row.axis === best
              ? '推荐'
              : '可选'
  const binding = adjacent && Object.entries(adjacent.gaps).sort((a, b) => a[1] - b[1])[0]
  return (
    <>
      <div className="pr-row">
        <h2>
          {locked ? '复验通过 · ' + k : best ? '建议 ' + best : ask ? '需要协商' : '暂无可采用方案'}
        </h2>
        <small>
          {rules.reference} 起始 · {scope[rules.policy]}
        </small>
      </div>
      {locked && (
        <p>
          仅复验了 {k} 方案。
          {next.reach === r.before.reach ? '保留原件。' : '端距 ' + fmt(next.reach) + ' mm。'}
          报告和就位副本已可下载。
        </p>
      )}
      {!locked && winner && (
        <p>
          {winner.removed === 0
            ? '可保留原件。'
            : '可行方向中去料最少，减少 ' + fmt(winner.removed) + ' mm³。'}
          扣除 {q.clearance} mm 要求后，通道余量 {distance(winner.margin)}。
        </p>
      )}
      {!locked && ask && (
        <p className="op-question">
          能否允许转到 {ask}？
          {get(ask).removed === 0 ? '可保留原件。' : '需去料 ' + fmt(get(ask).removed) + ' mm³。'}
          未同意前仅可对照。
        </p>
      )}
      <div className="op-list" role="group" aria-label="方向方案">
        <div>
          <span>方向</span>
          <span>端距 mm</span>
          <span>通道余量</span>
          <span>判断</span>
        </div>
        {c.rows.map((row) => (
          <button
            disabled={locked}
            key={row.axis}
            aria-label={'查看 ' + row.axis}
            aria-pressed={row.axis === k}
            onClick={() => switchTo(row)}
          >
            <strong>{row.axis}</strong>
            <span>{fmt(row.review.after.reach)}</span>
            <span>{row.margin == null ? '—' : fmt(row.margin)}</span>
            <span>{state(row)}</span>
          </button>
        ))}
      </div>
      <div className="pr-row">
        <h3>当前查看 {k}</h3>
        <small>
          {state(current)} ·{' '}
          {next.reach === r.before.reach ? '原长' : '缩短 ' + fmt(r.before.reach - next.reach) + ' mm'}
        </small>
      </div>
      {current.issues.map((i) => (
        <p key={i} className="op-warn">
          {reasons[i] || errors[i] || i}
        </p>
      ))}
      {vetoed && <p className="op-warn">已否决此案，恢复后方可重新选择。</p>}
      {binding && adjacent && (
        <p>
          若保留到 {fmt(adjacent.reach)} mm，
          {binding[0] === 'window'
            ? '工具至窗口边缘'
            : binding[0] === 'tool'
              ? '工具至横梁'
              : '手柄至横梁'}
          仅 {fmt(binding[1])} mm，低于 {q.clearance} mm。
        </p>
      )}
      {current.margin === 0 && !current.issues.length && (
        <p className="op-warn">通道净空刚好达到要求，工具与横梁的位置误差还需另计。</p>
      )}
      <dl className="op-meter">
        <dt className={current.sweep && !current.sweep.safe ? 'op-negative' : ''}>销与横梁</dt>
        <dd>{distance(current.sweep?.lower)}</dd>
        <dt className={g?.beam && !g.beam.safe ? 'op-negative' : ''}>工具与横梁</dt>
        <dd>{distance(g?.beam?.lower)}</dd>
        <dt className={g && g.window < q.clearance ? 'op-negative' : ''}>工具至窗口边缘</dt>
        <dd>{distance(g?.window)}</dd>
        <dt className={a && a.margins[0] < 0 ? 'op-negative' : ''}>最短导向 / 要求</dt>
        <dd>
          {distance(a?.length)} / {q.length}
        </dd>
        <dt className={a && a.margins[1] < 0 ? 'op-negative' : ''}>抽出余隙 / 要求</dt>
        <dd>
          {distance(a?.release)} / {q.clearance}
        </dd>
        <dt className={a && a.margins[2] < 0 ? 'op-negative' : ''}>销顶内缩 / 要求</dt>
        <dd>
          {distance(a?.recess)} / {q.axial?.recess ?? '—'}
        </dd>
      </dl>
      <details>
        <summary>依据与未决</summary>
        <p>
          止靠 {fmt(next.pad)} mm²，要求 ≥ {q.area}。最差单边 {distance(r.plan.fit.radial)}，要求 ≥{' '}
          {q.radial}。直径差上限 {distance(r.plan.fit.max)}，要求 ≤ {q.play}。
        </p>
        <p>
          按可行、去料少、通道余量大、优先原方向排序。余量取销、工具与横梁及窗口边缘净空中最小值，扣除要求。整站只复验确认的方向。
        </p>
        <p>
          {q.authority} · {q.limits?.drawing} · {q.axial?.drawing} · {q.axial?.stroke} · {q.grip?.owner}{' '}
          · {q.beam?.owner}
        </p>
        <p>工具按刚性包络核对。受力、实际握持、防转和制造仍需确认。</p>
      </details>
    </>
  )
}
