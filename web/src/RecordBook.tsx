import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowLeft, ChevronRight, Plus, RefreshCw, Search, RotateCcw } from 'lucide-react'
import StationStart, { StartNote } from './StationStart'
import WorkpieceChange, { ChangeNote } from './WorkpieceChange'
import RetainerStage from './RetainerStage'
import { objects } from './RetainerScene'
import { terms, groups } from './fenceStudy'
import { api } from './practiceData'
import { label, reasons, titles, option } from './retainerStudy'
import {
  assertEdition,
  assertReopen,
  holdURL,
  recordURL,
  type Edition,
  type Item,
  type Opened,
  type Ref,
} from './recordStudy'
import { Impact } from './RecordControls'
import { ExportList, ExportPanel } from './ExportPanel'
import PartList from './PartList'
import DutyBook from './DutyBook'
import Batch from './Batch'
import Concept from './Concept'
import Insert from './Insert'
import { lazy, Suspense } from 'react'
import Takeover from './Takeover'
import { ReachPanel } from './ReachPanel'

const when = (iso: string) =>
  new Date(iso).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
const message = (e: unknown) => (e instanceof Error ? e.message : '未能取得记录，请重新查阅。')
type Page = { items: (Item | { unavailable: string })[]; more: boolean }

function Preview({
  item,
  visit,
  saved,
}: {
  item: Edition
  visit: (ref: Ref) => void
  saved: (entry: Edition) => void
}) {
  const r = item.report,
    v = item.view,
    q = r.request.parent.request,
    t = q.trial,
    s = r.request.setup
  const suggestion = option(r)
  const critical = r.checks.find((x) => x.id === r.critical)!
  const frame = r.path[v.index],
    cursor = v.reverse ? r.path.length - v.index : v.index + 1
  return (
    <>
      <div className="rs-heading">
        <h1>{item.title}</h1>
        <span>第 {item.revision} 版</span>
      </div>
      <p className="rs-meta">{when(item.created)} · 合成工位 M12 · 历史记录，尚未复核本次编辑条件</p>
      <p className="rs-number">
        方案 {item.series.slice(0, 8).toUpperCase()}
        {item.mode === 'fork' ? ' · 独立另存' : ''}
      </p>
      <PartList key={item.ref.id} origin={item} />
      <ExportPanel item={item} />
      <ReachPanel item={item} visit={visit} saved={saved} />
      <div className="rs-line">
        <strong className={r.issues.length ? 'rs-error' : 'rs-ok'}>
          {r.issues.length ? r.issues.map((k) => reasons[k]).join('，') : '当时可试装'}
        </strong>
        <p>
          {v.reverse ? '拆卸' : '装入'} {cursor} / {r.path.length}　{label(frame, v.reverse)}
          {v.picked ? ' · 选中' + objects[v.picked] : ''}
        </p>
        <p>
          {titles[critical.id]}余量 {+critical.slack.toFixed(4)} mm。
          {s.drive === 'separate' ? '依次' : '同时'}操作，套筒 Ø{s.diameter}，杆长 {s.length} mm。
        </p>
      </div>
      <dl>
        <dt>选择理由</dt>
        <dd>{item.reason}</dd>
        <dt>待确认</dt>
        <dd>{item.todo || '未另列事项'}。压紧力、抗滑和工件靠紧仍待验证。</dd>
        <dt>测量任务</dt>
        <dd>
          Ø{t.diameter} 工件的 {r.land} 段，{item.location.rays.join('、')} 同站。按 {r.datum}{' '}
          定位，原止挡外伸 {r.reach} mm。
        </dd>
        <dt>装配硬点</dt>
        <dd>
          基座底面 Z 20，立座孔距 {t.pitch} mm。A、B 分别位于 X −6 和 +6，Y {r.axes[0][1]} mm。轴中点 Y{' '}
          {item.location.midY} mm。
        </dd>
        <dt>试算假设</dt>
        <dd>
          台面退让 {s.setback}，下方净深 {s.drop}，行程 {s.advance} mm。夹口偏差 ±{s.spread}{' '}
          μm。每端无效段 {s.relief} mm。{s.thread ? '止挡副本拟攻丝' : '原通孔'}。
        </dd>
        <dt>复核重点</dt>
        <dd>
          {suggestion
            ? '系统建议复核后' + suggestion.label + '，需保留原定位条件。'
            : r.issues.length
              ? '先检查受阻条件和工位许可，再决定如何改动。'
              : critical.slack === 0
                ? '最小余量已用完，优先核实实际零件与工具偏差。'
                : '核对实物与试算条件后，再决定是否沿用。'}
        </dd>
      </dl>
      {item.start && <StartNote report={item.start.report} />}
      {item.change && <ChangeNote value={item.change.report} />}
      {item.base && (
        <section className="rs-prior">
          <button onClick={() => visit(item.base!)}>
            <ArrowLeft size={14} />
            {item.mode === 'fork' ? '查看另存来源' : '查看上一版'}
          </button>
          {item.delta && <Impact delta={item.delta} />}
        </section>
      )}
      <details>
        <summary>原始依据与复核范围</summary>
        <p>
          已存试算中，
          {r.limits.length
            ? '杆长允许 ' + r.limits.length.join(' 至 ') + ' mm'
            : '没有满足接合和退出条件的杆长'}
          。{r.limits.maxDiameter ? '套筒外径上限 ' + r.limits.maxDiameter + ' mm' : '没有可用套筒直径'}
          。各范围独立计算，换尺寸后需复算。
        </p>
        <p>
          轴向误差（μm）　{groups.map((k) => terms[k][0] + ' ' + q.budget[k]).join('，')}。换型假设{' '}
          {t.microns} μm。
        </p>
        <p>
          按原算例核对。工件、基座、支承、孔距和测量条件锁定。可继续修改固定件、操作次序与安装假设。下一步会重读原件，检查四个测量姿态、接合与工具余量。
        </p>
        <p>原生引擎 SolidCraft {item.dependencies.engine}。以下均为 SHA-256。</p>
        {Object.entries({
          ...item.dependencies.files,
          工位: t.source,
          工件基准: t.basis,
          端面: item.location.endKey,
          外圆: item.location.targetKey,
          定位报告: r.request.parent.expected,
          固定报告: item.fingerprint,
          保存记录: item.ref.seal,
        }).map(([k, v]) => (
          <div key={k}>
            {k}
            <code>{v}</code>
          </div>
        ))}
      </details>
    </>
  )
}

const Receive = lazy(() => import('./Receive'))

export default function RecordBook({ brand }: { brand: ReactNode }) {
  if (new URLSearchParams(location.search).has('receive'))
    return (
      <Suspense fallback={<p role="status">正在打开接收目录…</p>}>
        <Receive brand={brand} />
      </Suspense>
    )
  if (new URLSearchParams(location.search).has('insert')) return <Insert brand={brand} />
  if (new URLSearchParams(location.search).has('concept')) return <Concept brand={brand} />
  if (new URLSearchParams(location.search).has('takeover')) return <Takeover brand={brand} />
  if (new URLSearchParams(location.search).has('batches')) return <Batch brand={brand} />
  if (new URLSearchParams(location.search).has('duties')) return <DutyBook brand={brand} />
  return <Records brand={brand} />
}

function Records({ brand }: { brand: ReactNode }) {
  const [exportsOpen, changePage] = useState(false)
  const [starting, start] = useState(false)
  const [compare, review] = useState<Edition>()
  const [items, set] = useState<Page['items']>([])
  const [more, next] = useState(false),
    [fail, problem] = useState(''),
    [filter, search] = useState('')
  const [item, view] = useState<Edition>(),
    [opened, enter] = useState<Opened>()
  const [loading, wait] = useState(''),
    [error, warn] = useState(''),
    [listing, work] = useState(false)
  const active = useRef<AbortController | null>(null),
    list = useRef<AbortController | null>(null)
  const chosen = useRef<Ref | undefined>(undefined)
  const reader = useRef<HTMLDivElement>(null)
  async function visit(ref: Ref, auto = false) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    chosen.current = ref
    view(undefined)
    warn('')
    wait('读取历史记录…')
    try {
      if (!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(ref.id))
        throw Error('方案地址无效，请从列表选择。')
      const data = await api<Edition>('/records/' + ref.id, c.signal)
      if (c.signal.aborted) return
      assertEdition(data, ref.id)
      if (ref.seal && ref.seal !== data.ref.seal) throw Error('记录摘要已变，请刷新列表。')
      view(data)
      history.replaceState(null, '', recordURL(ref.id))
      reader.current?.scrollTo(0, 0)
      if (!auto && window.innerWidth <= 720) reader.current?.scrollIntoView({ block: 'start' })
    } catch (e) {
      if (!c.signal.aborted) warn(message(e))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  async function refresh(append = false, preferred?: Ref) {
    list.current?.abort()
    const c = new AbortController()
    list.current = c
    work(true)
    problem('')
    try {
      const last = append ? items.at(-1) : undefined
      const before = last && ('ref' in last ? last.ref.id : last.unavailable)
      const data = await api<Page>(
        before ? '/records?before=' + encodeURIComponent(before) : '/records',
        c.signal
      )
      if (c.signal.aborted) return
      set(append ? [...items, ...data.items] : data.items)
      next(data.more)
      if (!append) {
        const latest = data.items.find((x): x is Item => 'ref' in x)
        const target = preferred ?? chosen.current ?? latest?.ref
        if (target) void visit(target, true)
        else {
          view(undefined)
          warn('')
        }
      }
    } catch (e) {
      if (!c.signal.aborted) problem(message(e))
    } finally {
      if (!c.signal.aborted) work(false)
    }
  }
  useEffect(() => {
    const id = new URLSearchParams(location.search).get('records')
    void refresh(false, id ? { id, seal: '' } : undefined)
    return () => {
      active.current?.abort()
      list.current?.abort()
    }
  }, [])
  async function resume(e: Edition) {
    active.current?.abort()
    const c = new AbortController()
    active.current = c
    warn('')
    wait('重读 STEP，核对定位与装卸记录…')
    try {
      const v = await api<Opened>('/records/reopen', c.signal, e.ref)
      if (c.signal.aborted) return
      assertReopen(e, v)
      enter(v)
    } catch (err) {
      if (!c.signal.aborted) warn(message(err))
    } finally {
      if (!c.signal.aborted) wait('')
    }
  }
  if (starting)
    return (
      <StationStart
        brand={brand}
        close={(created) => {
          start(false)
          if (created) {
            search('')
            chosen.current = created.ref
            history.replaceState(null, '', recordURL(created.ref.id))
            void refresh(false, created.ref)
          }
        }}
      />
    )
  if (compare)
    return (
      <WorkpieceChange
        brand={brand}
        base={compare}
        close={(created) => {
          review(undefined)
          if (created) {
            chosen.current = created.ref
            void refresh(false, created.ref)
          }
        }}
      />
    )
  if (opened)
    return (
      <RetainerStage
        brand={brand}
        {...opened}
        opened={opened}
        back={() => {
          enter(undefined)
          void refresh(false, chosen.current)
        }}
        onRecord={(r) => {
          chosen.current = r.ref
          history.replaceState(null, '', recordURL(r.ref.id))
        }}
      />
    )
  const shown = items.filter(
    (i) =>
      'unavailable' in i ||
      [i.title, 'Ø' + i.diameter, i.land, i.datum, i.series.slice(0, 8)]
        .join(' ')
        .toLowerCase()
        .includes(filter.trim().toLowerCase())
  )
  return (
    <div className="pr-shell rs-book">
      <header>
        {brand}
        <span className="divide brand-divider" />
        <b>工位方案</b>
        <span className="pr-sub">M12 · 止挡固定</span>
        <div className="pr-actions">
          <a href={recordURL() + '&receive='}>接收工程包</a>
          <a href={recordURL() + '&concept='}>总体方案</a>
          <a href={recordURL() + '&batches='}>双规格评审</a>
          <button type="button" className="st-new" onClick={() => start(true)}>
            <Plus size={16} />从 STEP 新建
          </button>
          <a href={holdURL()}>样例新方案</a>
          <a href={location.search.includes('&cpu') ? '/?cpu' : '/'}>
            <ArrowLeft size={16} />
            返回工程
          </a>
        </div>
      </header>
      <div className="rs-pages">
        <aside aria-label="方案版本">
          <div className="ex-switch" role="group" aria-label="工位与出件">
            <button aria-pressed={!exportsOpen} onClick={() => changePage(false)}>
              已存版本
            </button>
            <button aria-pressed={exportsOpen} onClick={() => changePage(true)}>
              出件记录
            </button>
            <a className="du-tab" href={recordURL() + '&duties='}>
              测量分工
            </a>
          </div>
          {exportsOpen ? (
            <ExportList current={item?.ref.id} visit={(ref) => void visit(ref)} />
          ) : (
            <>
              <div className="rs-heading ex-caption">
                <a href={recordURL() + '&takeover='} className="wc-open">
                  接手双规格工位
                </a>
                <button aria-label="刷新方案" disabled={listing} onClick={() => void refresh()}>
                  <RefreshCw size={16} />
                </button>
              </div>
              <label className="rs-search">
                <Search size={16} />
                <input
                  type="search"
                  aria-label="查找已载入的方案"
                  placeholder="查名称、规格或端面"
                  value={filter}
                  onChange={(e) => search(e.target.value)}
                />
              </label>
              {fail && (
                <p role="alert" className="rs-error">
                  {fail}
                </p>
              )}
              {shown.map((i) =>
                'unavailable' in i ? (
                  <p key={i.unavailable} className="rs-error">
                    有一版记录未通过校验
                  </p>
                ) : (
                  <button
                    className="rs-choice"
                    key={i.ref.id}
                    aria-current={i.ref.id === item?.ref.id}
                    onClick={() => void visit(i.ref)}
                  >
                    <span>
                      <b>{i.title}</b>
                      <small>第 {i.revision} 版</small>
                    </span>
                    <span>
                      <small>
                        Ø{i.diameter} · {i.land} / {i.datum} · {when(i.created)}
                      </small>
                      <small className={i.issues.length ? 'rs-error' : 'rs-ok'}>
                        {i.issues.length ? '受阻' : '可试装'}
                      </small>
                    </span>
                    <span className="rs-number">
                      方案 {i.series.slice(0, 8).toUpperCase()}
                      {i.scope === 'hard' ? ' · 项目硬点' : i.scope === 'prefer' ? ' · 优先保留' : ''}
                    </span>
                  </button>
                )
              )}
              {listing ? (
                <p role="status">查找工位方案…</p>
              ) : !shown.length && !fail ? (
                <p>{items.length ? '已载入的版本里没有匹配项。' : '尚未保存工位方案。'}</p>
              ) : null}
              {more && (
                <button disabled={listing} className="rs-more" onClick={() => void refresh(true)}>
                  载入更早版本
                </button>
              )}
            </>
          )}
        </aside>
        <main>
          <div ref={reader} className="rs-reader">
            {item ? (
              <Preview
                key={item.ref.id}
                item={item}
                visit={(r) => void visit(r)}
                saved={(entry) => {
                  if (chosen.current?.id !== item.ref.id) return
                  chosen.current = entry.ref
                  history.replaceState(null, '', recordURL(entry.ref.id))
                  view(entry)
                  reader.current?.scrollTo(0, 0)
                  void refresh(false, entry.ref)
                }}
              />
            ) : loading || listing ? (
              <p role="status">{loading || '加载中…'}</p>
            ) : !error && !fail ? (
              <>
                <h1>第一版从工件开始</h1>
                <p>选择阶梯轴 STEP，说明图样要测的外圆。工作台会对比两端定位、测量余量和装卸空间。</p>
                <button className="primary st-start" onClick={() => start(true)}>
                  新建检测工位 <ChevronRight size={16} />
                </button>
                <a href={holdURL()}>
                  先试用样例 <ChevronRight size={15} />
                </a>
              </>
            ) : null}
          </div>
          {(item || error) && (
            <footer>
              {error ? (
                <p role="alert" className="rs-error">
                  {error}
                </p>
              ) : (
                <p role="status">{loading || '复核通过后可试改，已保存的版本不会被覆盖。'}</p>
              )}
              {item && (
                <button
                  className="wc-enter"
                  disabled={!!loading || listing}
                  onClick={() => review(item)}
                >
                  评估工件换版
                </button>
              )}
              {item && (
                <button
                  className="primary"
                  disabled={!!loading || listing}
                  onClick={() => void resume(item)}
                >
                  <RotateCcw size={16} />
                  {error ? '重新核实' : '复核并继续设计'}
                </button>
              )}
            </footer>
          )}
        </main>
      </div>
    </div>
  )
}
