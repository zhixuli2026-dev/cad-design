import type { Archive } from './dutyChangeStudy'
import type { Edition, Ref } from './recordStudy'
import type { FirstReceipt, ProposalView, Side, FirstReport } from './startStudy'
import type { End } from './shaftStudy'

export type Owner = 'A' | 'B' | null
export type Choice = 'split' | 'relocate' | 'partial'
export type Picks = {
  basis: string
  targets: (string | null)[]
  side: Side | null
  installations?: { side: Side; reach: number | null; initialY: number }[]
}
export type Query = { sha256: string; size: number; brief: string; picks: Picks | null }
type Position = [number, number]
export type Pair = {
  end: End
  windows: (Position | null)[]
  usable: boolean
  permitted: boolean
  gap: number | null
  intersection: Position | null
  moves: number | null
}
export type Report = {
  format: string
  query: Query
  intent: {
    ordered: boolean
    names: (string | null)[]
    owners: Owner[]
    route: 'open' | 'once' | 'split' | 'relocate'
    limits: FirstReport['requirements']
  }
  tasks: FirstReceipt[]
  advice: {
    ends: Pair[]
    route: 'choose' | 'incompatible' | 'blocked' | 'datum' | 'split' | 'relocate'
    commonSide: boolean | null
    owners: Owner[]
  }
}
type Receipt = { report: Report; fingerprint: string }
export type Preview = Receipt &
  Pick<ProposalView, 'workpiece' | 'data' | 'result'> & {
    scenes: Pick<ProposalView, 'placed' | 'centered' | 'stop'>[]
  }
export type Request = {
  operation: string
  base: Ref | null
  query: Query
  expected: string
  axis: string
  basis: string
  title: string
  reason: string
  decision: Choice
  duties: { target: string; end: string; owner: Owner; link: Ref | null }[]
}
export type Summary = {
  ref: Ref
  series: string
  revision: number
  created: string
  title: string
  source: string
  decision: Choice
  owners: Owner[]
  targets: string[]
}
export type Page = { items: (Summary | { unavailable: string })[]; more: boolean }
export type Board = Summary & {
  change?: Archive
  form: Request
  proof: Receipt
  links: (Ref | null)[]
  latest: Ref & { revision: number }
  stations: ({ item: Edition; latest: Ref & { revision: number } } | null)[]
}
export const labels: Record<Choice, string> = {
  split: '分工位',
  relocate: '同工位换位',
  partial: '待补分工',
}
export const sameRef = (a?: Ref | null, b?: Ref | null) => a?.id === b?.id && a?.seal === b?.seal
export function route(owners: Owner[]): Choice {
  return !owners[0] || !owners[1] ? 'partial' : owners[0] === owners[1] ? 'relocate' : 'split'
}
export function compatible(item: Edition, task: FirstReport) {
  return (
    item.fingerprint === task.chosen?.fixed &&
    !item.issues.length &&
    item.land === task.target?.name &&
    item.datum === task.chosen?.end.name &&
    item.dependencies.files['workpiece.step'] === task.query.sha256 &&
    item.location.targetKey === task.target?.key &&
    item.location.endKey === task.chosen.end.key &&
    item.location.midY === task.chosen.y &&
    item.report.reach === task.chosen.reach
  )
}
function requireMatch(value: unknown) {
  if (!value) throw Error('测量分工、原件与工位版本不一致，请重新核对。')
}
function queryMatch(a: Query, b: Query) {
  return (
    a.brief === b.brief &&
    a.sha256 === b.sha256 &&
    a.size === b.size &&
    a.picks?.basis === b.picks?.basis &&
    a.picks?.side === b.picks?.side &&
    [0, 1].every((i) => {
      const x = a.picks?.installations?.[i],
        y = b.picks?.installations?.[i]
      return (
        a.picks?.targets[i] === b.picks?.targets[i] &&
        x?.side === y?.side &&
        x?.reach === y?.reach &&
        x?.initialY === y?.initialY
      )
    })
  )
}
export function verifyProposal(result: Receipt, q: Query) {
  const { report: r } = result
  const { advice: a, intent: t } = r
  requireMatch(
    /^[a-f0-9]{64}$/.test(result.fingerprint) &&
      r.format === 'cad-design/M12-duties-1' &&
      queryMatch(r.query, q) &&
      r.tasks.length === 2 &&
      t.names.length === 2 &&
      t.owners.length === 2 &&
      a.owners.length === 2
  )
  const [x, y] = r.tasks.map((v) => v.report)
  for (const [i, s] of [x, y].entries()) {
    requireMatch(
      x.basis === s.basis &&
        s.query.sha256 === q.sha256 &&
        s.query.size === q.size &&
        x.axis === s.axis &&
        x.station === s.station &&
        (!t.names[i] || s.target?.name === t.names[i]) &&
        (!t.owners[i] || t.owners[i] === a.owners[i])
    )
    const position = q.picks?.installations?.[i]
    if (position)
      requireMatch(
        position.side === s.chosen?.end.side &&
          (position.reach == null || position.reach === s.chosen?.reach)
      )
    if (q.picks)
      requireMatch(
        q.picks.basis === s.basis &&
          (!q.picks.targets[i] || s.target?.key === q.picks.targets[i]) &&
          (!q.picks.side || s.chosen?.end.side === q.picks.side || !s.chosen)
      )
  }
  if (!x.target || !y.target) {
    requireMatch(a.route === 'choose' && !a.ends.length)
    return
  }
  requireMatch(x.target.key !== y.target.key && a.ends.length === 2)
  for (const [k, e] of a.ends.entries()) {
    const p = x.alternatives[k],
      v = y.alternatives[k]
    requireMatch(
      p.end.key === e.end.key &&
        v.end.key === e.end.key &&
        e.permitted === (!x.requirements.side || x.requirements.side === e.end.side) &&
        e.usable === (!p.issues.length && !v.issues.length) &&
        JSON.stringify(e.windows) === JSON.stringify([p.window, v.window])
    )
    if (e.usable) {
      const [l, h] = p.window!,
        [m, n] = v.window!
      const gap = Math.max(l, m) - Math.min(h, n)
      requireMatch(
        gap > 0 &&
          e.intersection === null &&
          e.gap != null &&
          Math.abs(e.gap - gap) < 1e-7 &&
          e.moves != null &&
          Math.abs(Math.abs(p.y! - v.y!) - e.moves) < 1e-7
      )
    } else requireMatch(e.gap === null && e.moves === null)
  }
  if (x.outcome === 'blocked' || y.outcome === 'blocked') requireMatch(a.route === 'blocked')
  else if (t.route === 'once') requireMatch(a.route === 'incompatible')
  else {
    requireMatch(a.commonSide === (x.chosen!.end.key === y.chosen!.end.key))
    if (a.route === 'datum') requireMatch(!a.commonSide)
    else requireMatch(route(a.owners) === a.route && (t.route === 'open' || t.route === a.route))
  }
}
export function problem(r: Report, owners: Owner[], pending = false) {
  if (!owners.some(Boolean)) return '至少确认一项分工。'
  if (r.intent.owners.some((v, i) => v && v !== owners[i] && !(pending && !owners[i])))
    return '分工与委托不同，请先核对原文。'
  const choice = route(owners)
  if (choice !== 'partial' && r.intent.route !== 'open' && r.intent.route !== choice)
    return '分工方式与委托不符。'
  if (choice === 'relocate' && !r.advice.commonSide)
    return '两个定位端不同。请先统一定位端或分工位研究。'
  return ''
}
export function approval(
  x: Receipt,
  owners: Owner[],
  links: (Ref | null)[],
  title: string,
  reason: string,
  base: Ref | null
): Request {
  const r = x.report
  const msg = problem(r, owners)
  if (msg) throw Error(msg)
  requireMatch(
    ['split', 'relocate'].includes(r.advice.route) &&
      title.trim() &&
      reason.trim() &&
      owners.length === 2
  )
  return {
    operation: crypto.randomUUID(),
    base,
    query: r.query,
    expected: x.fingerprint,
    axis: r.tasks[0].report.axis,
    basis: r.tasks[0].report.basis,
    title: title.trim(),
    reason: reason.trim(),
    decision: route(owners),
    duties: r.tasks.map(({ report: t }, i) => ({
      target: t.target!.key,
      end: t.chosen!.end.key,
      owner: owners[i],
      link: owners[i] ? links[i] : null,
    })),
  }
}
export function verifyBoard(b: Board, id: string, cmd?: Request) {
  const f = b.form
  verifyProposal(b.proof, f.query)
  requireMatch(
    id === b.ref.id &&
      id === f.operation &&
      b.latest.revision >= b.revision &&
      (b.latest.revision !== b.revision || sameRef(b.latest, b.ref)) &&
      b.title === f.title &&
      b.source === f.query.sha256 &&
      f.expected === b.proof.fingerprint &&
      b.decision === f.decision &&
      route(b.owners) === b.decision &&
      !problem(b.proof.report, b.owners, !!b.change) &&
      b.stations.length === 2 &&
      b.links.length === 2 &&
      f.duties.length === 2 &&
      (['split', 'relocate'].includes(b.proof.report.advice.route) ||
        (b.change && b.decision === 'partial' && b.proof.report.advice.route === 'blocked'))
  )
  if (cmd)
    requireMatch(
      cmd.operation === id &&
        cmd.title === f.title &&
        cmd.reason === f.reason &&
        cmd.expected === f.expected &&
        sameRef(cmd.base, f.base) &&
        queryMatch(cmd.query, f.query)
    )
  b.stations.forEach((row, i) => {
    const t = b.proof.report.tasks[i].report,
      d = f.duties[i]
    requireMatch(
      d.owner === b.owners[i] &&
        b.targets[i] === t.target?.name &&
        d.target === t.target?.key &&
        d.end === t.chosen?.end.key &&
        f.axis === t.axis &&
        f.basis === t.basis &&
        !!row === !!d.owner &&
        (!row || t.outcome === 'ready') &&
        sameRef(row?.item.ref, b.links[i]) &&
        (!d.link || sameRef(d.link, b.links[i]))
    )
    if (cmd) requireMatch(cmd.duties[i].owner === d.owner && sameRef(cmd.duties[i].link, d.link))
    if (row)
      requireMatch(
        compatible(row.item, t) &&
          row.latest.revision >= row.item.revision &&
          (row.latest.revision !== row.item.revision || sameRef(row.latest, row.item.ref))
      )
  })
}
