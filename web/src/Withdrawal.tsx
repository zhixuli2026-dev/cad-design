import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowLeft,
  CircleAlert,
  CornerRightUp,
  LoaderCircle,
  LockKeyhole,
  RefreshCw,
} from 'lucide-react'
import { request, ServiceError, version } from './model'
import type { Relation, Selection, State, Withdrawal as Study } from './model'
import { Viewport, Tool } from './Viewport'
import './withdrawal.css'

type Review = { state: State; study: Study }
const labels: Record<Relation['status'], string> = {
  interference: '干涉',
  contact: '接触',
  separate: '分离',
}
const display = (r: Relation) =>
  r.status === 'interference'
    ? '交叠 ' + r.volume.toFixed(2) + ' mm³'
    : r.status === 'contact'
      ? '接触 · 间隙 0 mm'
      : '间隙 ' + r.gap.toFixed(2) + ' mm'
const back = new URLSearchParams(location.search).has('cpu') ? '/?cpu#pair' : '/#pair'
const returnLink = (
  <a className="project-btn" href={back}>
    <ArrowLeft size={16} />
    返回双支架装配
  </a>
)

function Positions({
  review,
  brand,
  refresh,
}: {
  review: Review
  brand: ReactNode
  refresh: () => void
}) {
  const { state } = review
  const [pin, setPin] = useState(false)
  const study = useMemo(
    () =>
      pin
        ? {
            ...review.study.pin,
            samples: review.study.samples.map((p) => ({ ...p, obstacle: p.pin })),
          }
        : review.study,
    [pin, review]
  )
  const [selection, choose] = useState<Selection>({ slot: 'right', face: 'part' })
  const [cpu, setCpu] = useState(false)
  const [index, setIndex] = useState(0)
  const position = study.samples[index]
  const obstacle = position.obstacle
  const clash = study.samples.findIndex((p) => p.obstacle.status === 'interference')
  const block = useMemo(
    () => ({
      low: study.low,
      high: study.high,
      pin,
      travel: position.travel,
      interference: obstacle.status === 'interference',
    }),
    [position, study, obstacle, pin]
  )
  return (
    <div className="shell path-study">
      <header>
        {brand}
        <span className="divide brand-divider" />
        {returnLink}
        <span className="version">{version(state.revision)}</span>
        <div className="header-actions">
          <span className="readonly">
            <LockKeyhole size={14} />
            只读校核
          </span>
          <Tool title="重新读取并校核" onClick={refresh}>
            <RefreshCw />
          </Tool>
        </div>
      </header>
      <main>
        <section className="workspace" aria-label="拆出路径三维视图">
          <Viewport
            parts={state.instances}
            selection={selection}
            onSelect={choose}
            onCpu={setCpu}
            focusTick={0}
            isPreview={false}
            fixture={block}
          />
          <div className="positions" role="group" aria-label="已计算位置">
            {study.samples.map((p, i) => (
              <button
                key={p.travel}
                className={p.obstacle.status}
                aria-pressed={i === index}
                onClick={() => setIndex(i)}
              >
                <i />
                {p.travel} mm
              </button>
            ))}
          </div>
        </section>
        <aside className="path-panel">
          <div className="heading">
            <CornerRightUp size={18} />
            <h2>右支架拆出检查</h2>
          </div>
          <div className="inspector-scroll">
            <div className="ins-group">
              <div className="subheading">沿装配 −Z 拆出 {position.travel} mm</div>
              <div className="segmented">
                {[false, true].map((v) => (
                  <button
                    key={String(v)}
                    aria-pressed={v === pin}
                    className={v === pin ? 'active' : ''}
                    onClick={() => {
                      setPin(v)
                      setIndex(0)
                    }}
                  >
                    {v ? '孔内圆销' : '中途横挡'}
                  </button>
                ))}
              </div>
              <p>
                {pin
                  ? '合成圆销 Ø6 穿过右支架的 Ø8 孔。本场景不含横挡。'
                  : '固定左支架。沿拆出路径放置一块合成横挡，检查中途干涉。'}
              </p>
              <dl className="position-facts" aria-live="polite">
                <div>
                  <dt>左支架</dt>
                  <dd>{display(position.left)}</dd>
                </div>
                <div className={obstacle.status}>
                  <dt>
                    <i />
                    {labels[obstacle.status]} · 邻件
                  </dt>
                  <dd>{display(obstacle)}</dd>
                </div>
              </dl>
            </div>
            <div className="ins-group">
              <div className="subheading">邻件与右支架</div>
              <div className="checks-path">
                {study.samples.map((p, i) => (
                  <button key={p.travel} aria-pressed={i === index} onClick={() => setIndex(i)}>
                    <span>{p.travel} mm</span>
                    <span className={p.obstacle.status}>{labels[p.obstacle.status]}</span>
                    <span>
                      {p.obstacle.volume > 0
                        ? p.obstacle.volume.toFixed(2) + ' mm³'
                        : p.obstacle.gap.toFixed(2) + ' mm'}
                    </span>
                  </button>
                ))}
              </div>
              {clash >= 0 && (
                <div className="clash">
                  <strong>
                    <CircleAlert size={16} />
                    当前路径存在干涉
                  </strong>
                  <p>起点和终点均与邻件分离。中途出现实体交叠，需调整拆出路径或复核邻件边界。</p>
                  <button className="link-btn" onClick={() => setIndex(clash)}>
                    查看干涉位置
                  </button>
                </div>
              )}
              {pin && clash < 0 && (
                <div className="clash pin-note">
                  <strong>{obstacle.boxOverlap ? '包围盒相交，实体分离' : '包围盒分离'}</strong>
                  <p>已查五点均无实体交叠。此结论仅限圆销场景，横挡场景中的干涉仍然成立。</p>
                </div>
              )}
            </div>
            <details className="path-basis">
              <summary>校核依据与限制</summary>
              <p>
                OCCT 从已保存的 STEP
                读取两个实例，逐点计算最短距离与公共实体体积。邻件在装配坐标系中的包围盒对角点为 (
                {study.low.join(', ')}) 和 ({study.high.join(', ')}) mm。
              </p>
              <p>
                仅检查列出的五个位置。未做连续扫掠，未知障碍、工具、变形与实际装配公差均未计入。此处不会写入模型。
              </p>
            </details>
          </div>
        </aside>
      </main>
      <footer>
        <span>{cpu ? 'CPU 显示' : 'WebGL 2'}　·　正交投影</span>
        <span>装配坐标系　·　mm</span>
      </footer>
    </div>
  )
}

export function Withdrawal({ brand }: { brand: ReactNode }) {
  const [review, setReview] = useState<Review>()
  const [round, repeat] = useState(0)
  const [error, setError] = useState('')
  const refresh = () => {
    setError('')
    setReview(undefined)
    repeat((n) => n + 1)
  }
  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    async function load() {
      const state = await request<State>('pair', undefined, signal)
      const expected = new URLSearchParams(location.search).get('revision')
      if (!round && expected && Number(expected) !== state.revision)
        throw new ServiceError('装配已变更，原路径结论已过期。请按新版本重新校核。', 409)
      const study = await request<Study>('pair/withdrawal/' + state.revision, undefined, signal)
      if (
        study.revision !== state.revision ||
        study.definitions.left !== state.instances.left?.id ||
        study.definitions.right !== state.instances.right?.id
      )
        throw new ServiceError('校核版本已过期，请重新读取。', 409)
      if (!signal.aborted) setReview({ state, study })
    }
    void load().catch((e) => {
      if (!signal.aborted) setError(e instanceof ServiceError ? e.message : '读取装配失败。')
    })
    return () => controller.abort()
  }, [round])
  if (!review)
    return (
      <div className="launch">
        {brand}
        {error ? (
          <>
            <p>{error}</p>
            <button className="secondary" onClick={refresh}>
              重新校核
            </button>
          </>
        ) : (
          <p>
            <LoaderCircle size={17} className="spin" />
            正在核对五个拆出位置…
          </p>
        )}
        {returnLink}
      </div>
    )
  return <Positions brand={brand} review={review} refresh={refresh} />
}
