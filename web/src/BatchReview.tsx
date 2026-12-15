import { useState } from 'react'
import { Crosshair } from 'lucide-react'
import { mm, names, reason, span, type Issue, type Preview, type Query, type State } from './batchStudy'

const hits: Record<string, string> = {
  target: '目标',
  other: '其他段',
  edge: '段边',
  reserve: '边距不足',
  miss: '落空',
  unassigned: '待选',
  screen: '挡片',
}
type Jump = (diameter: number | null, item: string, ray?: string | null) => void
type Apply = (q: Query) => void
export function Problems({ faults, jump }: { faults: Issue[]; jump: Jump }) {
  return (
    <div className="ba-problems">
      {faults.map((f, j) => (
        <button key={j} onClick={() => jump(f.diameter, f.item, f.ray)}>
          <Crosshair size={15} />
          {reason(f)}
          <span>{names[f.item]}</span>
        </button>
      ))}
    </div>
  )
}
function Controls({ q, apply }: { q: Query; apply: Apply }) {
  const [delta, setDelta] = useState(String(q.extension))
  const good = /^\d(?:\.\d{1,6})?$/.test(delta) && +delta <= 7
  return (
    <details className="ba-tune">
      <summary>试算量程、偏差与遮挡</summary>
      <div className="ba-wrap">
        <label>
          只扩远端 mm
          <input
            aria-label="试算增量"
            value={delta}
            inputMode="decimal"
            onChange={(e) => setDelta(e.target.value)}
          />
        </label>
        <button
          className="ba-link"
          disabled={!good}
          onClick={() => apply({ ...q, extension: +delta, declined: false })}
        >
          按输入值试算
        </button>
      </div>
      {!good && <p role="alert">请输入 0 至 7，最多保留六位小数。</p>}
      <div className="ba-wrap">
        <label>
          交线偏差
          <select value={q.microns} onChange={(e) => apply({ ...q, microns: +e.target.value })}>
            <option value="30">±30 μm</option>
            <option value="32">±32 μm</option>
          </select>
        </label>
        <label>
          <input
            type="checkbox"
            checked={q.screen}
            onChange={(e) => apply({ ...q, screen: e.target.checked })}
          />
          加入试挡片
        </label>
      </div>
      <label>
        <input
          type="checkbox"
          checked={q.oneStop}
          onChange={(e) => apply({ ...q, oneStop: e.target.checked })}
        />
        换型时不得换止挡
      </label>
      <p className="ba-muted">改变条件就重新计算两批。量程仅用于假设，固定接口没有移动。</p>
    </details>
  )
}

export function Analysis({
  x,
  i,
  jump,
  apply,
  choose,
  readOnly,
  beam,
}: {
  x: Preview
  i: number
  jump: Jump
  apply: Apply
  choose: (face: number) => void
  readOnly: boolean
  beam: number
}) {
  const { decision: d, query: q, states } = x.report,
    s = states[i],
    p = x.views[i].part.part,
    h = d.range
  const missing = states.filter((s) => !s.land)
  const tight = states
    .flatMap((row) => row.beams.map((b) => ({ d: row.diameter, b })))
    .sort((a, b) => a.b.coverage.margin - b.b.coverage.margin)[0]
  const gap = h.currentMargin
  const key = d.first
  const original = h.status !== 'trial'
  const decision = missing.length
    ? '两批分别测哪一段？'
    : d.outcome === 'conditional'
      ? '两批试算覆盖，待量测组确认'
      : d.outcome === 'range'
        ? original
          ? '原量程不能覆盖两批'
          : key?.code === 'edge'
            ? '量程临界，需复核'
            : '试算量程仍不足'
        : key
          ? reason(key)
          : '需复核'
  const showHead = () => jump(h.diameter, 'head', h.ray)
  const canTry = h.suggestion !== null && !readOnly && h.suggestion !== q.extension
  return (
    <>
      <div className="ba-kicker">
        {readOnly ? '按版复算' : '未保存'} · {q.oneStop ? '只用同一止挡' : '允许停机换型'} · {q.pitch} mm
        接口
      </div>
      <h1>{decision}</h1>
      {!missing.length ? (
        <section aria-label="共用判断">
          <p>
            固定检测头与基座。{s.cut.angle}° 支承交线高度相差 {d.heightDifference} mm，需换支承。
            {d.stop === 'shared' ? (
              <>
                两批可用外伸的交集为 {span(d.intersection)} mm，止挡可共用，取 <b>{d.shared} mm</b>。
              </>
            ) : d.stop === 'separate' ? (
              q.oneStop ? (
                '两批无法共用止挡。'
              ) : (
                '还需换止挡。'
              )
            ) : (
              '止挡位置待定。'
            )}
          </p>
          {d.outcome === 'blocked' && (
            <Problems faults={d.faults.filter((v) => v.stage !== 'range')} jump={jump} />
          )}
          {d.outcome !== 'blocked' && (
            <div className="ba-range">
              <button className="ba-link" onClick={showHead}>
                <Crosshair size={15} />Ø{h.diameter} · {h.ray} · 定位检测头
              </button>
              <p>
                最远 {mm(h.distance)} mm，原上限 {h.far} mm，差 {mm(h.required)} mm。
              </p>
              {original ? (
                <p>
                  {h.status === 'declined'
                    ? '已保留原量程，缺口仍在。'
                    : '建议请量测组核实能否只扩远端，保留近端。'}
                </p>
              ) : (
                <p>
                  假设远端增加 {q.extension} mm，
                  <b className={gap < 0.001 ? 'ba-warn' : ''}>最小余量 {mm(gap * 1000, 4)} μm</b>。
                </p>
              )}
              {!original && (
                <button className="ba-link" onClick={() => jump(tight.d, 'head', tight.b.code)}>
                  核对 Ø{tight.d} · {tight.b.code} {tight.b.coverage.side === 'near' ? '近端' : '远端'}
                </button>
              )}
              {!original && gap >= 0 && gap < 0.001 && (
                <p className="ba-warn">不足 1 μm，无法据此承诺测量精度。</p>
              )}
              {!readOnly && (
                <div className="ba-actions">
                  {canTry && (
                    <button
                      className="primary"
                      onClick={() => apply({ ...q, extension: h.suggestion!, declined: false })}
                    >
                      试扩 {h.suggestion} mm
                    </button>
                  )}
                  {original ? (
                    h.status !== 'declined' && (
                      <button onClick={() => apply({ ...q, declined: true })}>保留原量程</button>
                    )
                  ) : (
                    <button onClick={() => apply({ ...q, extension: 0, declined: false })}>
                      恢复原量程
                    </button>
                  )}
                </div>
              )}
              <details>
                <summary>为什么不能整体平移量程？</summary>
                <p>
                  要覆盖所有远点，至少向远端移 {mm(h.shift[0])} mm。为保住近点，最多移 {mm(h.shift[1])}{' '}
                  mm。两个要求没有交集。
                </p>
                <p>
                  按 0.001 mm 网格向上取值，避开 ±0.000001 mm 的数值临界带。尚未确认设备能调整到该规格。
                </p>
              </details>
            </div>
          )}
          {d.outcome === 'blocked' && (
            <p className="ba-warn">扩大量程无法单独解决。请先核对以上条件。</p>
          )}
        </section>
      ) : (
        <p>在三维、轴向投影或下方列表点选图样外圆。相同直径可能对应不同的测量任务。</p>
      )}
      <div className="ba-lines" aria-label="两批共用与换型">
        {states.map((row, j) => (
          <button key={row.source} aria-pressed={i === j} onClick={() => jump(row.diameter, 'shaft')}>
            <b>
              Ø{row.diameter} · {row.land?.name ?? '待选'}
            </b>
            <span>支承高 {row.cut.height}</span>
            <span>{row.reach === null ? '定位待核' : '外伸 ' + row.reach}</span>
          </button>
        ))}
      </div>
      {!readOnly && <Controls key={x.fingerprint} q={q} apply={apply} />}
      <section aria-label="当前工况">
        <h2>
          Ø{s.diameter} · {s.land?.name ?? '选测量段'} · {s.end.name}{' '}
          {s.end.side === 'left' ? '左' : '右'}端定位
        </h2>
        <p className="ba-muted">
          局部 +{s.axis} 对齐总装 +Y · {s.source.slice(0, 10)} ·{' '}
          {s.terms.side ? '已指定定位侧' : '暂按左端'}{' '}
        </p>
        {q.parts[i].brief && <p>委托　{q.parts[i].brief}</p>}
        {q.parts[i].requiredPitch && (
          <p>
            安装架要求孔距 {q.parts[i].requiredPitch} mm · 固定基座 {q.pitch} mm
          </p>
        )}
        {!readOnly && (
          <div className="ba-face">
            {p.lands
              .filter((v) => v.diameter === s.diameter)
              .map((v) => (
                <button key={v.key} aria-pressed={s.land?.key === v.key} onClick={() => choose(v.face)}>
                  测 {v.name}
                </button>
              ))}
            {p.planes
              .filter((v) => v.side !== 'shoulder')
              .map((v) => (
                <button key={v.key} aria-pressed={s.end.key === v.key} onClick={() => choose(v.face)}>
                  {v.side === 'left' ? '左' : '右'}端 {v.name}
                </button>
              ))}
          </div>
        )}
        <Evidence s={s} jump={jump} beam={beam} />
      </section>
      <details className="ba-data">
        <summary>共用依据与待协调事项</summary>
        <p>
          两批使用同一总装坐标，分别上件。检测头、基座与安装架为既定边界。两测线位于 Y 0 和 2，沿 −X。
        </p>
        {states.map((row) => (
          <p key={row.source}>
            Ø{row.diameter} · {row.end.side === 'left' ? '左' : '右'}挡可用外伸 {span(row.limits)}
            {row.terms.reach != null ? '，已固定' : ''}
          </p>
        ))}
        <p>
          {d.intersection
            ? '同侧交集 ' + span(d.intersection) + ' mm，选择网格中点。'
            : '同侧无共同可用外伸或某批定位未确定。'}
        </p>
        <p>
          机械组核实支承、止挡、工具与完整装卸路径。量测组确认量程、标定和精度。控制组核实换型防错和联锁。需经制造、重复定位和实物试验。
        </p>
        <p>
          研究假设为轴径 ±0.1 mm、半角 ±0.02°、交线 ±{q.microns} μm。轴向误差沿用 M12
          研究分配，参数随交接文件保存。
        </p>
      </details>
    </>
  )
}

function Evidence({ s, beam, jump }: { s: State; beam: number; jump: Jump }) {
  const a = s.beams[beam]
  return (
    <>
      <div className="ba-rays" aria-label="测量首点">
        {s.beams.map((b, k) => (
          <button
            key={b.code}
            aria-pressed={k === beam}
            onClick={() => jump(s.diameter, b.hit === 'screen' ? 'screen' : 'head', b.code)}
          >
            <b>{b.code}</b>
            <span>
              {hits[b.hit]} {b.name}
            </span>
            <span>{b.length === null ? '—' : mm(b.length, 4) + ' mm'}</span>
          </button>
        ))}
      </div>
      {a.hit === 'target' ? (
        <p>
          {a.code} 极限 {span(a.distance)} mm
          <br />
          当前量程 {span(a.trial)} mm ·{' '}
          {a.coverage.state === 'inside' ? '覆盖' : a.coverage.state === 'edge' ? '临界' : '不足'}
        </p>
      ) : (
        <p>当前首点未确认命中目标，无法据此核准量程。</p>
      )}
      <div className="ba-actions">
        <button onClick={() => jump(s.diameter, 'seat')}>核对支承</button>
        {s.geometry && <button onClick={() => jump(s.diameter, 'stop')}>核对止挡</button>}
      </div>
      <p>
        轴高极限 {span([s.cut.zMin, s.cut.zMax])} mm
        <br />
        目标 60 ±0.1 mm · 余量 {mm(s.cut.margin * 1000, 3)} μm
      </p>
      {s.midY !== null && (
        <p>
          中点 Y {s.midY} · 定位余量 {s.slack ?? '待核'} mm
        </p>
      )}
      {s.geometry && (
        <p>
          端面接触 {s.geometry.area} mm² · {s.geometry.ok ? '名义实体关系符合预期' : '实体接触需复核'}
        </p>
      )}
    </>
  )
}
