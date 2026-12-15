import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ClipboardList, Download, RefreshCw, X, ArrowRight, ArrowUpRight } from 'lucide-react'
import { api } from './practiceData'
import { assertEdition, assertReopen, recordURL, scopes, type Opened, type Edition } from './recordStudy'
import { ExportPanel } from './ExportPanel'
import { phases } from './exportStudy'
import RetainerScene, { type Part } from './RetainerScene'
import {
  actions,
  archive,
  amount,
  bind,
  parts,
  plans,
  query,
  results,
  validate,
  follow,
  type Progress,
  type Side,
  type Origin,
  type Proof,
  type Key,
  type Station,
} from './partStudy'
import './partList.css'

const msg = (e: unknown) => (e instanceof Error ? e.message : '暂时无法核对，请重试。')
const names = { before: '原版', after: '本版' }
type When = keyof typeof names
const keys: When[] = ['before', 'after']
const state: Record<string, string> = {
  missing: '未出件',
  pending: '包已生成，待核对',
  verified: '已核对实包',
  source: '原件或依据不可用',
  unavailable: '包暂不可读',
  receipt: '凭据异常',
  invalid: '实包与设计不符',
  blocked: '设计受阻',
}
const digest = (v: string) => v.slice(0, 12)
const label = (side: Side) => state[side.state] ?? (side.job ? phases[side.job.phase] : '待复核')

function Pose({ x, part, pick }: { x: Side; part: Part; pick: (p: Part) => void }) {
  const [data, set] = useState<Opened>()
  const [error, warn] = useState('')
  const [attempt, retry] = useState(0)
  const [mode, change] = useState(1)
  const [step, jump] = useState<number>()
  useEffect(() => {
    const c = new AbortController()
    warn('')
    api<Opened>('/records/reopen', c.signal, x.ref)
      .then((o) => {
        if (c.signal.aborted) return
        bind(x, o.record)
        assertReopen(o.record, o)
        set(o)
      })
      .catch((e) => {
        if (!c.signal.aborted) warn(msg(e))
      })
    return () => c.abort()
  }, [x.ref.id, attempt])
  if (!data)
    return (
      <div className="pl-wait" role="status">
        {error || '正在按这一版的工件与设计重建总装…'}
        {error && <button onClick={() => retry((v) => v + 1)}>再读模型</button>}
      </div>
    )
  return (
    <RetainerScene
      data={data.data}
      result={data.result}
      parent={data.parent}
      design={data.design}
      mode={mode}
      change={change}
      index={step ?? data.record.report.path.length - 1}
      reverse={false}
      jump={jump}
      picked={part}
      pick={pick}
    />
  )
}

function Delivery({ x, when }: { x: Side; when: When }) {
  const [edition, set] = useState<Edition>()
  const [error, warn] = useState('')
  useEffect(() => {
    const c = new AbortController()
    api<Edition>('/records/' + x.ref.id, c.signal)
      .then((e) => {
        if (c.signal.aborted) return
        assertEdition(e, x.ref.id)
        bind(x, e)
        set(e)
      })
      .catch((e) => {
        if (!c.signal.aborted) warn(msg(e))
      })
    return () => c.abort()
  }, [x.ref.id])
  return (
    <section aria-label={names[when] + '交付'} className="pl-delivery">
      <div className="pl-between">
        <a href={recordURL(x.ref.id)} target="_blank" rel="noreferrer">
          {names[when]} · {x.land} · 第 {x.revision} 版 <ArrowUpRight size={14} />
        </a>
        <span>{label(x)}</span>
      </div>
      <p>
        工件 {digest(x.source)} · 工位 {x.series.slice(0, 8)}
      </p>
      {x.latest.revision > x.revision && (
        <p>
          已有第 {x.latest.revision} 版。此处只处理第 {x.revision} 版。
        </p>
      )}
      {error ? (
        <p role="alert">{error}</p>
      ) : edition ? (
        <ExportPanel item={edition} />
      ) : (
        <p>查阅本版出件记录…</p>
      )}
    </section>
  )
}

function Facts({ s, selected }: { s: Station; selected: Key }) {
  const v = s.lines.find((x) => x.part === selected)!
  return (
    <section className="pl-facts" aria-label="零件证据">
      <h3>
        {parts[selected]} · {v.same ? '实包对照' : '设计依据'}
      </h3>
      {v.same && (
        <div className="pl-diffs">
          {(['step', 'document', 'value', 'poses'] as const).map((k) => (
            <span key={k}>
              {{ step: 'STEP', document: '原生文档', value: '参数', poses: '安装位' }[k]}{' '}
              <b>{v.same![k] ? '相同' : '不同'}</b>
            </span>
          ))}
        </div>
      )}
      {keys.map((k) => {
        const x = s[k]
        if (!x) return <p key={k}>{names[k]} · 无对应工位</p>
        const m = x.evidence?.parts[selected]
        return (
          <div key={k} className="pl-fact">
            <b>
              {names[k]} · {x.land} · {x.datum} · 定位面 Y {x.datumY}
            </b>
            <p>
              轴中点 Y {x.location.midY} · 定位余量 {x.location.slack} mm
            </p>
            <p>
              外伸 {x.reach} · 杆长 {x.setup.length} · 套筒 Ø{x.setup.diameter} ·{' '}
              {x.setup.drive === 'separate' ? '分步' : '同时'}装卸
            </p>
            <p>两处轴线 XY　{x.axes.map((a) => '(' + a.join(', ') + ')').join('　')}</p>
            {x.control && (
              <p>
                {scopes[x.control.scope]} {x.control.reach} mm · {x.control.reason}
              </p>
            )}
            {m && (
              <>
                <p>
                  {m.parameter} {m.value} mm · 体积 {+m.volume.toFixed(3)} mm³
                </p>
                {m.poses.map((p, i) => (
                  <p key={i}>
                    总装 {selected === 'screw' ? 'AB'[i] : ''} XYZ ({p.translate.join(', ')}) · 绕 Z{' '}
                    {p.rotateZ}°
                  </p>
                ))}
                <p>
                  STEP {digest(m.step)} · 文档 {digest(m.document)}
                </p>
              </>
            )}
          </div>
        )
      })}
      {s.amendment && (
        <p>
          核准外伸 {s.amendment.before} → {s.amendment.after} mm · {s.amendment.reason}
        </p>
      )}
      <p>
        {selected === 'fence'
          ? '原挡块是成品止挡的前一道加工状态。视图标出对应的成品位置，不重复计件。'
          : selected === 'screw'
            ? '同一规格安装两处。查看杆长和两处安装位置，螺纹以名义圆柱表示。'
            : '比较加工后止挡。可否返修需核实实物余量、材料和热处理。'}
      </p>
    </section>
  )
}

function title(s: Station) {
  if (!s.after) return '暂缓这一项，原工位保留'
  if (!s.before) return '仅有本版，无法判断沿用'
  if (s.decision === 'new' || s.decision === 'fork') return '独立设计，单独核对投用范围'
  const [j, f] = s.lines
  if (j.result === 'changed' && f.result === 'same') return '止挡改变，螺钉不变'
  if (j.result === 'same' && f.result === 'changed') return '螺钉改变，止挡不变'
  if (j.result === 'same' && f.result === 'same') return '止挡和螺钉的模型与位置相同'
  if (j.result === 'blocked') return '设计条件受阻'
  if (j.result === 'unknown') return '先看设计，实物变化待核对'
  return '核对零件与安装位置'
}

function Meter({ value, stop }: { value?: Progress; stop: () => void }) {
  const steps = value?.steps ?? []
  const next = value && steps[value.count]
  function location(step: Progress['steps'][number], compact = false) {
    const s = value!.report.stations[step.index]
    if (compact && s.owner) return s.owner + ' · ' + names[step.when]
    return (s.owner ? '工位 ' + s.owner + ' · ' : '') + s.target + ' ' + names[step.when]
  }
  return (
    <section className="pl-running" aria-label="核对进度">
      <div className="pl-between">
        <b role="status">
          {!value
            ? '读取工位和出件状态…'
            : next
              ? (value.fresh ? '重算' : '核对') + ' · ' + location(next)
              : '确认版本未变化…'}
        </b>
        <button onClick={stop}>停止核对</button>
      </div>
      {steps.length > 0 && (
        <div className="pl-track">
          {steps.map((step, i) => {
            const active = step === next
            const caption = active
              ? '核对中'
              : !step.mode
                ? '待核对'
                : step.mode === 'retained'
                  ? '复用几何'
                  : step.mode === 'computed'
                    ? '已核对'
                    : (state[step.state!] ?? '待补')
            return (
              <div
                key={i}
                aria-current={active ? 'step' : undefined}
                data-step={step.mode || (active ? 'reading' : 'waiting')}
              >
                <span title={location(step)}>{location(step, true)}</span>
                <strong>{caption}</strong>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}

function overview(value: Progress) {
  const reused = value.steps.filter((x) => x.mode === 'retained').length
  const checked = value.steps.filter((x) => x.mode === 'computed').length
  const pending = value.steps.length - reused - checked
  const summary = []
  if (checked) summary.push(checked + ' 版重算几何')
  if (reused) summary.push(reused + ' 版复用几何')
  if (pending) summary.push(pending + ' 版待补')
  if (!value.report.stations.every((s) => s.before && s.after)) summary.push('缺少前后版对照')
  return summary.join(' · ')
}

function Sheet({ origin, close }: { origin: Origin; close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const pane = useRef<HTMLDivElement>(null)
  const active = useRef<AbortController | null>(null)
  const [receipt, show] = useState<Proof>()
  const [error, warn] = useState('')
  const [busy, wait] = useState('')
  const [index, choose] = useState(0)
  const [when, turn] = useState<When>('after')
  const [part, pick] = useState<Part>('jaw')
  const [selected, focus] = useState<Key>('jaw')
  const [stale, flag] = useState(false)
  const [live, update] = useState<Progress>()
  const [last, record] = useState<Progress>()
  const following = busy === 'check' || busy === 'fresh'
  const r = live?.report ?? receipt?.report,
    s = r?.stations[index]
  const visible = s?.[when] ? when : s?.before ? 'before' : 'after'
  const x = s?.[visible]
  function locate(p: Part) {
    pick(p)
    if (p === 'jaw') focus('jaw')
    if (['A', 'B', 'toolA', 'toolB'].includes(p)) focus('screw')
  }
  function select(i: number) {
    choose(i)
    turn('after')
    locate('jaw')
    pane.current?.scrollTo(0, 0)
  }
  function stop() {
    const controller = active.current
    if (!controller) return
    active.current = null
    controller.abort()
    update(undefined)
    record(undefined)
    flag(true)
    wait('')
    warn('已停止核对。可继续看模型，重新核对后再导出。')
  }
  async function run(mode: 'preview' | 'check' | 'fresh' | 'download') {
    if (active.current) return
    const c = new AbortController()
    active.current = c
    wait(mode === 'preview' ? '正在读取设计…' : mode === 'download' ? '核实清单与原始依据…' : mode)
    warn('')
    try {
      if (mode === 'download' && receipt) {
        const res = await fetch('/api/practice/parts/download', {
          method: 'POST',
          headers: { 'X-Cad-Intent': 'local-workbench', 'Content-Type': 'application/json' },
          signal: c.signal,
          body: JSON.stringify({ ...query(origin), expected: receipt.fingerprint }),
        })
        if (!res.ok) throw Error((await res.json()).detail || '未能取回清单')
        const { bytes, name } = await archive(receipt, res)
        if (c.signal.aborted) return
        const a = document.createElement('a')
        a.href = URL.createObjectURL(new Blob([bytes], { type: 'application/zip' }))
        a.download = name
        a.click()
        window.setTimeout(() => URL.revokeObjectURL(a.href), 60000)
        return
      }
      if (mode === 'check' || mode === 'fresh') {
        record(undefined)
        const checked = await follow(origin, c.signal, mode === 'fresh', (value) => {
          if (active.current !== c) return
          flag(false)
          update(value)
        })
        if (active.current !== c) return
        record(checked.progress)
        show(checked.receipt)
      } else {
        const row = await api<Proof>('/parts', c.signal, query(origin))
        if (active.current !== c) return
        validate(origin, row, false)
        show(row)
      }
      flag(false)
    } catch (e) {
      if (!c.signal.aborted) {
        warn(msg(e))
        flag(true)
      }
    } finally {
      if (active.current === c) {
        active.current = null
        update(undefined)
        wait('')
      }
    }
  }
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    void run('preview')
    return () => {
      active.current?.abort()
      active.current = null
      node.close()
    }
  }, [])
  const ready = r?.checked && !stale && !following
  return (
    <dialog
      ref={dialog}
      className="pl-sheet"
      aria-label="工装改动清单"
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <header className="pl-top">
        <ClipboardList size={21} />
        <h1>工装改动清单</h1>
        <span>
          {origin.title} · 第 {origin.revision} 版
        </span>
        <button onClick={close} aria-label="关闭清单">
          <X size={21} />
        </button>
      </header>
      {r && s ? (
        <div className="pl-layout">
          <div className="pl-scene">
            <div className="pl-view">
              {keys.map((k) => (
                <button key={k} aria-pressed={visible === k} disabled={!s[k]} onClick={() => turn(k)}>
                  {names[k]}
                  {s[k] ? ' · ' + s[k]!.land : ''}
                </button>
              ))}
            </div>
            {x ? (
              <Pose key={x.ref.id} x={x} part={part} pick={locate} />
            ) : (
              <div className="pl-wait">这一项没有已保存的工位模型。</div>
            )}
          </div>
          <aside className="pl-panel">
            <div className="pl-scroll" ref={pane}>
              {r.stations.length > 1 && (
                <div className="pl-tabs">
                  {r.stations.map((station, i) => (
                    <button key={i} aria-pressed={index === i} onClick={() => select(i)}>
                      {station.owner ? '工位 ' + station.owner : '待分配'} · {station.target}
                      <small>{actions[station.decision]}</small>
                    </button>
                  ))}
                </div>
              )}
              <p className="pl-context">{r.reason}</p>
              {r.comparison && (
                <p className="pl-context">
                  参考分工第 {r.comparison.basis.revision} 版 · 当时要求 {r.comparison.basis.minimum} mm
                  · 本次原位余量 {r.comparison.atCurrent} mm
                </p>
              )}
              {r.objective && (
                <p className="pl-context">
                  工位 {r.objective.owner} 定位余量 ≥ {r.objective.minimum} mm · {r.objective.protected}{' '}
                  保持原挡
                </p>
              )}
              <h2>{stale ? '依据需刷新' : title(s)}</h2>
              <p className="pl-context">
                {stale
                  ? '以下为上次结果。'
                  : following
                    ? '逐版读取文件，整单核对结束后才能导出。'
                    : !r.checked
                      ? '先按已存设计列出预计改动。'
                      : r.complete
                        ? '已逐版核对原件、原生参数和 STEP。'
                        : '部分资料待补，见下方交付记录。'}{' '}
                数量按本项布置。
              </p>
              {ready && last && <p className="pl-summary">{overview(last)}</p>}
              <section className="pl-table" aria-label="逐件对照">
                <div>
                  <span>项目 · mm</span>
                  <span>原版</span>
                  <span>本版</span>
                  <span>设计 / 实包</span>
                </div>
                {s.lines.map((line) => (
                  <button
                    key={line.part}
                    aria-pressed={selected === line.part}
                    onClick={() => {
                      focus(line.part)
                      pick(line.part === 'screw' ? 'A' : 'jaw')
                    }}
                  >
                    <span>
                      {parts[line.part]}
                      {line.quantity ? ' × ' + line.quantity : ''}
                      <small>
                        {line.part === 'screw' ? '杆长' : line.part === 'jaw' ? '外伸' : '加工阶段'}
                      </small>
                    </span>
                    <span>{s.before ? amount(s.before, line.part) : '—'}</span>
                    <span>{s.after ? amount(s.after, line.part) : '—'}</span>
                    <span>
                      {plans[line.plan]}
                      <small>{stale ? '待刷新' : results[line.result]}</small>
                    </span>
                  </button>
                ))}
              </section>
              <p className="pl-context">原挡块不另计。实物余量与返修工艺待核实。</p>
              {selected === 'screw' && (
                <div className="pl-pick">
                  {(['A', 'B'] as const).map((p) => (
                    <button key={p} onClick={() => pick(p)} aria-pressed={part === p}>
                      螺钉 {p}
                    </button>
                  ))}
                </div>
              )}
              <Facts s={s} selected={selected} />
              <h3>按版补齐交付</h3>
              <p className="pl-context">原文件生成后，再次核对清单。清单不批准加工或采购。</p>
              {keys.map((k) => s[k] && <Delivery key={s[k]!.ref.id} x={s[k]!} when={k} />)}
              {r.previous && r.query.kind === 'duties' && (
                <a
                  className="pl-prev"
                  href={recordURL() + '&duties=' + r.previous.id}
                  target="_blank"
                  rel="noreferrer"
                >
                  查看原分工第 {r.previous.revision} 版 <ArrowRight size={15} />
                </a>
              )}
            </div>
            <footer>
              {error && <p role="alert">{error}</p>}
              {following ? (
                <Meter value={live} stop={stop} />
              ) : (
                <>
                  {busy && <p role="status">{busy}</p>}
                  <div className="pl-actions">
                    <button
                      className="pl-fresh"
                      disabled={!!busy}
                      title="重新识别来件、重算每版几何"
                      onClick={() => run('fresh')}
                    >
                      从头核对
                    </button>
                    <button
                      disabled={!!busy}
                      onClick={() => run('check')}
                      className={ready ? '' : 'primary'}
                    >
                      <RefreshCw size={16} />
                      {r.checked ? '重新核对' : '核对交付文件'}
                    </button>
                    {ready && (
                      <button className="primary" disabled={!!busy} onClick={() => run('download')}>
                        <Download size={16} />
                        {r.complete ? '导出清单' : '导出待补清单'}
                      </button>
                    )}
                  </div>
                </>
              )}
            </footer>
          </aside>
        </div>
      ) : (
        <div className="pl-wait" role="status">
          {busy || error}
          {!busy && <button onClick={() => run('preview')}>重新读取</button>}
        </div>
      )}
    </dialog>
  )
}

export default function PartList({ origin }: { origin: Origin }) {
  const [open, toggle] = useState(false)
  return (
    <>
      <button className="pl-enter" onClick={() => toggle(true)}>
        <ClipboardList size={16} />
        工装改动清单
      </button>
      {open && createPortal(<Sheet origin={origin} close={() => toggle(false)} />, document.body)}
    </>
  )
}
