import type { Edition, Ref, Control, Amendment } from './recordStudy'
import type { Board } from './dutyStudy'
import type { Job } from './exportStudy'
import type { Setup } from './retainerStudy'

export type Key = 'jaw' | 'screw' | 'fence'
export type Query = { kind: 'duties' | 'records'; base: Ref }
type Position = { rotateZ: number; translate: number[] }
type Model = {
  step: string
  document: string
  value: number
  parameter: string
  volume: number
  bounds: number[]
  poses: Position[]
}
type Evidence = {
  parts: Record<Key, Model>
  neighbor: (number | null)[]
  thread: string
  parent: string
}
type Version = Ref & { revision: number }
export type Side = Pick<
  Edition,
  | 'ref'
  | 'series'
  | 'revision'
  | 'title'
  | 'base'
  | 'fingerprint'
  | 'land'
  | 'datum'
  | 'diameter'
  | 'issues'
  | 'location'
> & {
  control: Control | null
  latest: Version
  source: string
  sign: number
  reach: number
  datumY: number
  axes: number[][]
  setup: Setup
  packageSeal?: string
  job: Job | null
  state: string
  evidence: Evidence | null
}
export const plans = {
  keep: '拟沿用',
  adjust: '拟调整',
  move: '拟换位',
  defer: '暂缓',
  initial: '首版',
  independent: '另建',
  blocked: '受阻',
}
export const results = {
  same: '模型与位置相同',
  changed: '尺寸与实体改变',
  moved: '模型相同，位置改变',
  unknown: '待核对',
  review: '文件差异待核实',
  initial: '只核对本版',
  independent: '独立设计',
  blocked: '受阻',
  defer: '暂缓',
}
export const actions = {
  margin: '优先余量',
  nearest: '最小调整',
  goal: '按余量最少改动',
  keep: '沿用原挡',
  defer: '暂缓',
  new: '独立新建',
  fork: '独立另存',
  append: '接续设计',
  initial: '首版',
}
export const parts: Record<Key, string> = { jaw: '成品止挡', screw: '螺钉', fence: '原挡块' }
type Line = {
  part: Key
  quantity: number
  plan: keyof typeof plans
  result: keyof typeof results
  same: Record<'step' | 'document' | 'value' | 'poses', boolean> | null
}
export type Station = {
  owner: string | null
  target: string
  decision: keyof typeof actions
  amendment: Amendment | null
  before: Side | null
  after: Side | null
  lines: Line[]
}
type Report = {
  comparison?: import('./dutyChangeStudy').Comparison
  instruction?: string
  objective?: import('./dutyChangeStudy').Objective
  query: Query
  format: string
  unit: string
  title: string
  reason: string
  revision: number
  source: string
  series: string
  previous: Version | null
  latest: Version
  stations: Station[]
  complete: boolean
  checked: boolean
}
export type Proof = { report: Report; fingerprint: string }
export type Origin = Board | Edition
export const query = (x: Origin): Query => ({
  kind: 'stations' in x ? 'duties' : 'records',
  base: x.ref,
})
const sha = (v: string) => /^[a-f0-9]{64}$/.test(v)
const same = (a?: Ref | null, b?: Ref | null) => a?.id === b?.id && a?.seal === b?.seal
const close = (x: number, y: number) => Math.abs(x - y) < 1e-6
function verify(valid: unknown) {
  if (!valid) throw Error('工装清单与所选版本或文件不一致，请重新核对。')
}

export function bind(x: Side, e: Edition) {
  verify(
    same(x.ref, e.ref) &&
      same(x.base, e.base) &&
      x.series === e.series &&
      x.revision === e.revision &&
      x.source === e.dependencies.files[e.dependencies.sample] &&
      x.fingerprint === e.fingerprint &&
      x.land === e.land &&
      x.datum === e.datum &&
      x.reach === e.report.reach &&
      x.setup.length === e.report.request.setup.length &&
      x.location.midY === e.location.midY &&
      x.control?.updated === e.control?.updated
  )
}

export function amount(x: Side, part: Key) {
  return part === 'screw' ? x.setup.length : x.reach
}

function side(x: Side, checked: boolean) {
  verify(
    sha(x.source) &&
      sha(x.ref.seal) &&
      sha(x.fingerprint) &&
      x.latest.revision >= x.revision &&
      (x.latest.revision !== x.revision || same(x.ref, x.latest)) &&
      x.axes.length === 2 &&
      [-1, 1].includes(x.sign) &&
      close(x.datumY, x.location.midY + x.sign * 36)
  )
  if (x.control) verify(close(x.control.datumY, x.datumY) && x.control.reach === x.reach)
  verify((x.state === 'verified') === !!x.evidence)
  const evidence = x.evidence
  if (!evidence) return
  verify(
    checked &&
      !x.issues.length &&
      x.job?.phase === 'ready' &&
      x.job.file &&
      sha(x.job.file.sha256) &&
      sha(evidence.parent)
  )
  for (const key of ['jaw', 'screw', 'fence'] as const) {
    const m = evidence.parts[key]
    verify(
      sha(m.step) &&
        sha(m.document) &&
        m.parameter === (key === 'screw' ? 'stem' : 'reach') &&
        m.value === amount(x, key) &&
        m.volume > 0 &&
        m.bounds.length === 6 &&
        m.poses.length === (key === 'screw' ? 2 : 1)
    )
    m.poses.forEach((p, i) => {
      const a = key === 'screw' ? [...x.axes[i], 20 - m.value] : [-12 * x.sign, 15 * x.sign, 11]
      verify(
        p.translate.length === 3 &&
          p.translate.every((v, j) => close(v, a[j])) &&
          p.rotateZ === (key !== 'screw' && x.sign < 0 ? 180 : 0)
      )
    })
  }
}

function line(s: Station, v: Line, i: number) {
  const a = s.before,
    b = s.after,
    k = v.part
  verify(k === ['jaw', 'screw', 'fence'][i] && v.quantity === [1, 2, 0][i])
  const plan = !b
    ? 'defer'
    : b.issues.length || a?.issues.length
      ? 'blocked'
      : !a
        ? 'initial'
        : ['new', 'fork'].includes(s.decision)
          ? 'independent'
          : amount(a, k) !== amount(b, k)
            ? 'adjust'
            : a.sign !== b.sign
              ? 'move'
              : 'keep'
  verify(v.plan === plan)
  const x = a?.evidence?.parts[k],
    y = b?.evidence?.parts[k]
  if (!x || !y) {
    verify(
      !v.same &&
        v.result === (!b ? 'defer' : plan === 'blocked' ? 'blocked' : !a && y ? 'initial' : 'unknown')
    )
    return
  }
  const f = v.same
  verify(
    f &&
      f.step === (x.step === y.step) &&
      f.document === (x.document === y.document) &&
      f.value === (x.value === y.value) &&
      f.poses ===
        x.poses.every(
          (p, j) =>
            p.rotateZ === y.poses[j].rotateZ &&
            p.translate.every((value, q) => value === y.poses[j].translate[q])
        )
  )
  verify(
    v.result ===
      (plan === 'independent'
        ? 'independent'
        : !f!.value
          ? 'changed'
          : !f!.step || !f!.document
            ? 'review'
            : f!.poses
              ? 'same'
              : 'moved')
  )
}

export function validate(origin: Origin, x: Proof, checked: boolean) {
  const r = x.report
  const board = 'stations' in origin
  const source = board ? origin.source : origin.dependencies.files[origin.dependencies.sample]
  verify(
    sha(x.fingerprint) &&
      r.format === 'cad-design/M12-parts-1' &&
      r.unit === 'mm' &&
      r.checked === checked &&
      r.query.kind === query(origin).kind &&
      same(r.query.base, origin.ref) &&
      r.source === source &&
      r.series === origin.series &&
      r.revision === origin.revision &&
      r.title === origin.title &&
      r.stations.length === (board ? 2 : 1) &&
      same(r.previous, board ? origin.form.base : origin.base) &&
      r.reason === (board ? origin.form.reason : origin.reason)
  )
  const prev = board ? origin.change?.review.report.comparison : undefined
  const ref = r.comparison
  verify(!!prev === !!ref)
  if (prev && ref)
    verify(
      same(prev.basis.source, ref.basis.source) &&
        prev.basis.series === ref.basis.series &&
        prev.basis.revision === ref.basis.revision &&
        prev.basis.before === ref.basis.before &&
        prev.basis.after === ref.basis.after &&
        prev.basis.workpiece === ref.basis.workpiece &&
        prev.basis.minimum === ref.basis.minimum &&
        prev.basis.achieved === ref.basis.achieved &&
        prev.basis.owner === ref.basis.owner &&
        prev.atCurrent === ref.atCurrent &&
        prev.changedGoal === ref.changedGoal &&
        prev.result === ref.result
    )
  const g = board ? origin.change?.review.report.objective : undefined
  verify(
    !!g === !!r.objective &&
      r.instruction === (board ? origin.change?.command.query.goal?.text : undefined)
  )
  if (g)
    verify(
      r.objective?.status === 'ready' &&
        g.target === r.objective.target &&
        g.protected === r.objective.protected &&
        g.owner === r.objective.owner &&
        g.reach === r.objective.reach &&
        r.objective.minimum === g.minimum &&
        r.stations[g.index].after?.reach === g.reach
    )
  r.stations.forEach((s, i) => {
    const item = board ? origin.stations[i]?.item : origin
    const a = board ? origin.change?.command.actions[i] : null
    verify(
      s.target === (board ? origin.targets[i] : origin.land) &&
        same(s.before?.ref, board ? a?.prior : origin.base) &&
        same(s.after?.ref, item?.ref) &&
        s.lines.length === 3
    )
    verify(s.decision === (board ? a?.decision : origin.mode === 'new' ? 'initial' : origin.mode))
    if (board)
      verify(
        origin.change &&
          s.owner === origin.change.review.report.slots[i].owner &&
          (!s.before || s.before.source === origin.change.review.report.source) &&
          s.amendment?.reason === a?.amendment?.reason
      )
    if (s.before) side(s.before, checked)
    if (s.after && item) {
      bind(s.after, item)
      side(s.after, checked)
    }
    s.lines.forEach((v, j) => line(s, v, j))
  })
  verify(
    r.complete ===
      r.stations.every((s) => s.before?.state === 'verified' && s.after?.state === 'verified')
  )
}

export async function archive(x: Proof, res: Response) {
  const r = x.report
  const name =
    'm12-' + r.query.base.id.slice(0, 8) + '-parts-' + (r.complete ? 'checked' : 'partial') + '.zip'
  const length = Number(res.headers.get('Content-Length'))
  verify(
    r.checked &&
      res.ok &&
      res.headers.get('Content-Type') === 'application/zip' &&
      res.headers.get('X-Cad-Parts') === x.fingerprint &&
      res.headers.get('Content-Disposition') === 'attachment; filename="' + name + '"' &&
      length > 0 &&
      length <= 2 * 1024 ** 2
  )
  const bytes = await res.arrayBuffer()
  const digest = await crypto.subtle.digest('SHA-256', bytes)
  const hash = Array.from(new Uint8Array(digest), (v) => v.toString(16).padStart(2, '0')).join('')
  verify(bytes.byteLength === length && hash === res.headers.get('X-Cad-Sha256'))
  return { name, bytes }
}

export type Phase = 'retained' | 'computed' | 'incomplete'
type Step = { index: number; when: 'before' | 'after'; id: string; seal: string }
type ReadStep = Step & { mode?: Phase; state?: string }
export type Progress = { report: Proof['report']; steps: ReadStep[]; count: number; fresh: boolean }
type Entry =
  | { type: 'start'; fresh: boolean; proof: Proof }
  | {
      type: 'side'
      index: number
      when: Step['when']
      ref: Side['ref']
      state: string
      evidence: Side['evidence']
      mode: Phase
      lines: Station['lines']
    }
  | { type: 'done'; proof: Proof }
  | { type: 'error'; reason: string }

function requireValid(pass: unknown): asserts pass {
  if (!pass) throw Error('核对进度与清单不一致，请重新核对。')
}

function begin(origin: Origin, proof: Proof, fresh: boolean): Progress {
  validate(origin, proof, false)
  const steps: Step[] = []
  proof.report.stations.forEach((s, index) => {
    for (const when of ['before', 'after'] as const) {
      const x = s[when]
      if (!x) continue
      if (x.job?.phase === 'ready' && !x.issues.length) {
        requireValid(x.state === 'pending' && /^[a-f0-9]{64}$/.test(x.packageSeal ?? ''))
      } else requireValid(x.state !== 'pending')
      steps.push({ index, when, id: x.ref.id, seal: x.ref.seal })
    }
  })
  return { report: proof.report, steps, count: 0, fresh }
}

function advance(current: Progress, frame: Extract<Entry, { type: 'side' }>): Progress {
  const { report, count, fresh } = current
  const step = current.steps[count]
  requireValid(
    step &&
      step.index === frame.index &&
      step.when === frame.when &&
      step.id === frame.ref.id &&
      step.seal === frame.ref.seal
  )
  const { index, when } = step
  const station = report.stations[index]
  const source = station[when]!
  if (source.state === 'pending') {
    requireValid(['verified', 'invalid', 'unavailable', 'source'].includes(frame.state))
  } else requireValid(frame.state === source.state)
  if (frame.state === 'verified') {
    requireValid(frame.mode === 'computed' || (!fresh && frame.mode === 'retained'))
  } else requireValid(frame.mode === 'incomplete' && frame.evidence === null)
  const updated = { ...source, state: frame.state, evidence: frame.evidence }
  const next = { ...station, [when]: updated, lines: frame.lines }
  side(updated, true)
  verify(next.lines.length === 3)
  next.lines.forEach((v, i) => line(next, v, i))
  const stations = report.stations.slice()
  stations[index] = next
  const steps = current.steps.slice()
  steps[count] = { ...step, state: frame.state, mode: frame.mode }
  return { report: { ...report, stations }, steps, count: count + 1, fresh }
}

export async function readProgress(
  origin: Origin,
  fresh: boolean,
  response: Response,
  signal: AbortSignal,
  notify: (state: Progress) => void
) {
  if (!response.ok) throw Error((await response.json()).detail || '未能读取设计，请重新核对。')
  requireValid(
    response.body && response.headers.get('Content-Type')?.split(';')[0] === 'application/x-ndjson'
  )
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let progress: Progress | undefined
  let receipt: Proof | undefined
  let bytes = 0,
    buffer = ''
  function event(frame: Entry) {
    requireValid(!receipt)
    if (frame.type === 'error')
      throw Error(
        frame.reason === 'changed' ? '工位版本或出件已变化，请重新核对。' : '本次核对中断，请重新核对。'
      )
    if (frame.type === 'start') {
      requireValid(!progress && frame.fresh === fresh)
      progress = begin(origin, frame.proof, fresh)
    } else if (frame.type === 'side') {
      requireValid(progress)
      progress = advance(progress, frame)
    } else {
      requireValid(frame.type === 'done' && progress && progress.count === progress.steps.length)
      validate(origin, frame.proof, true)
      const r = frame.proof.report
      // The same stream encodes all keys in sorted order. Merging a side
      // replaces existing keys only. Every observed field must survive to EOF.
      requireValid(
        JSON.stringify(r) === JSON.stringify({ ...progress.report, checked: true, complete: r.complete })
      )
      receipt = frame.proof
      return
    }
    notify(progress)
  }
  try {
    for (;;) {
      signal.throwIfAborted()
      const chunk = await reader.read()
      signal.throwIfAborted()
      if (chunk.done) break
      bytes += chunk.value.length
      requireValid(bytes <= 2 * 1024 * 1024)
      buffer += decoder.decode(chunk.value, { stream: true })
      let end
      while ((end = buffer.indexOf('\n')) >= 0) {
        signal.throwIfAborted()
        event(JSON.parse(buffer.slice(0, end)))
        buffer = buffer.slice(end + 1)
      }
    }
    requireValid(!buffer && !decoder.decode() && progress && receipt)
    return { progress, receipt }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export async function follow(
  origin: Origin,
  signal: AbortSignal,
  fresh: boolean,
  notify: (state: Progress) => void
) {
  const response = await fetch('/api/practice/parts/progress', {
    method: 'POST',
    headers: { 'X-Cad-Intent': 'local-workbench', 'Content-Type': 'application/json' },
    signal,
    body: JSON.stringify({ ...query(origin), fresh }),
  })
  return readProgress(origin, fresh, response, signal, notify)
}
