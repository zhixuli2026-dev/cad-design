import type { Board, Owner } from './dutyStudy'
import type { Assessment, Receipt } from './replacementStudy'
import type { Amendment, Ref } from './recordStudy'
import type { End, Land } from './shaftStudy'
import type { Proposal, ProposalView } from './startStudy'

export type Mode = 'keep' | 'nearest' | 'margin' | 'defer' | 'new' | 'goal'
export const names: Record<Mode, string> = {
  keep: '沿用原挡',
  nearest: '最小调整',
  goal: '按余量最少改动',
  margin: '优先余量',
  new: '独立新建',
  defer: '暂缓',
}
export type Request = {
  base: Ref
  sha256: string
  size: number
  precedent?: Ref
  goal?: { text: string; target: string }
  selection: { basis: string; axis: string; targets: string[] } | null
}
export type Slot = {
  old: Land
  owner: Owner
  prior: Ref | null
  end: End
  target: Land | null
  overlap: number | null
  choices: { land: Land; overlap: number }[]
  check: Receipt | null
  byGoal?: Receipt
  near: Receipt | null
  different: boolean
  independent: Proposal | null
  worst: null | {
    index: number
    ray: string
    distance: number
    edge: 'low' | 'high'
    direction: number
    rayY: number
    edgeY: number
    reserve: number
    nominal: number
    hit: string
  }
}
export type Proof = {
  report: {
    format: string
    query: Request
    source: string
    basis: string
    axis: string
    oldAxis: string
    comparison?: Comparison
    objective?: Objective
    slots: Slot[]
  }
  fingerprint: string
}
type Scene = Pick<Assessment, 'oldStudy' | 'newStudy' | 'nextStudy' | 'stop' | 'proposedStop'> & {
  goalStudy?: Assessment['nextStudy']
  goalStop?: Assessment['proposedStop']
  nearStudy: Assessment['nextStudy']
  nearStop: Assessment['proposedStop']
}
export type Preview = Proof &
  Pick<Assessment, 'data' | 'result' | 'oldPart' | 'newPart'> & {
    precedent?: Notice
    scenes: (Scene | null)[]
    independent: Pick<ProposalView, 'placed' | 'centered' | 'stop'>[] | null
  }
export type Action = {
  prior: Ref | null
  target: string
  end: string
  decision: Mode
  reach: number | null
  amendment: Amendment | null
}
export type Save = {
  operation: string
  query: Request
  expected: string
  reason: string
  actions: Action[]
}
export type Archive = { command: Save; review: Proof }

function verify(test: unknown) {
  if (!test) throw Error('换件依据、原版与选择的工位不一致，请重新核实。')
}
const same = (a?: Ref | null, b?: Ref | null) => a?.id === b?.id && a?.seal === b?.seal
const close = (a: number, b: number) => Math.abs(a - b) < 1e-6

export function available(s: Slot): Mode[] {
  const c = s.check?.report
  if (!s.overlap || !c || !s.owner) return ['defer']
  const choices: Mode[] = []
  if (s.byGoal && ['keep', 'rebuild'].includes(s.byGoal.report.outcome)) choices.push('goal')
  if (c.outcome === 'keep') choices.push('keep')
  if (c.outcome === 'rebuild') {
    if (s.near && s.different) choices.push('nearest')
    choices.push('margin')
  }
  if (s.independent && !s.independent.issues.length && c.control?.scope !== 'hard') choices.push('new')
  choices.push('defer')
  return choices
}

export function result(s: Slot, m: Mode) {
  if (m === 'defer') return null
  if (m === 'new') return s.independent
  return (m === 'goal' ? s.byGoal : m === 'nearest' ? s.near : s.check)?.report.proposal
}

export function impact(s: Slot, m: Mode) {
  const c = m === 'goal' ? s.byGoal : m === 'nearest' ? s.near : m === 'margin' ? s.check : null
  return c?.report.impact?.requiresChange ? c.report.control : undefined
}

export function decision(s: Slot, mode: Mode, why: string): Action {
  if (!s.target || !s.overlap || !available(s).includes(mode))
    throw Error('请先核实两项测量段及可用方案。')
  const reach = result(s, mode)?.reach ?? null
  const c = impact(s, mode)
  if (c && (!why.trim() || reach == null || reach === c.reach))
    throw Error('请分别确认硬点并注明变更依据。')
  return {
    prior: s.prior,
    target: s.target.key,
    end: s.end.key,
    decision: mode,
    reach,
    amendment: c ? { rule: c.updated, before: c.reach, after: reach!, reason: why.trim() } : null,
  }
}

export function approval(x: Proof, modes: Mode[], reasons: string[], reason: string): Save {
  if (
    !x.report.query.selection ||
    !reason.trim() ||
    modes.length !== 2 ||
    modes.every((m) => m === 'defer')
  )
    throw Error('请确认至少一项，填写换件依据。')
  checkModes(x, modes)
  const actions = x.report.slots.map((s, i) => decision(s, modes[i], reasons[i]))
  return {
    operation: crypto.randomUUID(),
    expected: x.fingerprint,
    query: x.report.query,
    actions,
    reason: reason.trim(),
  }
}

function checkSlot(s: Slot, query: Request, i: number) {
  const sel = query.selection,
    c = s.check?.report
  verify(!!c === !!s.prior && !!c === !!s.owner && !!s.target === !!sel && s.end.side !== 'shoulder')
  if (sel) {
    const target = s.target!
    const match = s.choices.find((row) => row.land.key === target.key)
    verify(
      match &&
        target.key === sel.targets[i] &&
        match.overlap === s.overlap &&
        close(
          Math.max(0, Math.min(s.old.high, target.high) - Math.max(s.old.low, target.low)),
          s.overlap!
        ) &&
        s.independent?.end.key === s.end.key
    )
  }
  if (!c) return
  verify(
    same(c.query.base, s.prior) &&
      c.new.sha256 === query.sha256 &&
      c.original.target?.key === s.old.key &&
      c.current.target?.key === s.target?.key &&
      c.current.end.key === s.end.key &&
      c.current.end.side === c.original.end.side &&
      c.current.center[1] === c.original.center[1]
  )
  const es = c.limits?.extremes.filter((p) => !p.entry) ?? []
  const worst = s.worst
  verify(!!es.length === !!worst)
  if (worst) {
    const ray = c.current.rays[worst.index]
    const pos = es[[0, -1, 1].indexOf(worst.direction)]
    verify(
      ray &&
        pos &&
        worst.reserve === 0.5 &&
        worst.ray === ray.code &&
        worst.hit === pos.hits[worst.index] &&
        ray.edgeMargin != null &&
        close(worst.nominal, ray.edgeMargin) &&
        close(worst.distance, Math.min(...es.flatMap((p) => p.edges))) &&
        close(pos.edges[worst.index], worst.distance) &&
        close(worst.distance, (worst.edgeY - worst.rayY) * (worst.edge === 'high' ? 1 : -1))
    )
  }
  if (s.near) {
    const near = s.near.report
    verify(
      c.outcome === 'rebuild' &&
        near.outcome === 'rebuild' &&
        same(near.query.base, s.prior) &&
        near.query.strategy === 'nearest' &&
        near.current.target?.key === s.target?.key &&
        near.proposal &&
        near.current.end.key === s.end.key &&
        near.source === c.source &&
        near.new.sha256 === query.sha256 &&
        s.different === (near.proposal.reach !== c.proposal?.reach)
    )
  }
}

export type Objective = {
  index: number
  target: string
  land: string
  end: string
  side: 'left' | 'right'
  owner: 'A' | 'B'
  protected: 'A' | 'B'
  explicitProtection: boolean
  minimum: number
  unit: 'mm'
  lower: string
  upper: string
  maxReserve: number | null
  allowedY: number[] | null
  allowedReach: number[] | null
  reach: number | null
  status: 'ready' | 'protected' | 'insufficient' | 'blocked' | 'geometry'
  worst: Slot['worst']
}
function matching(a?: Request['goal'], b?: Request['goal']) {
  return a?.text === b?.text && a?.target === b?.target
}

function checkObjective(r: Proof['report']) {
  const g = r.objective,
    ask = r.query.goal
  if (!g) {
    verify(!ask && r.slots.every((s) => !s.byGoal))
    return
  }
  const s = r.slots[g.index],
    other = r.slots[1 - g.index]
  const std = s?.check?.report,
    limits = std?.limits,
    q = s?.byGoal?.report
  verify(
    ask &&
      ask.text.trim() &&
      s &&
      other &&
      s.owner &&
      other.owner &&
      !other.byGoal &&
      g.owner === s.owner &&
      g.protected === other.owner &&
      g.protected !== g.owner &&
      g.target === ask.target &&
      g.target === s.target?.key &&
      g.land === s.target.name &&
      g.end === s.end.key &&
      g.side === s.end.side &&
      g.unit === 'mm' &&
      Number.isFinite(g.minimum) &&
      g.minimum > 0 &&
      s.overlap &&
      other.overlap &&
      limits &&
      ['ready', 'insufficient', 'blocked', 'protected', 'geometry'].includes(g.status)
  )
  const kept = other.check?.report.outcome === 'keep'
  verify((g.status === 'protected') === !kept)
  const win = limits!.window
  if (!win) {
    verify(!q && !g.worst && !g.allowedY && (g.status === 'blocked' || !kept))
    return
  }
  const lo = win[0] + g.minimum,
    hi = win[1] - g.minimum
  const sign = s.end.side === 'left' ? -1 : 1
  const bounds = [lo, hi].map((x) => sign * (x + s.end.at) - 24).sort((a, b) => a - b)
  const first = Math.ceil(bounds[0] * 1000 - 1e-7) / 1000,
    last = Math.floor(bounds[1] * 1000 + 1e-7) / 1000
  const reuse = limits!.slack != null && limits!.slack >= g.minimum
  const yOK = lo <= hi + 1e-10
  const hasGrid = yOK && first <= last
  const expected = reuse ? std!.reach : hasGrid ? Math.max(first, Math.min(last, std!.reach)) : null
  verify(
    (yOK ? g.allowedY && close(g.allowedY[0], lo) && close(g.allowedY[1], hi) : !g.allowedY) &&
      (hasGrid ? g.allowedReach?.[0] === first && g.allowedReach[1] === last : !g.allowedReach) &&
      g.reach === expected
  )
  if (!kept || expected == null) {
    verify(!q && !g.worst && (!kept || g.status === 'insufficient'))
    return
  }
  verify(
    q &&
      !q.query.strategy &&
      same(q.query.base, s.prior) &&
      q.source === std!.source &&
      q.new.sha256 === r.query.sha256 &&
      q.current.target?.key === g.target &&
      q.current.end.key === g.end &&
      q.query.selection?.target === g.target &&
      q.query.selection.end === g.end &&
      q.reach === std!.reach &&
      q.control?.updated === std!.control?.updated
  )
  if (g.status === 'geometry') {
    verify(q!.outcome === 'blocked' || q!.outcome === 'fixing')
    return
  }
  const p = q!.proposal,
    w = g.worst
  verify(
    g.status === 'ready' &&
      w &&
      p &&
      q!.outcome === (reuse ? 'keep' : 'rebuild') &&
      p.reach === expected &&
      close(p.y, sign * (24 + p.reach) - s.end.at) &&
      p.slack >= g.minimum &&
      close(p.slack, Math.min(p.y - win[0], win[1] - p.y)) &&
      p.geometry.ok &&
      !p.fixedIssues.length &&
      p.at.target?.key === g.target &&
      p.at.end.key === g.end &&
      p.extremes.length === 4 &&
      p.extremes[3].entry &&
      w.reserve === 0.5 &&
      w.distance >= w.reserve &&
      w.hit === 'target' &&
      w.ray === p.at.rays[w.index]?.code &&
      close(w.distance, Math.min(...p.extremes.slice(0, 3).flatMap((e) => e.edges))) &&
      close(w.distance, (w.edgeY - w.rayY) * (w.edge === 'high' ? 1 : -1)) &&
      !!q!.impact?.requiresChange === (!reuse && std!.control?.scope === 'hard')
  )
}
function checkModes(x: Proof, modes: Mode[]) {
  const g = x.report.objective
  if (g) verify(g.status === 'ready' && modes[g.index] === 'goal' && modes[1 - g.index] === 'keep')
  else verify(!modes.includes('goal'))
}

export type Precedent = {
  source: Ref
  evidence: 'accepted-design'
  series: string
  workpiece: string
  revision: number
  owner: 'A' | 'B'
  protected: 'A' | 'B'
  index: number
  target: string
  land: string
  end: string
  side: 'left' | 'right'
  axis: string
  links: Ref[]
  minimum: number
  window: number[]
  lower: string
  upper: string
  before: number
  after: number
  achieved: number
  amended: boolean
}
export type Notice =
  | { status: 'unavailable' }
  | { status: 'available' | 'edited' | 'reassigned' | 'ambiguous'; basis: Precedent; clarify?: number }
export type Comparison = {
  basis: Precedent
  atCurrent: number | null
  currentWindow: number[] | null
  changedGoal: boolean
  result: 'keep' | 'adjust' | Exclude<Objective['status'], 'ready'>
}
function verifyBasis(p: Precedent, r: Proof['report']) {
  const s = r.slots[p.index],
    other = r.slots[1 - p.index]
  verify(
    p.evidence === 'accepted-design' &&
      p.revision > 1 &&
      s &&
      other &&
      p.workpiece === r.source &&
      p.axis === r.oldAxis &&
      p.land === s.old.name &&
      p.owner === s.owner &&
      p.protected === other.owner &&
      p.owner !== p.protected &&
      p.links.length === 2 &&
      p.links.every((v, i) => same(v, r.slots[i].prior)) &&
      p.target === s.old.key &&
      p.side === s.end.side &&
      p.end === s.check?.report.original.end.key &&
      p.minimum > 0 &&
      p.achieved >= p.minimum &&
      p.after === s.check?.report.reach &&
      close(
        p.achieved,
        Math.min(
          s.check!.report.original.center[1] - p.window[0],
          p.window[1] - s.check!.report.original.center[1]
        )
      ) &&
      p.window[0] <= p.window[1] &&
      p.before >= 4 &&
      p.before <= 20 &&
      !!p.lower &&
      !!p.upper &&
      /^[a-f0-9]{64}$/.test(p.source.seal)
  )
}
function checkComparison(r: Proof['report']) {
  const entry = r.comparison,
    source = r.query.precedent
  if (!source) {
    verify(!entry)
    return
  }
  const g = r.objective
  verify(entry && g && same(entry.basis.source, source))
  const p = entry!.basis
  verifyBasis(p, r)
  const h = r.slots[p.index].check!.report.limits!
  verify(
    p.index === g!.index &&
      p.side === g!.side &&
      p.owner === g!.owner &&
      p.protected === g!.protected &&
      entry!.atCurrent === h.slack &&
      JSON.stringify(entry!.currentWindow) === JSON.stringify(h.window) &&
      entry!.changedGoal === (p.minimum !== g!.minimum) &&
      entry!.result ===
        (g!.status === 'ready' ? (p.after === g!.reach ? 'keep' : 'adjust') : g!.status) &&
      r.slots.every((s) => s.choices.filter((c) => c.overlap > 0).length === 1 && s.overlap)
  )
}
function checkNotice(b: Board, q: Request, x: Preview) {
  const n = x.precedent
  verify(same(q.precedent, x.report.query.precedent))
  if (q.precedent) verify(n?.status === 'available' && same(n.basis.source, q.precedent))
  if (!n || n.status === 'unavailable') return
  const p = n.basis
  verify(
    p.series === b.series &&
      p.revision <= b.revision &&
      (p.revision !== b.revision || same(p.source, b.ref))
  )
  if (n.status !== 'available') return
  verifyBasis(p, x.report)
  if (p.revision === b.revision) {
    const g = b.change?.review.report.objective
    verify(
      g &&
        g.minimum === p.minimum &&
        g.reach === p.after &&
        g.lower === p.lower &&
        g.upper === p.upper &&
        g.target === p.target &&
        p.before === b.change?.review.report.slots[p.index].byGoal?.report.reach
    )
  }
  const c = x.report.comparison
  if (c)
    verify(
      same(c.basis.source, p.source) &&
        p.series === c.basis.series &&
        p.revision === c.basis.revision &&
        p.minimum === c.basis.minimum &&
        p.lower === c.basis.lower &&
        p.upper === c.basis.upper &&
        p.before === c.basis.before
    )
}

export function checkReview(p: Proof) {
  const r = p.report,
    q = r.query
  verify(
    r.format === 'cad-design/M12-duty-change-1' &&
      r.slots.length === 2 &&
      r.source !== q.sha256 &&
      /^[a-f0-9]{64}$/.test(p.fingerprint)
  )
  if (q.selection)
    verify(
      q.selection.axis === r.axis &&
        q.selection.basis === r.basis &&
        new Set(q.selection.targets).size === 2
    )
  r.slots.forEach((s, i) => checkSlot(s, q, i))
  checkObjective(r)
  checkComparison(r)
}

export function verifyReview(b: Board, q: Request, x: Preview) {
  checkReview(x)
  checkNotice(b, q, x)
  const r = x.report,
    a = r.query
  verify(
    matching(a.goal, q.goal) &&
      same(a.base, b.ref) &&
      same(q.base, b.ref) &&
      q.sha256 === a.sha256 &&
      q.size === a.size &&
      !!q.selection === !!a.selection &&
      q.selection?.basis === a.selection?.basis &&
      q.selection?.axis === a.selection?.axis &&
      b.source === r.source &&
      r.source === x.oldPart.sha256 &&
      r.oldAxis === x.oldPart.part.axis &&
      x.newPart.basis === r.basis &&
      x.newPart.sha256 === a.sha256 &&
      x.newPart.part.axis === r.axis
  )
  r.slots.forEach((s, i) => {
    const row = b.stations[i],
      old = b.proof.report.tasks[i].report
    verify(
      same(s.prior, b.links[i]) &&
        s.owner === b.owners[i] &&
        s.old.key === old.target?.key &&
        s.end.side === old.chosen?.end.side &&
        s.target?.key === q.selection?.targets[i] &&
        x.newPart.part.planes.some((v) => v.key === s.end.key) &&
        !!row === !!x.scenes[i] &&
        s.check?.report.source === row?.item.fingerprint
    )
  })
}
export function verifyChange(b: Board) {
  if (!b.change) return
  const { review, command } = b.change
  checkReview(review)
  checkModes(
    review,
    command.actions.map((a) => a.decision)
  )
  const q = review.report.query
  verify(
    q.selection &&
      matching(q.goal, command.query.goal) &&
      same(q.precedent, command.query.precedent) &&
      (!review.report.comparison ||
        (review.report.comparison.basis.series === b.series &&
          review.report.comparison.basis.revision < b.revision)) &&
      command.operation === b.ref.id &&
      same(q.base, b.form.base) &&
      same(command.query.base, q.base) &&
      command.reason === b.form.reason &&
      command.expected === review.fingerprint &&
      b.source === q.sha256 &&
      command.query.sha256 === b.source &&
      command.query.size === q.size &&
      command.actions.length === 2 &&
      b.form.axis === q.selection!.axis &&
      b.form.basis === q.selection!.basis
  )
  const sel = command.query.selection
  verify(sel && sel.axis === b.form.axis && sel.basis === b.form.basis)
  command.actions.forEach((a, i) => {
    const s = review.report.slots[i],
      expected = decision(s, a.decision, a.amendment?.reason ?? ''),
      e = b.stations[i]?.item
    verify(
      same(a.prior, expected.prior) &&
        a.end === expected.end &&
        a.target === expected.target &&
        sel?.targets[i] === a.target &&
        a.target === b.form.duties[i].target &&
        a.end === b.form.duties[i].end &&
        a.reach === expected.reach &&
        a.amendment?.rule === expected.amendment?.rule &&
        a.amendment?.before === expected.amendment?.before &&
        a.amendment?.after === expected.amendment?.after &&
        (a.decision === 'defer'
          ? !e && !b.owners[i]
          : e && e.report.reach === a.reach && b.owners[i] === s.owner)
    )
    if (!e) return
    if (a.decision === 'new')
      verify(!e.base && e.revision === 1 && e.fingerprint === s.independent?.fixed)
    else {
      const receipt = a.decision === 'goal' ? s.byGoal : a.decision === 'nearest' ? s.near : s.check
      verify(
        same(e.base, a.prior) &&
          e.change?.fingerprint === receipt?.fingerprint &&
          e.fingerprint === receipt?.report.proposal?.fixed &&
          (!a.amendment || e.control?.reason === a.amendment.reason)
      )
    }
  })
}
