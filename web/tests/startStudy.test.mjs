import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { assertCreated, assertEdition, assertPlan } from '../src/recordStudy.ts'
import { initial, inquiry, startCommand } from '../src/startStudy.ts'

const {
  cases,
  versions: [first, next],
} = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v041/chain.json', import.meta.url), 'utf8')
)
const r = cases.final.report
const file = {
  sha256: r.query.sha256,
  raw: new Blob([readFileSync(new URL('../../docs/evidence/data/v041/C.step', import.meta.url))]),
}

test('measurement request binds optional controls to this upload', () => {
  const brief = ' ' + r.query.brief + ' '
  assert.deepEqual(inquiry(file, { ...initial, brief }), cases.choose.report.query)
  const controls = { ...initial, brief, target: r.target.key, reach: '17.200' }
  assert.deepEqual(inquiry(file, controls, r.basis), r.query)
  assert.throws(() => inquiry(file, controls))
  for (const reach of ['3.999', '20.1', '4.0001', '1e1', '17mm', '17,2', 'NaN'])
    assert.throws(() => inquiry(file, { ...controls, reach }, r.basis))
  for (const tool of ['10.9', '18.001', '15.1111', '0x0c'])
    assert.throws(() => inquiry(file, { ...controls, tool }, r.basis))
})

test('choice and blocked requests have no create command', () => {
  for (const key of ['choose', 'blockedSide', 'short', 'clash', 'tools', 'locked'])
    assert.throws(() => startCommand(cases[key], 't', 'r', ''))
  assert.throws(() =>
    startCommand(
      { ...cases.final, report: { ...r, chosen: { ...r.chosen, geometry: null } } },
      't',
      'r',
      ''
    )
  )
})

function approved() {
  const cmd = startCommand(cases.final, ' ' + first.title, ' ' + first.reason, first.todo + ' ')
  return { ...cmd, operation: first.ref.id }
}
test('first approval seals the two faces and a separate operation', () => {
  const cmd = approved()
  assert.deepEqual(cmd.confirm, { basis: r.basis, target: r.target.key, end: r.chosen.end.key })
  assert.equal(cmd.decision, 'create')
  assertCreated(first, cmd, cases.final)
  assertEdition(next, next.ref.id)
  assert.notEqual(
    startCommand(cases.final, 't', 'r', '').operation,
    startCommand(cases.final, 't', 'r', '').operation
  )
  for (const patch of [
    { title: 'other' },
    { operation: next.ref.id },
    { reason: 'wrong' },
    { todo: 'wrong' },
    { axis: 'X' },
    { expected: cases.proposal.fingerprint },
    { query: cases.tools.report.query },
    { confirm: { ...cmd.confirm, target: r.choices[0].key } },
  ])
    assert.throws(() => assertCreated(first, { ...cmd, ...patch }, cases.final))
})
test('a revision, hidden parent, wrong source or swapped proposal cannot pass for this first edition', () => {
  for (const patch of [
    { base: next.ref },
    { mode: 'append' },
    { revision: 2 },
    { start: cases.proposal },
    { start: cases.locked },
    { start: undefined },
    { start: cases.shifted },
    { series: next.ref.id },
    { location: next.location },
  ])
    assert.throws(() => assertCreated({ ...first, ...patch }, approved(), cases.final))
  assert.throws(() => assertCreated(next, approved(), cases.final))
})

function view() {
  const pose = (offset) => ({
    request: { basis: r.basis, sha256: r.query.sha256, diameter: 32, source: r.source, offset },
    geometry: r.station,
    target: r.target,
    placement: { localCenter: r.center, rotation: r.rotation, center: [0, offset, 60] },
    datum: r.chosen.end,
    support: { state: 'seated' },
    rays: [0, 2].map(() => ({ face: r.target.face, hit: 'target', range: { state: 'inside' } })),
  })
  return structuredClone({
    ...cases.final,
    data: { source: r.source },
    result: { trial: { geometry: r.station } },
    workpiece: {
      sha256: r.query.sha256,
      basis: r.basis,
      source: r.source,
      diameter: 32,
      part: {
        unit: 'mm',
        length: 72,
        axis: r.axis,
        center: r.center,
        rotation: r.rotation,
        lands: r.choices,
        planes: r.alternatives.map((a) => a.end),
      },
    },
    centered: pose(0),
    placed: pose(r.chosen.y),
    stop: {},
  })
}
test('preview must match file, placement, ray faces and support', () => {
  assertPlan(view(), r.query)
  for (const change of [
    (a) => (a.centered.request.offset = 1),
    (a) => (a.workpiece.sha256 = next.dependencies.files['workpiece.step']),
    (a) => (a.workpiece.part.axis = 'X'),
    (a) => (a.workpiece.part.unit = 'in'),
    (a) => (a.workpiece.part.planes = []),
    (a) => (a.result.trial.geometry = 'wrong'),
    (a) => (a.placed.placement.center[1] = 0),
    (a) => (a.placed.rays[0].face = 3),
    (a) => (a.placed.rays[1].range.state = 'outside'),
    (a) => (a.placed.support.state = 'unsupported'),
    (a) => (a.stop = null),
    (a) => (a.placed = null),
  ]) {
    const x = view()
    change(x)
    assert.throws(() => assertPlan(x, r.query))
  }
})
test('reject contradictions even if selected and alternative reports agree', () => {
  for (const change of [
    (a) => (a.requirements.side = 'right'),
    (a) => (a.requirements.land = 'L2'),
    (a) => (a.requirements.reach = 7),
    (a) => (a.chosen.axes[0][1] = 19.5),
    (a) => (a.chosen.slack = 2.1),
    (a) => (a.chosen.extremes[1].hits[1] = 'other'),
    (a) => (a.chosen.geometry.ok = false),
    (a) => (a.chosen.window = [0, 7]),
    (a) => (a.chosen.parent = null),
    (a) => (a.chosen.checks[8].slack = -1),
  ]) {
    const x = view()
    change(x.report)
    x.report.alternatives[0] = structuredClone(x.report.chosen)
    x.report.toolChecks = structuredClone(x.report.chosen.checks)
    assert.throws(() => assertPlan(x, r.query))
  }
})
