import type { Bookmark } from './performanceData'
import type { Shapes } from './attitudeData'
import type { Result, Setup, Plan } from './locatorData'

export type Action = {
  instruction: string
  owner: string
  lockLand: boolean
  lockSpacing: boolean
  manual: string
  veto: '' | 'process' | 'pending' | 'reuse'
}
export type Ticket = {
  format: 'cad-design/change-1'
  origin: 'practice' | 'project'
  scope: string
  decision: Bookmark
  first: string
  setup: Setup
  updates: { action: Action; checksum: string }[]
}
export type Session = { source: string; setup: Setup; receipt: string }
export type Control = { gap: number; lockLand: boolean; lockSpacing: boolean }
export type Effect = 'keep' | 'edit' | 'check'
export type Outcome = 'keep' | 'reshape' | 'move' | 'stop'
export type Proposal = {
  preview: string
  fromReceipt: string
  plan: Plan
  before: Control
  control: Control
  issues: string[]
  action: Action
  kind: 'gap' | 'transfer' | 'space'
  outcome: Outcome
  value: number
  target: 'land' | 'spacing' | null
  suggested: number | null
  oldRoom: number
  newRoom: number
  effects: Record<string, Effect>
}
export type SessionView = {
  source: string
  record: string
  control: Control
  initial: Shapes
  report: Result & {
    revision?: {
      index: number
      gaps: number[]
      room: number
      oldVolume: number
      parent: string
      outcome: Outcome
    }
  }
}
export const actions = {
  keep: '沿用原件与位置',
  reshape: '只改下台肩',
  move: '只移两个实例',
  stop: '保留原版，暂不更改',
}
export const cautions: Record<string, string> = {
  owner: '请补充变更要求的来源。',
  veto: '已否决本次建议，保留原版。可返回修改再提案。',
  relax: '已有让位要求更严，本次不能放宽。',
  expand: '不能扩大已有使用许可，请先回到原装配评审。',
  range: '满足让位将使台肩低于本系列 4 mm 下限，需上游改造。',
  span: '现有配作能力在可用面内找不到满足保持要求的间距。',
  method: '原工艺没有采用配作，先确认工艺变更。',
  locked: '建议触及已锁定尺寸，未自动解除锁定。',
  gap: '保留的高度不能满足新让位要求。',
}
export const blankAction = (c: Control): Action => ({
  instruction: '',
  owner: '',
  lockLand: c.lockLand,
  lockSpacing: c.lockSpacing,
  manual: '',
  veto: '',
})

function requireValid(ok: unknown): asserts ok {
  if (!ok) throw Error('定位记录不完整，请选同一版的两份 JSON 或单独的 change.json')
}
const hash = (v: unknown) => typeof v === 'string' && /^[a-f0-9]{64}$/.test(v)
function only(o: object, names: string) {
  const expected = names.split(' ')
  requireValid(
    o &&
      typeof o === 'object' &&
      Object.keys(o).length === expected.length &&
      expected.every((k) => Object.hasOwn(o, k))
  )
}
type Entry = { text: string; sha: string }
export function loadRecord(
  entries: Entry[],
  practice: boolean,
  extract: (s: string, h: string) => Bookmark
): Ticket {
  requireValid(entries.length === 1 || entries.length === 2)
  const records = entries.map((file) => ({ ...file, data: JSON.parse(file.text) }))
  let ticket: Ticket
  if (records.length === 1) {
    const raw = records[0].data
    only(raw, 'format origin scope decision first setup updates')
    requireValid(raw.format === 'cad-design/change-1' && hash(raw.decision?.expected))
    only(raw.decision, 'brief choice preview expected')
    const decision = extract(
      JSON.stringify({ ...raw.decision, format: 'cad-design/performance-1' }),
      raw.decision.expected
    )
    ticket = { ...raw, decision }
  } else {
    const decision = records.find((r) => r.data?.format === 'cad-design/performance-1')
    const setting = records.find((r) => r.data?.plan?.format === 'cad-design/setting-1')
    requireValid(
      decision &&
        setting &&
        !setting.data.revision &&
        setting.data.state === 'conditional' &&
        setting.data.preload === true
    )
    const b = setting.data.plan.basis
    requireValid(
      b?.decision === decision.sha &&
        b.held === decision.data.held?.receipt &&
        b.origin === decision.data.origin
    )
    ticket = {
      format: 'cad-design/change-1',
      scope: decision.data.scope,
      origin: decision.data.origin,
      decision: extract(decision.text, decision.sha),
      setup: setting.data.plan.setup,
      first: setting.sha,
      updates: [],
    }
  }
  if (ticket.origin !== (practice ? 'practice' : 'project'))
    throw Error('入口不同，请返回原项目或练习工位')
  requireValid(hash(ticket.first) && hash(ticket.scope) && ticket.setup?.permission === 'removable')
  only(ticket.setup, 'permission authority source method space transfer grind seat shift land spacing')
  requireValid(Object.values(ticket.setup).every((s) => typeof s === 'string' && s.length <= 64))
  requireValid(Array.isArray(ticket.updates) && ticket.updates.length <= 8)
  for (const step of ticket.updates) {
    only(step, 'action checksum')
    only(step.action, 'owner instruction manual veto lockLand lockSpacing')
    requireValid(
      hash(step.checksum) &&
        typeof step.action.lockLand === 'boolean' &&
        typeof step.action.lockSpacing === 'boolean'
    )
    requireValid(
      [step.action.owner, step.action.instruction, step.action.manual, step.action.veto].every(
        (k) => typeof k === 'string' && k.length <= 100
      )
    )
  }
  return ticket
}
export function saveRecord(s: SessionView) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob([s.record], { type: 'application/json' }))
  a.download = 'change-' + s.source.slice(0, 12) + '.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 30000)
}
export const room = (h: number) => Number((7.9 - h).toFixed(1))
export const volume = (p: Plan) => 4 * ((p.step + 6) * p.land + 4 * (12 - p.land) + 6 * 8)
