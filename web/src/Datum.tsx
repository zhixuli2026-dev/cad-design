import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { ArrowLeft, Check, LoaderCircle, Plus, RotateCcw, Trash2, Undo2 } from 'lucide-react'
import type { MeshData } from './model'
import { Assembly, Pick } from './DatumView'
import {
  flip,
  fmt,
  errors,
  impact,
  rule,
  selectable,
  changed,
  type Adoption,
  type Comparison,
  type Scan,
  type Proposal,
  type Position,
  type Rule,
  type Restore,
} from './datumData'
import './datum.css'

type Props = {
  brand: ReactNode
  url: string
  source: string
  base: MeshData
  scan: Scan
  seed: Position
  previous?: Restore
  lastPose?: Position
  file: string
  owner: string
  edition: string
  accepted?: Adoption
  back: () => void
  adopt: (result: Adoption) => void
}

function History({ scan, use }: { scan: Scan; use: (pairs: Rule[]) => void }) {
  const h = scan.history
  if (!h) return null
  const ok = h.options.length === 1
  return (
    <div className="dt-history">
      <h3>{impact[h.state]}</h3>
      {ok ? (
        <>
          <p>发现一组面对应。核对方向和偏置后再采用，旧的装卸结论已失效。</p>
          <button className="pr-link" onClick={() => use(h.options[0].pairs)}>
            载入对应基准
          </button>
        </>
      ) : (
        <p className="pr-warn">
          {h.options.length > 1
            ? '有 ' + h.options.length + ' 组可重合的方向，请按装配意图重新指定。'
            : '请重新选面，旧约束未继承。'}{' '}
          体积变化 {fmt(h.deltaVolume)} mm³。
        </p>
      )}
      <details>
        <summary>核对旧面和变化</summary>
        <p>原件 {h.previous.slice(0, 12)}。等面积只供筛选。位姿、装卸、固定件和测线均需重算。</p>
        {h.affected.map((f, i) => (
          <div key={i}>
            旧 P{f.part}　
            {ok
              ? '对应新 P' + h.options[0].pairs[i].part
              : f.sameArea.length
                ? '同面积有 P' + f.sameArea.join('、P')
                : '未找到同面积面'}
          </div>
        ))}
      </details>
    </div>
  )
}
function Results({ s }: { s: Proposal }) {
  const axis = s.dof.axis?.map(fmt).join(' / ')
  return (
    <>
      <div className="pr-row">
        <h2>
          {s.state === 'conflict' ? '基准冲突' : s.free ? '还剩 ' + s.free + ' 个自由度' : '位置已确定'}
        </h2>
        <small>仅试摆</small>
      </div>
      {s.issues.length > 0 ? (
        s.issues.map(({ reason, index }) => (
          <p key={index} className="pr-warn">
            {index >= 0 ? '第 ' + (index + 1) + ' 对 · ' : ''}
            {errors[reason]}
          </p>
        ))
      ) : (
        <p>
          {s.free === 6
            ? '在来件和基座上各选一张平面，添加第一对基准。'
            : s.free === 3
              ? '仍可沿面平移，并绕法向 (' + axis + ') 转动。再选不平行的面。'
              : s.free === 1
                ? '沿 (' + axis + ') 仍可滑动。再补一对限制此方向的面。'
                : '刚体 6 个自由度均已约束。请核对正反、单位及布置来源。'}
        </p>
      )}
      {s.rows.length > 0 && s.state !== 'conflict' && (
        <details>
          <summary>总装变换与回代</summary>
          <p>
            相对原输入 ΔXYZ {changed(s, s.selection.seed).slice(0, 3).join(' / ')}{' '}
            mm。以下矩阵按列向量变换，末列是平移。
          </p>
          <table className="rv-table">
            <tbody>
              {[0, 1, 2].map((i) => (
                <tr key={i}>
                  {s.matrix.slice(i * 4, i * 4 + 4).map((v, j) => (
                    <td key={j}>{fmt(v)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <p>
            最大平面距离残差 {Math.max(...s.rows.map((r) => Math.abs(r.residual)))} mm · 法向量差{' '}
            {Math.max(...s.rows.map((r) => r.normalError))}
          </p>
        </details>
      )}
    </>
  )
}

export default function Datum({
  brand,
  url,
  source,
  base,
  scan,
  seed,
  previous,
  lastPose,
  file,
  owner,
  edition,
  accepted,
  back,
  adopt,
}: Props) {
  const [part, setPart] = useState<number>()
  const [fixed, setFixed] = useState<number>()
  const [ruleText, writeRule] = useState('反向贴合')
  const [pairs, put] = useState<Rule[]>(accepted?.binding.pairs ?? [])
  const [editing, at] = useState<number>()
  const [result, show] = useState<Proposal>()
  const [message, warn] = useState('')
  const [error, fail] = useState('')
  const [pending, wait] = useState(true)
  const [prior, compare] = useState<Comparison>(false)
  const [agree, confirm] = useState(false)
  const [retry, refresh] = useState(0)
  const valid = useMemo(
    () => selectable(scan.mesh, scan.part) && selectable(base, scan.fixed),
    [base, scan]
  )
  const picked = scan.fixed.planes.find((f) => f.id === fixed)
  const current = scan.part.planes.find((f) => f.id === part)
  const origin = accepted?.binding.seed ?? seed
  const dirty =
    ruleText !== '反向贴合' || part !== undefined || fixed !== undefined || editing !== undefined
  const ready = valid && !pending && !error && result?.state === 'located' && !dirty && !prior
  useEffect(() => {
    const ctrl = new AbortController()
    const query = async () => {
      try {
        const res = await fetch(url + '/solve', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
          body: JSON.stringify({ source, basis: scan.basis, pairs, seed: origin }),
          signal: ctrl.signal,
        })
        const data = await res.json()
        if (ctrl.signal.aborted) return
        if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : '请核对面、方向和偏置')
        if (data.basis !== scan.basis) throw Error('基准已变化，请重选')
        show(data)
        fail('')
      } catch (err) {
        if (!ctrl.signal.aborted)
          fail(err instanceof Error && !(err instanceof SyntaxError) ? err.message : '未能取得试摆')
      } finally {
        if (!ctrl.signal.aborted) wait(false)
      }
    }
    void query()
    return () => ctrl.abort()
  }, [source, scan, origin, pairs, url, retry])
  function compose(value: string) {
    writeRule(value)
    confirm(false)
  }
  function reset() {
    setPart(undefined)
    setFixed(undefined)
    at(undefined)
    warn('')
    confirm(false)
    compose('反向贴合')
  }
  function change(values: Rule[]) {
    reset()
    show(undefined)
    wait(true)
    fail('')
    put(values)
    compare(false)
  }
  function add() {
    if (!current || !picked || !ruleText.trim()) return
    const value = { part: current.id, base: picked.id, rule: ruleText.trim() }
    change(editing == null ? [...pairs, value] : pairs.map((r, i) => (i === editing ? value : r)))
  }
  function select(i: number) {
    setPart(pairs[i].part)
    setFixed(pairs[i].base)
    compose(pairs[i].rule)
    at(i)
    confirm(false)
    warn('')
  }
  const match =
    /^(同向|反向)\s*(?:贴合|对齐|齐平|(?:偏置|偏移)\s*([+\-−]?[\d.]*)(?:\s*(?:毫米|mm))?)$/i.exec(
      ruleText.trim()
    )
  function adjust(value: string) {
    compose(rule(match?.[1] === '同向' ? '同向' : '反向', value))
  }
  function use() {
    if (!ready || !agree || !result) return
    adopt({
      binding: { ...result.selection, basis: scan.basis, solution: result.solution, confirmed: true },
      reference: previous?.reference,
      target: result.pose,
      matrix: result.matrix,
    })
  }
  return (
    <div className="pr-shell at-shell pf-shell lc-shell rv-shell sd-shell dt-shell">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>按基准定位</b>
        <span className="pr-sub">
          工位 R{seed.base} · {owner} {edition}
        </span>
        <div className="pr-actions">
          <button onClick={back}>
            <ArrowLeft size={15} />
            否决并返回
          </button>
        </div>
      </header>
      <div className="pr-body">
        <main className="dt-stage">
          <div className="dt-models">
            <Pick
              part
              mesh={scan.mesh}
              info={scan.part}
              warn={warn}
              value={part}
              set={(n) => {
                setPart(n)
                confirm(false)
              }}
            />
            <Pick
              mesh={base}
              info={scan.fixed}
              warn={warn}
              value={fixed}
              set={(n) => {
                setFixed(n)
                confirm(false)
              }}
            />
          </div>
          <Assembly
            base={base}
            scan={scan}
            seed={origin}
            proposal={result}
            prior={prior}
            previous={lastPose}
            show={(v) => {
              compare(v)
              confirm(false)
            }}
          />
          <div className="dt-caption">
            拖动旋转 · 滚轮缩放 · 按住 Shift 平移 · 箭头为面外法向 · 虚线为原输入
          </div>
        </main>
        <aside className="pr-panel" aria-label="装配基准">
          <div className="pr-scroll">
            <div aria-live="polite">
              {result ? (
                <Results s={result} />
              ) : pending ? (
                <span role="status">
                  <LoaderCircle size={16} className="spin" /> 正在求解
                </span>
              ) : null}
            </div>
            <History scan={scan} use={change} />
            <div className="dt-list">
              {pairs.map((p, i) => (
                <div
                  className={'dt-rule' + (result?.issues.some((k) => k.index === i) ? ' dt-fail' : '')}
                  key={i}
                >
                  <button
                    onClick={() => select(i)}
                    aria-label={'编辑第 ' + (i + 1) + ' 对'}
                    aria-pressed={editing === i}
                  >
                    <strong>
                      P{p.part} → B{p.base}
                    </strong>
                    <span>{p.rule}</span>
                    {result?.rows[i]?.role === 'redundant' && <small>重复</small>}
                  </button>
                  <button
                    title="删除约束"
                    aria-label={'删除第 ' + (i + 1) + ' 对'}
                    onClick={() => change(pairs.filter((_, j) => i !== j))}
                  >
                    <Trash2 size={15} />
                  </button>
                </div>
              ))}
            </div>
            <div className="pr-row">
              <h3>{editing != null ? '编辑第 ' + (editing + 1) + ' 对' : '添加基准'}</h3>
              <small>
                {part ? 'P' + part : '来件'} → {fixed ? 'B' + fixed : '基座'}
              </small>
            </div>
            {current && (
              <p className="dt-data">
                P{current.id} 局部面心　{current.center.map(fmt).join(' / ')}
              </p>
            )}
            {picked && (
              <p className="dt-data">
                B{picked.id} 总装面心　{picked.center.map(fmt).join(' / ')}
              </p>
            )}
            <label>
              定位要求
              <input
                type="text"
                aria-label="定位要求"
                maxLength={36}
                value={ruleText}
                onChange={(e) => compose(e.target.value)}
              />
            </label>
            <div className="dt-edit">
              <div className="pr-options">
                {(['反向', '同向'] as const).map((s) => (
                  <button
                    key={s}
                    aria-pressed={match?.[1] === s}
                    onClick={() => compose(rule(s, match?.[2] ?? '0'))}
                  >
                    {s}
                  </button>
                ))}
              </div>
              <button
                className="dt-flip"
                title="翻转法向要求"
                aria-label="翻转法向要求"
                onClick={() => compose(flip(ruleText))}
              >
                <RotateCcw size={15} />
              </button>
              <label>
                偏置 mm
                <input
                  aria-label="基准偏置 mm"
                  type="text"
                  inputMode="decimal"
                  maxLength={10}
                  value={match?.[2] ?? (match ? '0' : '')}
                  onChange={(e) => adjust(e.target.value)}
                  onFocus={(e) => e.target.select()}
                />
              </label>
            </div>
            <p>正值沿基座外法向，负值朝反侧。按无限平面定位，接触面积和装卸另核。</p>
            <div className="pr-row">
              <button
                className="secondary"
                disabled={
                  pending ||
                  !valid ||
                  !current ||
                  !picked ||
                  !ruleText.trim() ||
                  (pairs.length >= 6 && editing == null)
                }
                onClick={add}
              >
                <Plus size={15} />
                {editing == null ? '添加约束' : '应用修改'}
              </button>
              {dirty && (
                <button className="pr-link" onClick={reset}>
                  取消选面
                </button>
              )}
            </div>
            {pairs.length > 0 && (
              <button className="pr-link dt-reset" onClick={() => change([])}>
                <Undo2 size={14} /> 清空约束，回到原输入
              </button>
            )}
            <details>
              <summary>依据与限制</summary>
              <p className="dt-data">
                {file} · {scan.part.sha256.slice(0, 12)} · {owner} {edition}。基座{' '}
                {scan.fixed.sha256.slice(0, 12)}。
              </p>
              <p>
                未确定的方向沿用初始摆放并尽量少转动。完整约束仍需确认基准选择和现场方向。换件后重新核对，面号只在当前原件中有效。
              </p>
            </details>
          </div>
          <div className="pr-foot">
            {(message || error) && (
              <div role="alert" className="pr-warn">
                {message || error}
                {error && (
                  <button
                    className="pr-link"
                    onClick={() => {
                      wait(true)
                      refresh((v) => v + 1)
                    }}
                  >
                    重试
                  </button>
                )}
              </div>
            )}
            {ready ? (
              <label className="at-agree">
                <input type="checkbox" checked={agree} onChange={(e) => confirm(e.target.checked)} />
                确认当前基准、正反和偏置，仅将此位置送去核查装卸。
              </label>
            ) : (
              <small>
                {dirty
                  ? '当前选面尚未加入。可添加约束或取消选面。'
                  : prior
                    ? '切回试摆才能确认。'
                    : '补齐独立基准并消除冲突后才能确认。'}
              </small>
            )}
            <button className="primary" disabled={!ready || !agree} onClick={use}>
              <Check size={16} />
              采用试摆位置
            </button>
          </div>
        </aside>
      </div>
    </div>
  )
}
