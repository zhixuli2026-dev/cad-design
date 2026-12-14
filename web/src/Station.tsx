import { useState } from 'react'
import type { ReactNode } from 'react'
import { ArrowLeft, CheckCircle2, CircleAlert, LockKeyhole, Ruler } from 'lucide-react'
import { baselineAngle, checkSection, chosenHeight, compareStation } from './section'
import type { Diameter } from './section'
import './station.css'

type Result = ReturnType<typeof checkSection>
const fmt = (n: number) => n.toFixed(6)
const limit01 = (n: number) => Math.max(0, Math.min(100, n))
const pos = (n: number) => limit01((n - 59.875) * 400) + '%'
const mark = (r: Result) =>
  r.uncertain
    ? '临界待复核'
    : (r.margin >= 0 ? '余量 ' : '超出 ') + (Math.abs(r.margin) * 1000).toFixed(3) + ' μm'

function Band({ r, onClick, active }: { r: Result; onClick: () => void; active: boolean }) {
  const initial = checkSection(r.d, baselineAngle, 0.03, chosenHeight[r.d])
  return (
    <button
      className={'band' + (active ? ' picked' : '') + (r.ok ? '' : ' fail')}
      onClick={onClick}
      aria-pressed={active}
    >
      <span className="band-heading">
        <b>Ø{r.d}</b> <span>交线高 {r.height.toFixed(2)} mm</span>
        <strong>
          {r.ok ? <CheckCircle2 size={16} /> : <CircleAlert size={16} />}
          {mark(r)}
        </strong>
      </span>
      <span className="track">
        <span className="allow" />
        <span
          className="interval baseline"
          style={{ left: pos(initial.zMin), right: 'calc(100% - ' + pos(initial.zMax) + ')' }}
        />
        <span
          className="interval"
          style={{ left: pos(r.zMin), right: 'calc(100% - ' + pos(r.zMax) + ')' }}
        />
      </span>
      <span className="band-endpoints">
        <span>{fmt(r.zMin)}</span>
        <span>{fmt(r.zMax)}</span>
      </span>
    </button>
  )
}

function Explanation({ data, locked }: { data: ReturnType<typeof compareStation>; locked: boolean }) {
  const failed = data.current.filter((s) => !s.ok)
  if (!failed.length)
    return <>两种轴件的现有支承都满足截面条件。保留共用 110° 内夹角，按规格更换支承座。</>
  if (data.current.some((s) => s.uncertain))
    return <>当前输入接近计算边界，请复核极值和网格精度后再判断。</>
  if (!data.alternative)
    return (
      <>
        {locked
          ? '四种备选角中没有满足两规格的共角方案。共角已锁定，暂不建议分角。'
          : '在给定角度、步距及偏差范围内，未找到覆盖两规格的组合。'}
        请与工艺部门复核装入偏差或可用步距。
      </>
    )
  return (
    <>
      {failed.map((s) => {
        const a = data.alternative?.find((row) => row?.d === s.d)
        return a ? (
          <span key={s.d}>
            Ø{s.d} 可试用 <b>{a.angle}°</b> 支承座，交线高 <b>{a.height.toFixed(2)} mm</b>，轴高最小余量{' '}
            {(a.margin * 1000).toFixed(3)} μm。
          </span>
        ) : null
      })}
      {!data.common.length ? '分角会增加换型防错要求，需确认工装接口。' : ''}
    </>
  )
}

export function Station({ brand }: { brand: ReactNode }) {
  const query = new URLSearchParams(location.search)
  const [microns, adjust] = useState(query.get('microns') === '32' ? 32 : 30)
  const [locked, setLocked] = useState(false)
  const [focus, select] = useState<Diameter>(query.get('shaft') === '20' ? 20 : 32)
  const deviation = microns / 1000
  const data = compareStation(deviation, locked)
  const cur = data.current.find((row) => row.d === focus)!
  const bad = data.current.filter((r) => !r.ok)
  return (
    <div className="study">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <a
          className="project-btn"
          href={'/' + (new URLSearchParams(location.search).has('cpu') ? '?cpu' : '') + location.hash}
        >
          <ArrowLeft size={16} />
          返回三维工作台
        </a>
        <a
          href={
            '?support=1' +
            (new URLSearchParams(location.search).has('cpu') ? '&cpu' : '') +
            location.hash
          }
        >
          三维换型支承座
        </a>
        <span className="readonly">
          <LockKeyhole size={14} />
          只读试算
        </span>
      </header>
      <div className="study-inner">
        <div className="study-heading">
          <div>
            <h1>两规格检测工位</h1>
            <p>装入偏差对轴高与接触位置的影响 · Y = 0 截面</p>
          </div>
          <button
            className="secondary"
            onClick={() => {
              adjust(30)
              setLocked(false)
              select(32)
            }}
          >
            还原初始条件
          </button>
        </div>
        <div className="study-layout">
          <section className="conditions">
            <h2>制造条件</h2>
            <div className="tune">
              <label htmlFor="deviation">交线装入偏差</label>
              <output htmlFor="deviation">±{deviation.toFixed(3)} mm</output>
            </div>
            <input
              type="range"
              id="deviation"
              min="0"
              max="50"
              step="1"
              value={microns}
              aria-valuetext={'正负 ' + microns + ' 微米'}
              onChange={(e) => adjust(Number(e.target.value))}
            />
            <div className="segmented">
              {[30, 32].map((v) => (
                <button
                  key={v}
                  className={microns === v ? 'active' : ''}
                  aria-pressed={microns === v}
                  onClick={() => adjust(v)}
                >
                  {v === 30 ? '原始' : '变更'} ±{(v / 1000).toFixed(3)}
                </button>
              ))}
            </div>
            <h3>两规格内夹角</h3>
            <div className="segmented">
              {[false, true].map((v) => (
                <button
                  key={String(v)}
                  className={locked === v ? 'active' : ''}
                  aria-pressed={locked === v}
                  onClick={() => setLocked(v)}
                >
                  {v ? '锁定共角' : '优先共角'}
                </button>
              ))}
            </div>
            <dl>
              <div>
                <dt>轴高目标</dt>
                <dd>60 ± 0.10 mm</dd>
              </div>
              <div>
                <dt>接触横距 |X|</dt>
                <dd>5.50 – 12.00 mm</dd>
              </div>
              <div>
                <dt>直径偏差</dt>
                <dd>±0.10 mm</dd>
              </div>
              <div>
                <dt>半角偏差</dt>
                <dd>±0.020°</dd>
              </div>
              <div>
                <dt>交线名义步距</dt>
                <dd>0.01 mm</dd>
              </div>
            </dl>
            <p className="assumptions">
              仅分析对称刚性支承和理想圆截面。未核实工件长度、夹持变形、检测头外形和装卸空间，不能据此放行。
            </p>
          </section>
          <section className="analysis">
            <div className="section-title">
              <h2>轴高范围</h2>
              <span>现行内夹角 110° · mm</span>
            </div>
            <div className="legend">
              <span>原始偏差</span>
              <span>本次试算</span>
              <span>允许范围</span>
            </div>
            <div className="graph">
              <div className="axis">
                <span>59.900</span>
                <span>60.000</span>
                <span>60.100</span>
              </div>
              {data.current.map((r) => (
                <Band key={r.d} r={r} active={r.d === focus} onClick={() => select(r.d)} />
              ))}
            </div>
            <div className={'judgment' + (bad.length ? ' warning' : '')} role="status">
              <strong>
                {bad.length
                  ? bad.map((r) => 'Ø' + r.d).join('、') + ' 需复核'
                  : '两种规格均满足截面条件'}
              </strong>
              <p>
                <Explanation data={data} locked={locked} />
              </p>
            </div>
            <div className="section-title">
              <h2>
                <Ruler size={17} /> Ø{focus} 支承座
              </h2>
              <span>选择上方规格查看明细</span>
            </div>
            <p>
              110° 交线高
              {cur.low <= cur.high
                ? '允许区间为 ' + fmt(cur.low) + ' 至 ' + fmt(cur.high) + ' mm'
                : '无连续解'}
              。{cur.low <= cur.high && !cur.grid ? '区间内没有 0.01 mm 网格点。' : ''}
            </p>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>内夹角</th>
                    <th>接触横距 (mm)</th>
                    <th>交线高 (mm)</th>
                    <th>截面判断</th>
                  </tr>
                </thead>
                <tbody>
                  {data.choices.map((o) => {
                    const s = o.pair.find((r) => r.d === focus)!
                    return (
                      <tr key={s.angle}>
                        <td>{s.angle}°</td>
                        <td>
                          {s.xMin.toFixed(4)} – {s.xMax.toFixed(4)}
                        </td>
                        <td>{s.ok ? s.height.toFixed(2) : '—'}</td>
                        <td className={s.ok ? 'passes' : ''}>{s.reason}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
            <details>
              <summary>查看计算依据和适用范围</summary>
              <p>
                源自工位演练任务与
                RULE-0006。轴高等于交线高加上半径除以半角正弦，接触横距等于半径乘以半角余弦。取可同时出现的极值组合，反求合格高度，再按
                0.01 mm 步距筛选。结果按未舍入值判断，临界值需另行复核。轨道显示 59.875 – 60.125
                mm，超出时以数值为准。
              </p>
            </details>
          </section>
        </div>
      </div>
    </div>
  )
}
