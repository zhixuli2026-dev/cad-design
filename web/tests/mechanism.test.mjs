import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { axialImpact, checkDetail, checkDetailRecord, mm } from '../src/batchStudy.ts'

const read = (folder) =>
  JSON.parse(
    readFileSync(
      new URL('../../docs/evidence/data/v051/' + folder + '/journal.json', import.meta.url),
      'utf8'
    )
  )
const { first, second, previous, separate, limit, blocked, original, replacement } = read('service')

test('open exact review and retrieve immutable prior and current mechanical editions', () => {
  for (const label of ['service', 'cpu', 'gl', 'transfer']) {
    const j = read(label)
    for (const r of [j.first, j.second, j.third, j.previous, j.split].filter(Boolean)) {
      checkDetailRecord(r, r.form.expected, r.form)
    }
  }
  checkDetail(limit, limit.report.spec, original)
  checkDetail(blocked, blocked.report.spec, original)
  checkDetail(separate, separate.report.spec, replacement)
})

test('live shared preview chooses limiting ray across both changed states', () => {
  const predicted = axialImpact(limit.report, { common: 7 })
  assert.equal(predicted.diameter, 32)
  assert.equal(predicted.cause, 'P02')
  assert.equal(predicted.position, 5)
  assert.equal(predicted.slack, 1.35)
  assert.equal(predicted.before, 1.675)
  for (const common of [5, 8.35]) {
    const margin = axialImpact(limit.report, { common }).slack
    assert.equal(Math.abs(margin), 0)
    assert.equal(mm(margin), '0')
  }
  assert.ok(axialImpact(limit.report, { common: 8.351 }).slack < 0)
})
test('unchanged tighter part cannot steal focus from the part being redesigned', () => {
  const changed = axialImpact(separate.report, { 20: 16.75, 32: 6.675 })
  assert.equal(changed.index, 1)
  assert.equal(changed.diameter, 20)
  assert.equal(changed.cause, 'P01')
  assert.equal(changed.position, -4.75)
  assert.equal(changed.slack, 2.5)
  assert.equal(changed.before, 2.675)
})
test('a split design has no shared parameter and belongs to another review', () => {
  assert.throws(() => checkDetail(separate, separate.report.spec, original))
  assert.throws(() =>
    checkDetail(separate, { ...separate.report.spec, drives: { common: 7 } }, replacement)
  )
  assert.throws(() => checkDetail(limit, blocked.report.spec, original))
})
for (const [name, mutate] of Object.entries({
  production: (r) => (r.production = true),
  pending: (r) => (r.pending = []),
  origin: (r) => (r.origin = '0'.repeat(64)),
  decision: (r) => (r.head.outcome = 'conditional'),
  quantity: (r) => (r.inventory.screwCount = 4),
  checked: (r) => (r.mechanical = 'blocked'),
  binding: (r) => (r.groups.common.uses = [32]),
  limits: (r) => (r.groups.common.limits[1] = 8.351),
  fixed: (r) => (r.groups.common.frozen = true),
  selected: (r) => r.states.reverse(),
  basis: (_, s) => (s.axial.request.trial.basis = '0'.repeat(64)),
  side: (_, s) => (s.joint.sign = 1),
  datum: (_, s) => (s.joint.datum = 'F4'),
  drive: (_, s) => (s.axial.reach = 7),
  shift: (_, s) => (s.axial.position += 0.1),
  slack: (_, s) => (s.axial.slack += 0.001),
  hit: (_, s) => (s.axial.poses[0].rays[0].hit = 'other'),
  point: (_, s) => (s.axial.poses[0].rays[0].point[0] += 0.5),
  support: (_, s) => (s.axial.poses[1].support.state = 'edge'),
  check: (_, s) => s.joint.checks.pop(),
  path: (_, s) => s.joint.path.pop(),
  gap: (_, s) => (s.checks.tools.gap = 0.499),
  contact: (_, s) => (s.checks.endContact.status = 'separate'),
  screws: (_, s) => s.checks.installed.screws.pop(),
}))
  test('reject mismatched assembly ' + name, () => {
    const proposal = structuredClone(limit)
    mutate(proposal.report, proposal.report.states[0])
    assert.throws(() => checkDetail(proposal, limit.report.spec, original), /机械装配/)
  })
test('two tools may only report overlap when no installation was accepted', () => {
  for (const edit of [
    (s) => (s.checks.tools.volume = 0),
    (s) => (s.joint.issues = []),
    (s) => (s.checks.installed = limit.report.states[0].checks.installed),
  ]) {
    const p = structuredClone(blocked)
    edit(p.report.states[0])
    assert.throws(() => checkDetail(p, blocked.report.spec, original))
  }
})
test('receipt is bound to the command, edition and envelope seal', () => {
  for (const r of [
    { ...first, revision: 2 },
    { ...first, sha256: '' },
    { ...second, latest: first.latest },
    { ...previous, latest: { ...previous.latest, id: first.ref.id } },
    { ...first, latest: { ...first.latest, seal: second.ref.seal } },
  ])
    assert.throws(() => checkDetailRecord(r, r.form.expected))
  assert.throws(() => checkDetailRecord(first, second.form.expected))
  assert.throws(() =>
    checkDetailRecord(first, first.form.expected, { ...first.form, note: 'different review' })
  )
})
