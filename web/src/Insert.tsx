import { useState, useEffect, useRef, type ReactNode } from 'react'
import { ArrowLeft, ArrowDownToLine, RotateCcw } from 'lucide-react'
import { api } from './practiceData'
import { recordURL, type Ref } from './recordStudy'
import { mm, span } from './batchStudy'
import { address } from './takeoverStudy'
import {
  type Data,
  type Shape,
  type Trial,
  type Save,
  type Item,
  type Result,
  locationFor,
  verify,
  match,
  validate,
} from './insertStudy'
import { InsertScene } from './InsertScene'
import { ExportHash, SourceBrief } from './ReceiptBrief'
import './insert.css'
const shell =
  'pr-shell sr-shell co-shell sh-shell wc-shell ba-shell rt-shell me-shell mt-shell mr-shell tk-shell ri-shell'
type Mode = 'old' | 'small' | 'new'
const query = new URLSearchParams(location.search)
const notice: Ref = { id: query.get('insert') ?? '', seal: query.get('stamp') ?? '' }
const ref = { ref: notice }
const received = query.get('received')
const endpoint = received ? '/receipts/' + encodeURIComponent(received) : '/inserts'
const back = received ? recordURL() + '&receive=' : null
function Inspection({ g }: { g: Shape }) {
  return (
    <section aria-label="实体复核" className="ri-check">
      <div className="ri-row">
        <h2>Ø32 · 120° 支承</h2>
        <b>{mm(g.height, 2)} mm</b>
      </div>
      <p>
        工件和上压杆沿 Z 同步{g.shiftZ < 0 ? '下降' : '升高'} {mm(Math.abs(g.shiftZ) * 1000, 3)}{' '}
        μm。小轴原件、止挡、测头和基座保留。
      </p>
      <dl>
        <dt>轴心极限</dt>
        <dd>{span(g.chain.heights)} mm</dd>
        <dt>最小余量</dt>
        <dd>{mm(g.chain.axisMargin * 1000, 4)} μm</dd>
        <dt>接触横距</dt>
        <dd>{span(g.chain.contacts)} mm</dd>
        <dt>定位</dt>
        <dd>
          {g.datum} · {g.land} · 外伸 {g.reach} mm
        </dd>
      </dl>
      {g.obstacle ? (
        <p className="ri-warning" role="alert">
          两端可过，中途碰撞。抬高 {mm(g.obstacle.first, 6)} mm 首次接触，继续 1 mm 后干涉{' '}
          {mm(g.obstacle.mid.volume, 5)} mm³。试验邻件未加入原项目。
        </p>
      ) : (
        <p className="ri-pass">
          安装与保持接触已复核。退出横移最小间隙 {g.trail.sweep[0].gap} mm，竖直段 {g.trail.sweep[1].gap}{' '}
          mm。
        </p>
      )}
      <details>
        <summary>安装、保持与装卸依据</summary>
        <p>
          装配位移 [{g.origin.join(', ')}] mm。安装面 {mm(g.mountArea, 3)} mm²，原两孔 Ø6.6 通孔，中心距
          46 mm。定位销极限剩余 {mm(g.locators.alternatives.relieved.reserve)} mm。
        </p>
        <p>
          压架抬高 {g.mount.lift} mm 水平送入，通道下界 {g.mount.lowerBound}{' '}
          mm。端面与上压杆接触。测线净空 {g.lines.map((v) => v.clearance).join(' / ')} mm。
        </p>
        <p>
          桥板完全移走，端杆退 {g.trail.release} mm，先沿轴向分离并抬高 {g.trail.raise} mm。退出至轴向{' '}
          {g.trail.draw} mm 后竖直抬高至 {g.trail.out}{' '}
          mm。覆盖两段包络，未验证起始脱座的连续运动、实际载荷和压痕。
        </p>
        {g.lines.map((l) => (
          <p key={l.code}>
            {l.code} 原测头余量 {mm(l.original)} mm，当前量程试算余量 {mm(l.trial)} mm。
          </p>
        ))}
        <p>工作位 24 个实体。仅支承定义、工件与上压杆位置发生变化。该次试改没有生产批准。</p>
      </details>
    </section>
  )
}
export default function Insert({ brand }: { brand: ReactNode }) {
  const [data, update] = useState<Data>(),
    [choice, select] = useState<Mode>('old')
  const [test, setTest] = useState<Result>(),
    [height, setHeight] = useState(41.52),
    [block, obstruct] = useState(false)
  const [allow, permit] = useState(false),
    [confirm, approve] = useState(false),
    [note, write] = useState('')
  const [busy, wait] = useState(''),
    [message, notify] = useState(''),
    [problem, warn] = useState('')
  const task = useRef<AbortController | null>(null),
    cmd = useRef<Save | null>(null),
    panel = useRef<HTMLDivElement>(null),
    stage = useRef<HTMLElement>(null)
  const p = data?.policy,
    saved = data?.record,
    latest = data?.latest
  const frozen = !!(
    p?.common ||
    data?.project.locked ||
    (latest && !match(saved?.ref ?? null, latest.ref))
  )
  const active = test ?? data?.preview,
    g = active?.report.geometry
  const busyNow = !!busy
  const locked = frozen || busyNow
  async function run(label: string, fn: (s: AbortSignal) => Promise<void>) {
    if (task.current) return
    const c = new AbortController()
    task.current = c
    wait(label)
    warn('')
    notify('')
    try {
      await fn(c.signal)
    } catch (err) {
      if (!c.signal.aborted) warn(err instanceof Error ? err.message : '无法核对工位，请重开。')
    } finally {
      if (task.current === c) {
        task.current = null
        wait('')
      }
    }
  }
  function clear() {
    setTest(undefined)
    cmd.current = null
    approve(false)
    write('')
    warn('')
    notify('')
    select(saved ? 'new' : 'old')
  }
  function open(id: string | null) {
    void run('核对委托、通知和保存的三维实体…', async (s) => {
      const d = await api<Data>(endpoint + '/open', s, { notice, identity: id })
      verify(d, notice, id)
      if (
        received &&
        (d.receipt?.workspace !== received ||
          !match(d.receipt.summary.notice, notice) ||
          d.receipt.summary.sha256 !== d.receipt.source.sha256 ||
          d.receipt.summary.series !== d.project.series)
      )
        throw Error('接收项目或来源不一致。')
      clear()
      update(d)
      setHeight(d.record?.form.trial.height ?? 41.52)
      obstruct(false)
      permit(false)
      select(d.record ? 'new' : 'old')
      history.replaceState(null, '', locationFor(ref, d.record?.ref.id))
      panel.current?.scrollTo({ top: 0 })
    })
  }
  useEffect(() => {
    open(query.get('edition'))
    return () => {
      task.current?.abort()
      task.current = null
    }
  }, [])
  function preview() {
    if (locked || !data || !allow) return
    const trial: Trial = {
      notice,
      base: saved?.ref ?? null,
      height,
      obstacle: block,
      authorization: 'allow-split',
    }
    clear()
    void run('生成新支承并复核装配与退出路径…', async (s) => {
      const result = await api<Result>(endpoint + '/preview', s, trial)
      validate(result, trial, data)
      setTest(result)
      select('new')
      write('复核大轴 120° 支承，交线高 ' + height + ' mm。保留小轴、安装面和原测头。')
      panel.current?.scrollTo({ top: 0 })
      if (window.innerWidth <= 820) stage.current?.scrollIntoView({ block: 'start' })
    })
  }
  function commit() {
    if (
      locked ||
      !test ||
      !data ||
      !confirm ||
      !allow ||
      !note.trim() ||
      test.report.geometry.issues.length ||
      block ||
      choice !== 'new'
    )
      return
    const form: Save = cmd.current ?? {
      trial: test.report.trial,
      expected: test.fingerprint,
      operation: crypto.randomUUID(),
      confirm: true,
      note: note.trim(),
    }
    cmd.current = form
    void run('重新生成 STEP，读回 24 个实体并核对版本…', async (s) => {
      const response = await api<{ record: Item; replayed: boolean }>(endpoint + '/save', s, form)
      const a = response.record
      if (
        a.form.operation !== form.operation ||
        a.ref.id !== form.operation ||
        a.revision !== (saved?.revision ?? 0) + 1 ||
        a.form.expected !== test.fingerprint ||
        !match(a.form.trial.base, form.trial.base) ||
        a.form.trial.height !== height ||
        !match(a.form.trial.notice, notice)
      )
        throw Error('版本与试改不一致，请重开。')
      clear()
      permit(false)
      select('new')
      update({ ...data, preview: test, record: a, latest: a, history: [a, ...data.history] })
      history.replaceState(null, '', locationFor(ref, a.ref.id))
      notify('已保存支承第 ' + a.revision + ' 版。原工位保留。')
      panel.current?.scrollTo({ top: 0 })
    })
  }
  function download(item: Item) {
    void run('读回并核对交接包…', async (s) => {
      const r = await fetch('/api/practice' + endpoint + '/handover', {
        method: 'POST',
        signal: s,
        headers: { 'Content-Type': 'application/json', 'X-Cad-Intent': 'local-workbench' },
        body: JSON.stringify(item.ref),
      })
      if (!r.ok) throw Error((await r.json()).detail || '交接包不可用。')
      const content = await r.blob()
      if (crypto.subtle) {
        const hash = await crypto.subtle.digest('SHA-256', await content.arrayBuffer())
        if (
          Array.from(new Uint8Array(hash), (v) => v.toString(16).padStart(2, '0')).join('') !==
          item.sha256
        )
          throw Error('改型包与该版摘要不符。')
      }
      const a = document.createElement('a')
      a.href = URL.createObjectURL(content)
      a.download = 'insert-' + item.revision + '.zip'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 30000)
    })
  }
  const header = (
    <header>
      {brand}
      <span className="divide brand-divider" />
      <b>支承改型</b>
      <span className="pr-sub">{data?.project.title}</span>
      <div className="pr-actions">
        <a href={back ?? address(recordURL(), p?.reference, undefined, p?.notice)}>
          <ArrowLeft size={16} />
          {received ? '接收目录' : '变更影响'}
        </a>
      </div>
    </header>
  )
  const status = (
    <>
      {(busy || message) && (
        <div className="ri-message" role="status">
          {busy || message}
        </div>
      )}
      {problem && (
        <div className="ri-warning" role="alert">
          {problem}{' '}
          <button className="ba-link" disabled={busyNow} onClick={() => open(null)}>
            重开最新版本
          </button>
        </div>
      )}
    </>
  )
  if (!data || !p)
    return (
      <div className={shell}>
        {header}
        <div className="mt-wait">{status}</div>
      </div>
    )
  const useNew = choice === 'new' && !!active
  const windows = p.angles.find((o) => o.angle === 110)!
  const name = test ? '候选' : saved ? '第 ' + saved.revision + ' 版' : ''
  const views = useNew ? active!.view : data.original[choice === 'small' ? '20' : '32']
  const label = useNew
    ? name + ' · 120° / ' + g!.height + ' mm'
    : choice === 'small'
      ? 'Ø20 保留 · 110° / 47.79 mm'
      : 'Ø32 原版 · 110° / 40.47 mm'
  return (
    <div className={shell}>
      {header}
      <div className="pr-body">
        <section className="wc-scene" ref={stage}>
          <div className="wc-switch" aria-label="对照装配">
            <button aria-pressed={choice === 'old'} onClick={() => select('old')}>
              Ø32 原版
            </button>
            {active && (
              <button aria-pressed={useNew} onClick={() => select('new')}>
                Ø32 {name}
              </button>
            )}
            <button aria-pressed={choice === 'small'} onClick={() => select('small')}>
              Ø20 保留
            </button>
          </div>
          <InsertScene
            key={choice + (active?.fingerprint ?? '')}
            views={views}
            g={useNew ? g : undefined}
            label={label}
          />
        </section>
        <aside className="wc-panel" aria-label="支承变更" aria-busy={busyNow}>
          <div className="wc-scroll" ref={panel}>
            <div className="ri-row">
              <b>
                {test
                  ? '试改 · 尚未保存'
                  : saved
                    ? '支承第 ' + saved.revision + ' 版'
                    : '工艺通知 · 只读'}
              </b>
              <span>Ø32 · ±32 μm</span>
            </div>
            <h1>
              {g
                ? g.obstacle
                  ? '退出中途干涉'
                  : test
                    ? '核对大轴候选'
                    : '已采用 ' + g.height + ' mm'
                : p.common
                  ? '共角锁定，无法改型'
                  : '大轴原支承超差'}
            </h1>
            {!g && (
              <>
                <p>{p.text}</p>
                <p className="ri-warning">
                  110° 的轴心最高 {mm(p.original.heights[1], 9)} mm，超出上限{' '}
                  {mm(-p.original.axisMargin * 1000, 4)} μm。交线允许 {span(windows.interval)} mm，0.01
                  mm 步距内没有可用高度。
                </p>
                <p>
                  小轴仍按 ±30 μm，保留 110°。
                  {p.common
                    ? '仅可查询影响。若要变更共角要求，须另行明确工艺条件。'
                    : '若允许单独改变大轴，120° 有两个可用高度。优先比较 41.52 mm。'}
                </p>
              </>
            )}
            {data.receipt && (
              <details className="rc-intake">
                <summary>接收依据 · 来件第 {data.receipt.summary.revision} 版</summary>
                <p>{data.receipt.summary.note}</p>
                <SourceBrief plan={data.receipt.summary} />
                <small>来件校验码 {data.receipt.summary.sha256}</small>
              </details>
            )}
            {data.receipt && test && saved && g && (
              <p className="ri-hint">
                本次从 {saved.form.trial.height} 调到 {g.height} mm。轴高余量由{' '}
                {mm(data.preview!.report.geometry.chain.axisMargin * 1000, 4)} 变为{' '}
                {mm(g.chain.axisMargin * 1000, 4)} μm。
              </p>
            )}
            {g && <Inspection g={g} />}
            <p className="ri-hint">
              原测头两批最小余量 {mm(p.fixedMargin, 4)} mm。量程仍需协调，不能据此判废。
            </p>
            {saved && !test && <p className="ri-saved">{saved.form.note}</p>}
            {saved && !test && <ExportHash key={saved.sha256} sha={saved.sha256} />}
            {frozen && !p.common && (
              <p className="ri-warning">
                已有新版本，当前只读。
                {latest && match(latest.form.trial.notice, notice) && (
                  <button className="ba-link" disabled={busyNow} onClick={() => open(null)}>
                    打开最新改型
                  </button>
                )}
              </p>
            )}
            {!frozen && (
              <fieldset disabled={busyNow}>
                {!test ? (
                  <>
                    <h2>改型边界</h2>
                    <label className="ri-checkline">
                      <input
                        type="checkbox"
                        checked={allow}
                        onChange={(e) => permit(e.target.checked)}
                      />
                      允许大轴单独使用 120°，不改小轴及公共接口
                    </label>
                    <div className="ri-row">
                      <span>交线高度 · mm</span>
                      <div className="ba-face">
                        {p.grid.map((h) => (
                          <button
                            key={h}
                            disabled={!allow}
                            aria-pressed={height === h}
                            onClick={() => setHeight(h)}
                          >
                            {h.toFixed(2)}
                          </button>
                        ))}
                      </div>
                    </div>
                    <label className="ri-checkline">
                      <input
                        type="checkbox"
                        disabled={!allow}
                        checked={block}
                        onChange={(e) => obstruct(e.target.checked)}
                      />
                      试放一件只影响退出中途的邻件
                    </label>
                  </>
                ) : (
                  !test.report.geometry.obstacle && (
                    <>
                      <label className="ri-note">
                        改型依据
                        <textarea
                          aria-label="改型依据"
                          rows={2}
                          maxLength={156}
                          value={note}
                          onChange={(e) => {
                            cmd.current = null
                            write(e.target.value)
                          }}
                        />
                      </label>
                      <label className="ri-checkline">
                        <input
                          type="checkbox"
                          checked={confirm}
                          onChange={(e) => approve(e.target.checked)}
                        />
                        已核对分角、安装接口、退出路径与测头限制
                      </label>
                      {choice !== 'new' && <small>请切回候选三维后再保存。</small>}
                    </>
                  )
                )}
              </fieldset>
            )}
            {!!data.history.length && (
              <details className="ri-history">
                <summary>改型记录 · 最近 {data.history.length} 版</summary>
                {data.history.map((item) => (
                  <button
                    key={item.ref.id}
                    className="tk-card"
                    aria-pressed={item.ref.id === saved?.ref.id}
                    disabled={busyNow || !!test}
                    onClick={() => open(item.ref.id)}
                  >
                    第 {item.revision} 版 · {item.form.trial.height} mm<small>{item.form.note}</small>
                  </button>
                ))}
              </details>
            )}
          </div>
          <footer>
            {status}
            {test ? (
              <>
                <button
                  onClick={() => {
                    clear()
                    obstruct(false)
                  }}
                  disabled={busyNow}
                >
                  <RotateCcw size={15} />
                  撤回试改
                </button>
                {!block && (
                  <button
                    className="primary"
                    onClick={commit}
                    disabled={locked || !confirm || !note.trim() || choice !== 'new'}
                  >
                    保存支承版本
                  </button>
                )}
              </>
            ) : (
              <>
                {saved && (
                  <button onClick={() => download(saved)} disabled={busyNow}>
                    <ArrowDownToLine size={15} />
                    下载工程包
                  </button>
                )}
                {!frozen && (
                  <button
                    className="primary"
                    onClick={preview}
                    disabled={!allow || locked || (!block && saved?.form.trial.height === height)}
                  >
                    重建大轴支承
                  </button>
                )}
                {p.common && <span>共角条件下不生成新实体</span>}
              </>
            )}
          </footer>
        </aside>
      </div>
    </div>
  )
}
