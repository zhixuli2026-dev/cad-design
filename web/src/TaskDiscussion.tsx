import { MessageCircleQuestion, Undo2 } from 'lucide-react'
import type { BriefTrial } from './BriefPanel'
import type { AxialPose } from './AxialPanel'
import type { TaskRef } from './DesignTasks'
import './discussion.css'

type Probe = {
  offset: number
  bound: number
  travel: number
  pose: AxialPose
  deficit: number
  advice?: string | null
}
type Option = BriefTrial['result']['rows'][number]['id']
type Pending = { key: string; low: number; high: number; stamp: string }
export type Reply = {
  epoch: number
  proof: string
  task: TaskRef
  base: number
  message: string
  details: string[]
  pending?: Pending
  probe?: Probe | null
} & (
  | { kind: 'answer' | 'clarify' }
  | { kind: 'trial'; trial: BriefTrial; delta: string; carried: string; focus: Option }
)
export type Exchange = {
  text: string
  kind: Reply['kind']
  message: string
  details: string[]
  pending?: Pending
  probe?: Probe | null
  delta?: string
  carried?: string
}

export function TaskDiscussion({
  turns,
  busy,
  dirty,
  blocked,
  ask,
  undo,
  dismiss,
  comparing,
  toggle,
}: {
  turns: Exchange[]
  busy: boolean
  dirty: boolean
  blocked: boolean
  ask: (text: string) => void
  undo?: () => void
  dismiss: () => void
  comparing: boolean
  toggle: () => void
}) {
  const last = turns.at(-1)
  if (dirty) return <p className="task-discussion">手改已保留。先比较方案，再按新条件追问。</p>
  return (
    <div className="task-discussion" aria-label="本次任务对话" role="region">
      <div className="discuss-ask">
        <MessageCircleQuestion size={15} aria-hidden="true" />
        {['还差谁的条件', '为什么不能用', '依据是什么'].map((text) => (
          <button key={text} disabled={busy || blocked} onClick={() => ask(text)}>
            {text}
          </button>
        ))}
      </div>
      <div aria-live="polite" aria-atomic="true">
        {last && (
          <div className="discuss-reply">
            <p className="discuss-said">{last.text}</p>
            {last.delta && <p className="discuss-delta">{last.delta}</p>}
            <p className={last.kind === 'clarify' ? 'discuss-clarify' : 'discuss-main'}>
              {last.message}
            </p>
            {last.details.map((line, i) => (
              <p key={i}>{line}</p>
            ))}
            {last.carried && <p>{last.carried}</p>}
          </div>
        )}
      </div>
      {last?.probe && (
        <div className="discuss-counter">
          <p>
            按单程上限最多让 {last.probe.bound} mm。按 0.1 mm 步距取 {last.probe.offset}，单程{' '}
            {last.probe.travel} mm，折边间隙还差 {last.probe.deficit} mm。
          </p>
          <button onClick={toggle} disabled={busy} aria-pressed={comparing}>
            {comparing ? '回到所选方案' : '看 ' + last.probe.offset + ' mm 反例'}
          </button>
          {comparing && last.probe.advice && <p>{last.probe.advice}</p>}
        </div>
      )}
      <div className="discuss-tools">
        {last?.pending ? (
          <button disabled={busy} onClick={dismiss}>
            放弃待补数据
          </button>
        ) : undo ? (
          <button disabled={busy} onClick={undo}>
            <Undo2 aria-hidden="true" size={13} />
            撤回这次试改
          </button>
        ) : null}
        {turns.length > 1 && (
          <details>
            <summary>此前追问 · {turns.length - 1}</summary>
            {turns.slice(0, -1).map((item, i) => (
              <div key={i} className="discuss-history">
                <p className="discuss-said">{item.text}</p>
                {item.delta && <p>{item.delta}</p>}
                <p>{item.message}</p>
              </div>
            ))}
          </details>
        )}
        {!last && (
          <details>
            <summary>如何补条件或改上限</summary>
            <p>在模型下方输入，每次改一项。先说偏差，再补依据也可以。</p>
            <p>示例　折边 −0.2 至 +0.1 mm</p>
            <p>再说　量测组 H01-B</p>
            <p>或说　退销别动，上限收紧到 84.7 mm</p>
            <p>示例仅供演练。对话仅留在本页。</p>
          </details>
        )}
      </div>
    </div>
  )
}
