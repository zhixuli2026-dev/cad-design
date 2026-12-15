import { test } from 'node:test'
import { strict as assert } from 'node:assert'
import { readFileSync } from 'node:fs'
import { checked, saved, parse, raw, state, same } from '../src/metrologyStudy.ts'

const j = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v055/service/journal.json', import.meta.url), 'utf8')
)
const first = j.first,
  parent = j.parent,
  initial = j.initial,
  r = initial.report,
  q = r.spec
const assembly = {
  fingerprint: parent.form.expected,
  report: {
    spec: { mount: j.mount.ref },
    mechanism: j.mechanical.ref,
    review: j.review.ref,
    meter: r.source.meter,
    states: r.states.map((b) => ({
      diameter: b.diameter,
      interface: { side: b.side, land: b.land, datum: b.datum },
      work: { beams: b.lines },
    })),
  },
}
const open = {
  parent,
  record: null,
  outdated: false,
  preview: initial,
  advice: { kind: 'edit', changed: [], affected: [], reply: '' },
}
const call = (d, req = { identity: null }) => checked(d, parent, assembly, req)
test('Open the issued basis and each saved hypothesis without promotion', () => {
  call(open)
  const previous = { ...open, record: j.previous }
  call(previous, { identity: first.ref.id })
  assert.throws(() => call(previous, { identity: j.second.ref.id }))
  saved(j.second, j.second.form)
  assert.throws(() => saved(j.second, { ...j.second.form, base: null }))
  assert.throws(() => saved(j.second, { ...j.second.form, note: '批准' }))
})
test('Reconcile all requests with the selected cell, clipped endpoints and source', () => {
  for (const a of Object.values(j.tests)) {
    const req = { intent: a.intent || '', base: first.ref, spec: a.intent ? q : a.proof.report.spec }
    const d = { ...open, record: first, preview: a.proof, advice: a.advice }
    call(d, req)
    assert.throws(() => call({ ...d, outdated: true }, req))
    assert.throws(() => call(d, { ...req, base: null }))
  }
})
test('Round trip decimal entries and keep the edge separate from coverage', () => {
  const x = raw(j.tests.edge.proof.report.spec)
  const p = parse(x, parent.ref)
  assert.ok(same(p, j.tests.edge.proof.report.spec))
  assert.equal(state(0.000001), 'edge')
  assert.equal(state(-0.000001), 'edge')
  assert.equal(state(-0.00000101), 'outside')
  assert.equal(state(0.00000101), 'inside')
  for (const invalid of [
    { root20: '19.0' },
    { root32: '' },
    { p01far: '3' },
    { p02near: '-1' },
    { p02far: 'abc' },
    { p01near: '1e-6' },
    { reserve: '0.0001' },
    { reserve: '0.6' },
    { p02near: '6.1234567' },
  ])
    assert.equal(typeof parse({ ...x, ...invalid }, parent.ref), 'string')
})
for (const [what, edit] of Object.entries({
  'numeric origin': (r) => (r.states[0].lines[0].origin[2] = 62),
  'reversed rays': (r) => r.states[1].lines.reverse(),
  'unrelated support': (r) => (r.source.mount.seal = 'e'.repeat(64)),
  'wrong range': (r) => (r.states[0].lines[0].candidate.net.margin = 1),
  approvals: (r) => (r.qualified = true),
  'pending release': (r) => r.pending.pop(),
  'changed half-angle': (r) => (r.states[0].chain.poses.far.beta = 55),
  'axis and diameter counted twice': (r) => (r.states[1].chain.poses.near.contributions[0] *= 2),
  'hidden negative': (r) => (r.coverage = 'inside'),
  'incorrect equal shift': (r) => (r.shiftFits = true),
  'one sacrificed batch': (r) => (r.recommend[1].span[0] = 6.2),
  'wrong limiting line': (r) => (r.selected.diameter = 32),
  'unrelated edit': (r) => r.modified.push(32),
  'wrong radial cut': (r) => (r.states[1].lines[1].point[0] += 0.1),
  'lost clearance': (r) => (r.states[0].lines[0].gap = 0),
}))
  test('Reject ' + what, () => {
    const d = structuredClone(open)
    edit(d.preview.report)
    assert.throws(() => call(d))
  })
test('A guarded request or single line change cannot silently change both', () => {
  const a = j.tests.reserve,
    d = { ...open, record: first, preview: a.proof, advice: a.advice }
  for (const kind of ['guard', 'window', 'clarify', 'root']) {
    assert.throws(() =>
      call({ ...d, advice: { ...a.advice, kind } }, { base: first.ref, spec: q, intent: '直接放行' })
    )
  }
})
