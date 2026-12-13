import { useState } from 'react'
import type { RefObject } from 'react'
import { Ruler } from 'lucide-react'
import type { MeshData } from './model'
import type { Route } from './RoutePanel'
import './axial.css'

type Key = 'edge' | 'travel' | 'locate' | 'length'
type Datum = 'center' | 'end'
type Source = 'sample' | 'manual' | 'project'
export type Term = {
  key: Key
  gain: number
  low: number
  high: number
  source: Source
  owner?: string
  reference?: string
}
export type Input = { datum: Datum; direction: '+Y'; links: Term[] }
type Draft = Omit<Term, 'low' | 'high'> & { low: string; high: string }
export type AxialPose = { endY: number; foldY: number; gap: number; length: number }
export type Axial = {
  inputs: Input
  basis: string
  target: number
  offset: number
  budget: number
  remaining: number
  nominal: AxialPose
  worst?: AxialPose
  minimum?: number
  maximum?: number
  status: 'unknown' | 'pass' | 'short' | 'contact' | 'interference'
  ok: boolean
  missing: Key[]
  contributions: { key: Key; owner: string; min: number; max: number; atMin: number }[]
  options?: { offset: number | null; addedTravel: number | null; locateHigh: number | null }
}
export type AxialTrial = { base: number; proof: string; result: Axial }
export type Examples = Record<Datum, Input>
export const blank: Input = { datum: 'center', direction: '+Y', links: [] }
const titles = { edge: '折边位置', travel: '让位行程', locate: '轴向定位', length: '轴件全长' }
const owners = { edge: '量测组', travel: '控制组', locate: '机械组', length: '来料图纸' }
const verdict = {
  unknown: '条件待补',
  pass: '轴向达标',
  short: '间隙不足',
  contact: '端面接触',
  interference: '轴向重叠',
}
const fmt = (v: number) => Number(v.toFixed(4))
const signed = (v: number) => (v > 0 ? '+' : '') + fmt(v)
const edit = (ex: Examples, d: Input): Draft[] =>
  ex[d.datum].links.map(({ key, gain }) => {
    const saved = d.links.find((t) => t.key === key)
    return {
      key,
      gain,
      low: saved ? String(saved.low) : '',
      high: saved ? String(saved.high) : '',
      source: saved?.source ?? 'manual',
      owner: saved?.owner,
      reference: saved?.reference,
    }
  })

export function adjustFold(mesh: MeshData, y: number): MeshData {
  if (y === 28) return mesh
  // Only the four vertices of H01 B's rectangular return face are at Y=28.
  const shift = (coords: number[]) => coords.map((v, i) => (i % 3 === 1 && v === 28 ? y : v))
  return {
    faces: mesh.faces.map((f) => ({ ...f, positions: shift(f.positions) })),
    edges: mesh.edges.map((e) => e.map(shift)),
  }
}

export function AxialPanel({
  form,
  examples,
  route,
  initial,
  report,
  preview,
  retired,
  extreme,
  dirty,
  setExtreme,
  change,
  check,
  tryMove,
  openRoute,
  busy,
}: {
  form: RefObject<HTMLFormElement | null>
  examples: Examples
  route: Route | null
  initial: Input
  report?: Axial | null
  preview: boolean
  retired: boolean
  extreme: boolean
  dirty: boolean
  setExtreme: (v: boolean) => void
  change: () => void
  check: (input: Input) => void
  tryMove: (offset: number) => void
  openRoute: () => void
  busy: boolean
}) {
  const [mode, setMode] = useState(initial.datum)
  const [rows, setRows] = useState(() => edit(examples, initial))
  const [error, setError] = useState('')
  function replace(d: Input) {
    setMode(d.datum)
    setRows(edit(examples, d))
    setError('')
    change()
  }
  function update(key: Key, field: 'low' | 'high', v: string) {
    setRows(
      rows.map((r) =>
        r.key === key
          ? { ...r, [field]: v, source: 'manual', owner: undefined, reference: undefined }
          : r
      )
    )
    setError('')
    change()
  }
  function submit() {
    const links: Term[] = []
    for (const row of rows) {
      if (row.low === '' && row.high === '') continue
      const low = Number(row.low),
        high = Number(row.high)
      if (row.low === '' || row.high === '') {
        setError(titles[row.key] + '需成对输入上下偏差，未知时将两栏留空。')
        return
      }
      if (
        low > high ||
        [low, high].some((v) => !Number.isFinite(v) || Math.abs(v) > 2 || Number(v.toFixed(3)) !== v)
      ) {
        setError(titles[row.key] + '的下偏差须不大于上偏差，限 ±2 mm，最多三位小数。')
        return
      }
      links.push({ ...row, low, high })
    }
    setError('')
    check({ datum: mode, direction: '+Y', links })
  }
  if (!route)
    return (
      <section>
        <h3>
          <Ruler size={16} />
          轴端与折边
        </h3>
        <p>先采用检测头 B 和一条 Ø32 绕让路径，才能确定轴端位置与目标净空。</p>
        <button className="secondary" disabled={busy} onClick={openRoute}>
          前往取轴路径
        </button>
        {retired && <p className="out">路径依据已变，原尺寸链结论已停用。</p>}
      </section>
    )
  const suggestion = report?.options
  return (
    <>
      <section className="ax-result">
        <h3>
          <Ruler size={16} />
          轴端 → 折边 <small>总装 +Y · mm</small>
        </h3>
        <div className="seat-switch" aria-label="尺寸链对照">
          <button aria-pressed={!extreme} onClick={() => setExtreme(false)}>
            公称态
          </button>
          <button aria-pressed={extreme} disabled={!report?.worst} onClick={() => setExtreme(true)}>
            最不利态
          </button>
        </div>
        {report ? (
          <div className="ax-summary">
            <div>
              <strong className={report.ok ? 'route-pass' : report.status === 'unknown' ? '' : 'out'}>
                {verdict[report.status]}
              </strong>
              <span>
                {preview ? '只查结果' : '已采用'} · 目标 ≥ {report.target}
              </span>
            </div>
            {report.worst ? (
              <p>
                极限间隙 {fmt(report.minimum!)} 至 {fmt(report.maximum!)} mm，
                {report.remaining < 0
                  ? '尚缺 ' + fmt(-report.remaining)
                  : '余量 ' + fmt(report.remaining)}{' '}
                mm。
              </p>
            ) : (
              <p>
                剩余可分配 {fmt(report.remaining)} mm。待补
                {report.missing.map((k) => titles[k]).join('、')}。
              </p>
            )}
          </div>
        ) : (
          <p>
            公称间隙 {fmt(route.suggestion.edge + route.offset - route.suggestion.half)} mm，目标 ≥{' '}
            {route.clearance} mm。
            {dirty
              ? '输入已改，请重新只查。'
              : retired
                ? '旧结论已停用，先复核原输入。'
                : '留空表示未知。'}
          </p>
        )}
        {suggestion && (
          <div className="ax-options">
            <div className="route-buttons">
              {suggestion.offset != null ? (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => tryMove(suggestion.offset!)}
                >
                  试查让位 {suggestion.offset} mm
                </button>
              ) : (
                <span>超出行程上限</span>
              )}
              {suggestion.locateHigh != null ? (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() => update('locate', 'high', String(suggestion.locateHigh))}
                >
                  试填定位上限
                </button>
              ) : (
                <span>仅收紧上限无解</span>
              )}
            </div>
            <p>
              {suggestion.offset != null ? '改路径单程增加 ' + suggestion.addedTravel + ' mm。' : ''}
              {suggestion.locateHigh != null
                ? '定位上限 ' + signed(suggestion.locateHigh) + ' mm 需机械组确认。'
                : ''}
            </p>
          </div>
        )}
      </section>
      <section className="ax-form">
        <form
          ref={form}
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
          noValidate
        >
          <div className="seat-row">
            <label htmlFor="ax-datum">定位基准</label>
            <select
              id="ax-datum"
              disabled={busy}
              value={mode}
              onChange={(e) => {
                const datum = e.target.value as Datum
                setMode(datum)
                setRows(
                  edit(examples, { ...blank, datum }).map((r) =>
                    r.key === 'edge' || r.key === 'travel' ? rows.find((x) => x.key === r.key)! : r
                  )
                )
                setError('')
                change()
              }}
            >
              <option value="center">轴向中心</option>
              <option value="end">+Y 端面</option>
            </select>
          </div>
          <div className="ax-grid ax-labels">
            <span>环与来源</span>
            <span>下偏差</span>
            <span>上偏差</span>
            <span>贡献</span>
          </div>
          {rows.map((r) => {
            const term = report?.contributions.find((t) => t.key === r.key)
            return (
              <div key={r.key} className="ax-grid">
                <div>
                  <b>{titles[r.key]}</b>
                  <small>
                    {r.owner ?? owners[r.key]} ·{' '}
                    {r.low === '' && r.high === ''
                      ? '缺'
                      : r.source === 'sample'
                        ? '例'
                        : r.source === 'project'
                          ? r.reference
                          : '手改'}
                  </small>
                </div>
                {(['low', 'high'] as const).map((k) => (
                  <input
                    key={k}
                    aria-label={titles[r.key] + (k === 'low' ? '下偏差' : '上偏差')}
                    type="number"
                    step="0.001"
                    min="-2"
                    max="2"
                    disabled={busy}
                    placeholder="未知"
                    value={r[k]}
                    onChange={(e) => update(r.key, k, e.target.value)}
                  />
                ))}
                <span title={term ? '最不利偏差 ' + signed(term.atMin) + ' × ' + r.gain : '未复核'}>
                  {term ? signed(term.min) : '—'}
                </span>
              </div>
            )
          })}
          {error && (
            <p role="alert" className="out">
              {error}
            </p>
          )}
          <div className="route-buttons">
            <button className="secondary" type="submit" disabled={busy}>
              只查尺寸链
            </button>
            <button
              className="secondary"
              type="button"
              disabled={busy}
              onClick={() => {
                replace(examples[mode])
                check(examples[mode])
              }}
            >
              载入演练值
            </button>
          </div>
          <p>
            间隙 = 公称值 + 折边偏差 + 让位偏差 − 定位偏差
            {mode === 'center' ? ' − 全长偏差 / 2' : '。端面定位不再计入全长'}。
          </p>
        </form>
      </section>

      <section className="ax-notes">
        <details>
          <summary>方向、来源与范围</summary>
          <p>
            折边和定位沿总装 +Y 偏移为正。让位沿 −Y
            多退为正。全长为正表示变长。贡献列取使间隙最小的一端。例为演练输入，手改未获部门确认。
          </p>
          <p>
            只核轴心上提到 Z=92 mm
            时的轴向条件。固定安装硬点。端面定位用公称长度显示远端。未检查抓具、偏斜与完整三维公差。
          </p>
          <button
            className="head-file"
            disabled={busy}
            onClick={() => replace({ ...blank, datum: mode })}
          >
            清空试算输入
          </button>
          {report && <p className="head-hash">依据 {report.basis}</p>}
        </details>
      </section>
    </>
  )
}
