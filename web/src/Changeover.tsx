import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, Download, Undo2 } from 'lucide-react'
import { api, type Exercise } from './practiceData'
import type { Selection } from './stationReview'
import {
  matches,
  distance,
  outcome,
  saveStudy,
  summary,
  type Conditions,
  type Result,
  type Trial,
} from './windowStudy'
import ShaftStage from './ShaftStage'
import ChangeScene, { type Part } from './ChangeScene'
import './changeover.css'

function Explanation({
  t,
  index,
  part,
  choose,
}: {
  t: Trial
  index: number
  part?: Part
  choose: (i: number) => void
}) {
  const { delta, diameter, axial, screen } = t.conditions
  const ray = t.rays[index]
  const cut = t.cut
  const reason: Record<Part, string> = {
    seat:
      '支承顶沿极限 Z ' + t.lipMax.toFixed(4) + '，低于测线 Z 63。换支承可以恢复轴高，无法增加轴径。',
    shaft: '轴心 X 0，Z ' + t.centerZ.toFixed(5) + '。按刚性正圆分析，端部、台阶和真实轴向位置未知。',
    base: '基座上表面 Z 30，锁定。支承安装面和两个通孔沿用原接口，紧固与重复装入精度待核。',
    carrier: '安装件随评审孔距选择，位于发射面背侧。换量程不代表安装和工具通道已复验。',
    neighbor: '邻件 H 在测量通道外。未核查新轴件从上方进出的连续路径。',
    head: '发射面 X 22，沿 −X 测量。量程试算不会平移头部或采纳量测方案。',
    screen: '假设挡片 X 18 至 19、Y 1.5 至 2.5、Z 62 至 64。P02 先碰到它，加大量程无效。',
  }
  return (
    <>
      <h2>{summary(t)}</h2>
      <p>
        {diameter === 20 ? (
          <>
            即使取最大轴径，外圆也至少距发射面 <b>{t.radialBound.toFixed(2)} mm</b>。原两点上限为 7 和 10
            mm，单换支承无解。
          </>
        ) : (
          <>按连续外圆，原布置名义距离 6.283 mm，P02 近端最紧。换小轴时的调整需在此复核。</>
        )}
      </p>
      {part && (
        <div className="sr-impact">
          <b>选中件对换型的影响</b>
          <p>{reason[part]}</p>
        </div>
      )}
      <div className="co-table">
        <div>
          <span>测线</span>
          <span>首点 / mm</span>
          <span>外圆距离极限</span>
          <span>{delta ? '试算' : '原'}余量</span>
        </div>
        {t.rays.map((r, i) => (
          <button key={r.code} aria-pressed={index === i} onClick={() => choose(i)}>
            <b>{r.code}</b>
            <span>
              {r.hit === 'unknown'
                ? '未定'
                : r.hit === 'screen'
                  ? '挡片 ' + r.length
                  : r.length?.toFixed(3)}
            </span>
            <span>{r.distance.map((n) => n.toFixed(3)).join('–')}</span>
            <span
              className={r.hit === 'shaft' && r.coverage.state === 'inside' ? 'sr-good' : 'sr-problem'}
            >
              {r.hit === 'shaft' ? outcome(r.coverage) : r.hit === 'screen' ? '被挡' : '待核'}
            </span>
          </button>
        ))}
      </div>
      <p className="co-note">
        {ray.code} · {index ? 'Q09' : 'Q08'} 从 ({ray.origin.join(', ')}) 沿 −X，原量程{' '}
        {ray.window.join('–')} mm。
        {ray.hit === 'shaft' ? (
          <>
            名义首点 X {ray.point![0].toFixed(4)}，原量程{outcome(ray.nominal!)} mm。支承净距{' '}
            {ray.seatGap.toFixed(3)} mm。
          </>
        ) : ray.hit === 'screen' ? (
          '挡片先于外圆，量程变化无法消除遮挡。'
        ) : (
          '缺轴向范围，无法认定击中外圆。'
        )}
        {(screen || axial === 'unknown') && ' 表中极限和余量仅按无遮挡的连续外圆推算。'}
      </p>
      <p className={cut.ok ? 'co-note' : 'sr-problem'}>
        轴心 Z {cut.zMin.toFixed(6)}–{cut.zMax.toFixed(6)}，{cut.ok ? '余' : '超出'}{' '}
        {(Math.abs(cut.margin) * 1000).toFixed(3)} μm。{!cut.ok && '量程无法消除轴高超限。'}
      </p>
      <h3>量测组需要确认什么</h3>
      <p>
        保留头和基座，优先问近端不变时能否扩远端。小轴两点各需增加{' '}
        {(diameter === 20 ? t : t.other).rays.map((r) => r.shiftBounds[0].toFixed(6)).join('、')} mm
        才到临界。按 0.001 mm 步距，共同试值为 {t.smallestExtension} mm。此时小轴余量不足 1
        μm，须另定误差预算。
      </p>
      <p>
        若只平移量程，Ø20 的临界下界约为 {t.shiftIntersection[0].toFixed(6)}，Ø32 上界约为{' '}
        {t.shiftIntersection[1].toFixed(6)} mm。两者无交集。若分批切换，须另核标定与防错。
      </p>
      <details>
        <summary>核对换型条件与未决项</summary>
        <p>
          给定按批停机换型，工件上方装入。交线高 {cut.height} mm，夹角 {cut.angle}°，半角 ±0.020°。直径
          ±0.10 mm，头部 X 偏移 ±{t.mount} mm。支承最高 Z {t.lipMax.toFixed(5)}，低于测线。
        </p>
        <p>
          检测截面 Y 0。沿用工位 A 的 Q08、Q09 作为比较条件，当前点的 Y 带为 {ray.band.join(' 至 ')}。P02
          在 Y 2。Ø20 是否采用两点及其归属须由量测组确认。
        </p>
        <p>
          真实轴长、挡肩、轴向限位、上料与换型空间待补。代理轴件中心 Y 0，长 72
          mm。仅验证公称通道与给定范围的距离，未校核光斑、转角、测量不确定度或制造可行性。
        </p>
        <p>
          M12 · {t.conditions.source.slice(0, 12)} · 支承 {t.step.slice(0, 12)} · 实体记录{' '}
          {t.geometry.slice(0, 12)}。旧装入回执只对原条件有效。
        </p>
      </details>
    </>
  )
}

function Adjust({ trial: t, run }: { trial: Trial; run: (v: Partial<Conditions>) => void }) {
  const { mode, delta } = t.conditions
  const [value, edit] = useState(String(delta || t.smallestExtension))
  const valid = /^(?:[0-6](?:\.\d{1,6})?|7(?:\.0{1,6})?)$/.test(value)
  return (
    <div className="sr-foot co-adjust">
      <div className="pr-row">
        <b>{delta ? '试算中 · ' + delta + ' mm' : '原量程 · 仅试算'}</b>
        <div className="pr-options" aria-label="比较方式">
          {(['extend', 'shift'] as const).map((m, i) => (
            <button key={m} aria-pressed={m === mode} onClick={() => run({ mode: m })}>
              {i ? '整体平移' : '只扩远端'}
            </button>
          ))}
        </div>
      </div>
      <p aria-live="polite">
        {t.conditions.screen || t.conditions.axial === 'unknown' ? '假设无遮挡连续外圆' : '外圆距离'} · Ø
        {t.cut.d} {t.inWindow ? '覆盖' : '未覆盖'}，Ø{t.other.cut.d}{' '}
        {t.other.inWindow ? '覆盖' : '未覆盖'}。{t.conditions.microns === 32 ? 'Ø32 轴高超限。' : ''}
        不含遮挡与精度。
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (valid) run({ delta: +value })
        }}
      >
        <label>
          沿 −X 增加{' '}
          <input
            aria-label="试算增量"
            value={value}
            inputMode="decimal"
            maxLength={10}
            onChange={(e) => edit(e.target.value.trim())}
          />{' '}
          mm
        </label>
        <button
          type="button"
          disabled={!delta && mode === 'extend'}
          onClick={() => run({ delta: 0, mode: 'extend' })}
        >
          <Undo2 size={14} />
          撤销
        </button>
        <button className="primary" disabled={!valid || +value === delta}>
          试算
        </button>
      </form>
      {!valid && (
        <p role="alert" className="sr-problem">
          填写 0 至 7 mm，最多六位小数。
        </p>
      )}
    </div>
  )
}

export default function Changeover({
  brand,
  data,
  initial,
  startShaft,
  back,
}: {
  brand: ReactNode
  data: Exercise
  startShaft: boolean
  initial: Selection
  back: () => void
}) {
  const [stage, showShaft] = useState(startShaft)
  const [result, set] = useState<Result>()
  const [error, warn] = useState('')
  const [pending, wait] = useState<Conditions>()
  const busy = !!pending
  const [part, pick] = useState<Part>()
  const [index, focus] = useState(0)
  const active = useRef<AbortController | null>(null)
  const answer = useRef<HTMLDivElement>(null)
  const t = result?.trial
  const c = t?.conditions
  function choose(i: number) {
    focus(i)
    pick(undefined)
    answer.current?.scrollTo(0, 0)
  }
  async function run(mod: Partial<Conditions> = {}) {
    const conditions: Conditions = {
      source: data.source,
      diameter: startShaft ? 32 : 20,
      axial: 'proxy72',
      screen: false,
      mode: 'extend',
      delta: 0,
      ...initial,
      ...c,
      ...mod,
    }
    active.current?.abort()
    const ctrl = new AbortController()
    active.current = ctrl
    wait(conditions)
    warn('')
    try {
      const value = await api<Result>('/changeover', ctrl.signal, conditions)
      if (ctrl.signal.aborted) return
      if (!matches(value, conditions)) throw Error('返回条件与当前试算不符。')
      set(value)
      choose(mod.screen ? 1 : index)
    } catch (e) {
      if (!ctrl.signal.aborted) warn(e instanceof Error ? e.message : '无法取得换型依据。')
    } finally {
      if (active.current === ctrl) wait(undefined)
    }
  }
  useEffect(() => {
    void run()
    return () => {
      active.current?.abort()
      active.current = null
    }
  }, [data.source])
  useEffect(() => {
    if (part) answer.current?.scrollTo(0, 0)
  }, [part])
  if (stage && result)
    return <ShaftStage brand={brand} data={data} result={result} back={() => showShaft(false)} />
  return (
    <div className="pr-shell sr-shell co-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>换型评审</b>
        <span className="pr-sub">M12 · 孔距 {initial.pitch} mm · 头与基座固定</span>
        <div className="pr-actions">
          <button
            className="sh-entry"
            disabled={!result || busy || !!error}
            onClick={() => showShaft(true)}
            aria-label="接手 STEP 轴"
          >
            <span>接手</span>STEP 轴
          </button>
          <button disabled={!result || busy || !!error} onClick={() => result && saveStudy(result)}>
            <Download size={16} />
            导出试算
          </button>
          <button onClick={back}>
            <ArrowLeft size={16} />
            返回整站
          </button>
        </div>
      </header>
      {error ? (
        <div className="launch">
          <p role="alert">{error} 未采用新结果。</p>
          <button className="secondary" onClick={() => run()}>
            重读上次条件
          </button>
        </div>
      ) : result && t && c ? (
        <div className="pr-body" aria-busy={busy} inert={busy}>
          {busy && (
            <div className="co-wait" role="status">
              正在复算，图中为上次结果
            </div>
          )}
          <ChangeScene
            data={data}
            result={result}
            index={index}
            choose={choose}
            part={part}
            pick={pick}
          />
          <aside className="sr-panel" aria-label="换型分析">
            <div className="sr-controls">
              <div className="pr-row">
                <div className="pr-options" aria-label="换型规格">
                  {([20, 32] as const).map((d) => (
                    <button key={d} aria-pressed={d === c.diameter} onClick={() => run({ diameter: d })}>
                      Ø{d}
                    </button>
                  ))}
                </div>
                <span>交线偏差</span>
                <div className="pr-options">
                  {([30, 32] as const).map((m) => (
                    <button key={m} aria-pressed={m === c.microns} onClick={() => run({ microns: m })}>
                      ±{m} μm
                    </button>
                  ))}
                </div>
              </div>
              <div className="pr-row">
                <label>
                  <input
                    type="checkbox"
                    checked={(pending ?? c).axial === 'proxy72'}
                    onChange={(e) => run({ axial: e.target.checked ? 'proxy72' : 'unknown' })}
                  />
                  假设轴长 72 mm
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={(pending ?? c).screen}
                    onChange={(e) => run({ screen: e.target.checked })}
                  />
                  加入试挡片
                </label>
              </div>
            </div>
            <div ref={answer} className="sr-answer" aria-live="polite">
              <Explanation t={t} index={index} part={part} choose={choose} />
            </div>
            <Adjust key={c.delta} trial={t} run={run} />
          </aside>
        </div>
      ) : (
        <div className="launch" role="status">
          核对换型支承与两束测线…
        </div>
      )}
    </div>
  )
}
