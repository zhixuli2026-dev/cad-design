import { mm } from './batchStudy'
import type { Code, End } from './metrologyStudy'
import {
  parts,
  steps,
  type Station,
  type Reason,
  type Focus,
  type Dia,
  type Part,
} from './takeoverStudy'
export const signed = (x: number) => (x > 0 ? '+' : '') + mm(x, 6)
const span = (x: number[]) => x.map((v) => mm(v, 6)).join(' – ')
const describe = { inside: '覆盖', outside: '不足', edge: '临界' }
const note = {
  root: '交线总偏差',
  original: '沿用原测头',
  window: '共用量程端点',
  reserve: '两端预留',
  offer: '反求范围',
  explain: '工位依据',
}
const decision = { declined: '保留原量程', trial: '上游试过扩程', original: '原始条件' }
const reasons: Record<string, string> = { root: '轴高与距离', window: '测线端点', reserve: '预留' }
type Jump = (v: Partial<Focus>) => void
export function Evidence({ w, f, jump }: { w: Station; f: Focus; jump: Jump }) {
  const r = w.data.preview.report,
    q = r.spec,
    b = r.states.find((s) => s.diameter === f.d)!
  const view = w.assembly.report.states.find((s) => s.diameter === f.d)!.interface
  const line = b.lines.find((l) => l.code === f.code)!,
    box = w.boxes[f.d][f.part],
    meter = r.source.meter
  const fixed = Math.min(...r.states.flatMap((s) => s.lines.map((l) => l.fixed.full.margin)))
  return (
    <>
      <div className="tk-heading">
        <h2>
          Ø{f.d} · {b.land} · {b.datum} 靠挡
        </h2>
        <span>工位坐标 · mm</span>
      </div>
      <p>
        轴沿 Y，{view.side === 1 ? '左端' : '右端'}止挡 Y {mm(view.stop, 4)}。轴心 Z{' '}
        {mm(b.chain.poses.nominal.z, 6)}。{f.code} 从 ({line.origin.join(', ')}) 沿 −X 检测，名义距离{' '}
        {mm(line.length, 6)}。
      </p>
      <div className="tk-objects">
        {(Object.keys(parts) as Part[]).map((k) => (
          <button
            key={k}
            aria-pressed={k === f.part}
            onClick={() =>
              jump({ part: k, mode: ['head', 'seat', 'shaft'].includes(k) ? 'local' : 'installed' })
            }
          >
            {parts[k]}
          </button>
        ))}
      </div>
      <div className="tk-focus">
        <b>
          {parts[f.part]} · Ø{f.d} 工作位
        </b>
        <p>
          实体范围 (
          {box
            .slice(0, 3)
            .map((n) => mm(n, 4))
            .join(', ')}
          ) 至 (
          {box
            .slice(3)
            .map((n) => mm(n, 4))
            .join(', ')}
          )。
        </p>
        <p>
          {f.part === 'shaft'
            ? '该规格的测量段为 ' + b.land + '，端面基准为 ' + b.datum + '。工件是已采用的外部边界。'
            : f.part === 'seat'
              ? '可换支承。夹角 ' +
                b.angle +
                '°，交线名义高度 ' +
                b.height +
                '，原总偏差 ±' +
                r.source.root +
                ' μm。轴心要求 59.9 – 60.1。'
              : f.part === 'head'
                ? '两批共用固定测头。原窗口 ' +
                  span(line.window) +
                  '，上游 ' +
                  span(line.trial) +
                  '，当前评审 ' +
                  span(line.test) +
                  '。'
                : f.part === 'base' || f.part === 'carrier'
                  ? '基座和测头安装位置是硬点。本工作区不移动它们。'
                  : f.part === 'jaw'
                    ? '本批端面靠挡。须与 V 面定位、端杆保持和装卸退距一起核对。'
                    : '仅核对保存的工作状态。轴心或外形改变后，要复核接触、压痕和退让空间。'}
        </p>
      </div>
      <div className="tk-heading">
        <h2>现在采用了什么</h2>
      </div>
      <p>
        {decision[meter.status as keyof typeof decision] ?? '沿用工位记录'}。原测头按初始偏差的最小余量{' '}
        {signed(fixed)} mm。量程第 {w.data.record.revision} 版的距离需求
        {r.distanceOnly ? '在本次假设下满足' : '仍有缺口'}，两端各留 {q.reserve} mm。测头与基座均未改动。
      </p>
      <p>
        量程评审按小轴 ±{q.root20}、大轴 ±{q.root32} μm。上游两批原交线总偏差均为 ±{r.source.root}{' '}
        μm，包含加工和重复装入。
      </p>
      <div className="tk-heading">
        <h2>交接依据</h2>
        <span>项目 {w.project.series.slice(0, 8)}</span>
      </div>
      {w.project.briefs.map((s, i) => (
        <p key={i}>{s}</p>
      ))}
      {w.project.history.map((h) => (
        <details key={h.name}>
          <summary>
            {steps[h.name]} · 第 {h.revision} 版
            {h.revision !== h.latest.revision ? ' · 已有第 ' + h.latest.revision + ' 版' : ''}
          </summary>
          <p>{h.note || '按原工件、目标和上游接口评审。'}</p>
          <small>
            版本 {h.ref.id}
            <br />
            结果摘要 {h.expected}
          </small>
        </details>
      ))}
      <p className="tk-subtle">
        工作位 STEP 摘要 {b.heldSha256}。只给已确认的部件命名，其余邻件和紧固件作为装配背景。
      </p>
    </>
  )
}

export function Consequences({
  r,
  w,
  jump,
  trial,
}: {
  r: Reason
  w: Station
  jump: Jump
  trial: boolean
}) {
  const proposed = r.after.report,
    origin = w.data.preview.report,
    q = proposed.spec
  const [which, code, pose] = r.physicalFocus
  const physical = r.physicalCoverage !== 'inside'
  const active = proposed.states.find(
    (s) => !s.chain.axisOk && s.diameter === proposed.selected.diameter
  )
  const changed = r.states.filter((t) => t.affected)
  const lineJump = (d: Dia, code: Code, pose: End) =>
    jump({ d, code, pose, part: 'head', mode: 'local' })
  const title = active
    ? 'Ø' + active.diameter + ' 轴心超差'
    : r.primary === 'coverage'
      ? '工作距离仍不足'
      : physical
        ? '原测头仍有量程缺口'
        : '仍需确认测量能力'
  return (
    <section className="tk-answer" aria-label="影响分析">
      <div className="tk-heading">
        <h2>{title}</h2>
        <span>{trial ? '试算中' : '分析 · 未采用'}</span>
      </div>
      <p>
        按「{note[r.kind]}」核对。
        {r.kind === 'root'
          ? r.states
              .filter((t) => t.rootChanged)
              .map(
                (t) =>
                  'Ø' +
                  t.diameter +
                  ' 由 ±' +
                  origin.states.find((b) => b.diameter === t.diameter)!.chain.rootUm +
                  ' 改为 ±' +
                  proposed.states.find((b) => b.diameter === t.diameter)!.chain.rootUm +
                  ' μm。'
              )
              .join('')
          : r.kind === 'reserve'
            ? '两端分别预留 ' + q.reserve + ' mm。'
            : r.kind === 'explain'
              ? '工位按两批分别装入，测头和基座共用。'
              : proposed.states[0].lines.map((l) => l.code + ' ' + span(l.test)).join('，') + ' mm。'}
        {changed.length === 1
          ? '本次输入影响 Ø' + changed[0].diameter + ' 的相关条件。'
          : changed.length
            ? '两批都要复核。'
            : '与当前评审输入相同。'}
        {r.hardpoints.fixed ? '保留现有测头。' : ''}
      </p>
      {proposed.states
        .filter((s) => !s.chain.axisOk)
        .map((active) => (
          <p className="tk-risk" key={active.diameter}>
            窗口再宽也无法消除轴心偏差。Ø{active.diameter} 高度范围 {span(active.chain.heights)}，允许
            59.9 – 60.1，余量 {signed(active.chain.axisMargin)} mm。
          </p>
        ))}
      <div className="tk-effect">
        {r.states.map((t) => (
          <div key={t.diameter}>
            <button
              className="tk-axis"
              aria-label={'核对 Ø' + t.diameter + ' 支承'}
              onClick={() =>
                jump({
                  d: t.diameter,
                  mode: 'local',
                  part: 'seat',
                  pose: proposed.states.find((b) => b.diameter === t.diameter)!.chain.critical,
                })
              }
            >
              <b>Ø{t.diameter} · 支承</b>
              <span>
                {t.seat === 'redesign' ? '须协调或改支承' : t.rootChanged ? '复核高度' : '定位条件未变'}
              </span>
            </button>
            {t.lines.map((l) => (
              <button
                aria-label={'影响 Ø' + t.diameter + ' ' + l.code}
                data-alert={l.to.state !== 'inside'}
                key={l.code}
                onClick={() => lineJump(t.diameter, l.code, l.to.side)}
              >
                <b>{l.code}</b>
                <span>
                  {l.reasons.length
                    ? l.reasons.map((k) => reasons[k]).join('、') +
                      ' · ' +
                      (l.changed ? describe[l.to.state] : '余量未变')
                    : '未受影响'}
                </span>
                <strong>
                  {l.reasons.length ? signed(l.from.margin) + ' → ' : ''}
                  {signed(l.to.margin)}
                </strong>
              </button>
            ))}
          </div>
        ))}
      </div>
      <p className="tk-subtle">
        各格为保存值到假设值的净余量，单位 mm。
        {trial ? '当前显示试算截线，实体仍在原位置。' : '点击定位原工作位。带入试算后才更换读数。'}
      </p>
      {active && (
        <>
          <div className="tk-heading">
            <h2>保留偏差，支承怎么选</h2>
          </div>
          {r.states
            .filter((t) => t.seat === 'redesign')
            .map((t) => {
              const a = r.screen.windows[t.diameter],
                current = a.find((x) => x.angle === 110)!,
                best = a.find((x) => x.possible),
                same = proposed.states.find((b) => b.diameter === t.diameter)!
              return (
                <div key={t.diameter}>
                  <p>
                    Ø{t.diameter} 的 110° 支承
                    {current.interval[0] >= current.interval[1]
                      ? '没有可行高度区间。'
                      : '交线高度须落在 ' + span(current.interval) + ' mm 内。'}
                    {!current.grid.length
                      ? '按 0.01 mm 步距找不到名义值。'
                      : '可核对 ' + current.grid.join('、') + ' mm。'}
                    如保留原件，请工艺组确认总偏差能否收紧至 ±{same.chain.limitUm} μm 以内。
                  </p>
                  {best && best.angle !== 110 && (
                    <p>
                      {r.hardpoints.common
                        ? '共角已锁定，暂不采用分角候选。'
                        : '若允许分别选角，可评估 ' +
                          best.angle +
                          '°、交线高 ' +
                          best.grid.join(' 或 ') +
                          ' mm。'}
                      只筛了轴心和接触范围，须另做支承并核对装配。
                    </p>
                  )}
                  <details>
                    <summary>看 Ø{t.diameter} 的四种候选角</summary>
                    {a.map((v) => (
                      <p key={v.angle}>
                        {v.angle}° ·{' '}
                        {!v.flank
                          ? '接触超界'
                          : v.possible
                            ? '交线高 ' + v.grid.join('、') + ' mm'
                            : '没有符合步距的高度'}
                      </p>
                    ))}
                  </details>
                </div>
              )
            })}
          <p>
            {r.screen.common.length
              ? '两批可继续评估的共角为 ' + r.screen.common.join('、') + '°。'
              : '当前四个角度没有同时满足两批的共角。'}
            {!r.screen.windows[20][3].flank
              ? '120° 时小轴最小接触 |X| ' +
                mm(r.screen.windows[20][3].contacts[0], 5) +
                ' mm，低于 5.5 mm。'
              : ''}
          </p>
        </>
      )}
      <div className="tk-heading">
        <h2>实物与部门分工</h2>
      </div>
      <p>
        没有修改实体。
        {r.states.some((v) => v.contactReview)
          ? '交线偏差改变了轴心极限，机械组需复核压头、端面保持和装卸。'
          : '轴心条件沿用量程版，不要求机械组移动支承。'}
        止挡、基座和测头安装位置保留。
      </p>
      <p>
        原测头按本次交线、未扣新增预留，最小余量 {signed(r.physicalMargin)} mm。
        {physical ? '需与量测组协调有效工作距离。' : '距离已覆盖。'}试算需求为{' '}
        {proposed.recommend.map((l) => l.code + ' ' + span(l.span)).join('，')} mm。
      </p>
      <button className="ba-link" onClick={() => lineJump(which, code, pose)}>
        定位原测头限制点 · Ø{which} {code}
      </button>
      <p className="tk-risk">
        还需量测组说明被测特征、基准和判定方法。两条线到表面的距离不能直接判定直径或跳动合格。
      </p>
    </section>
  )
}
