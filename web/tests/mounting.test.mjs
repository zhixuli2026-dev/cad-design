import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  aim,
  initial,
  match,
  numbers,
  proposed,
  same,
  verifyEdition,
  verifyRead,
} from '../src/mountingStudy.ts'

const journal = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v053/service/journal.json', import.meta.url), 'utf8')
)
const { parent, initial: proof, first, second, previous, tests } = journal
const q = initial(parent.ref)
const detail = {
  fingerprint: parent.form.expected,
  report: {
    states: proof.report.states.map((s) => ({
      diameter: s.diameter,
      joint: { sign: -s.path.sign, land: s.land, datum: s.datum },
      axial: { reach: s.reach, slack: s.slack },
    })),
  },
}
function answer(p = proof, record = first) {
  const keys = ['seat', 'head', 'jaw', 'base', 'table', 'shaft', 'neighbor', 'carrier', 'A', 'B']
  const meshes = (ks) => Object.fromEntries(ks.map((k) => [k, {}]))
  return structuredClone({
    parent,
    record,
    preview: {
      ...p,
      items: meshes(['yoke', ...[0, 1, 2, 3].flatMap((i) => ['driver' + i, 'shoe' + i, 'bolt' + i])]),
      views: { 20: meshes(keys), 32: meshes(keys) },
    },
  })
}
test('initial proposal, study and history contain the same original assemblies', () => {
  assert.deepEqual(q, proof.report.spec)
  verifyRead(answer(proof, null), parent, detail, { identity: null })
  verifyRead(answer(proof, previous), parent, detail, { identity: first.ref.id })
  verifyRead(answer(tests.changed, second), parent, detail, { identity: null })
  for (const p of Object.values(tests))
    verifyRead(answer(p), parent, detail, { spec: p.report.spec, base: first.ref })
})
test('unapplied text cannot be implicitly rounded or committed', () => {
  for (const v of ['', ' 14', '14.12', '1e1', '12.', '-1', '9.9', '23', 'Infinity'])
    assert.equal(typeof numbers(q, v, '0'), 'string')
  for (const e of ['', '0.0601', '-0.01', '0.301', '0,09', '1', '0.1 '])
    assert.equal(typeof numbers(q, '12', e), 'string')
  assert.ok(same(numbers(q, '16.0', '0.060'), q))
  assert.equal(numbers(q, '10', '0').lift, 10)
  assert.equal(numbers(q, '22', '0.300').error, 0.3)
  assert.ok(!match(parent.ref, null))
  assert.ok(!same(q, { ...q, mechanism: first.ref }))
})
test('focus the first offending part and preserve measured hole pitch through suggestions', () => {
  const result = (name) => aim(tests[name].report)
  assert.deepEqual(result('low'), { mode: 'path', travel: 25 })
  assert.deepEqual(result('high'), { mode: 'path', travel: 33 })
  assert.equal(result('single').mode, 'datum')
  assert.equal(result('both').mode, 'tools')
  assert.equal(result('changed').mode, 'work')
  for (const [key, p] of Object.entries(tests)) {
    const next = proposed(p.report.spec, p.report.issues)
    assert.equal(next.error, p.report.spec.error)
    assert.equal(next.drive, key === 'changed' ? 'paired' : 'sequential')
    assert.equal(next.locators, 'relieved')
    if (['low', 'high', 'full', 'tangent', 'thin'].includes(key)) assert.equal(next.lift, 16.5)
  }
})
test('save response must describe our command and an unambiguous latest edition', () => {
  verifyEdition(first, first.form)
  verifyEdition(second, second.form)
  verifyEdition(previous, first.form)
  assert.throws(() => verifyEdition(first, second.form))
  assert.throws(() => verifyEdition(first, { ...first.form, note: '另一版' }))
  assert.throws(() => verifyEdition({ ...previous, latest: { ...previous.latest, revision: 1 } }))
  assert.throws(() => verifyEdition({ ...second, form: { ...second.form, base: null } }))
  assert.throws(() => verifyRead(answer(), parent, detail, { identity: second.ref.id }))
  assert.throws(() => verifyRead(answer(), parent, detail, { spec: q, base: second.ref }))
  assert.throws(() =>
    verifyRead(answer(), parent, detail, { spec: { ...q, lift: 11 }, base: first.ref })
  )
})
const bad = [
  ['source', (d) => (d.parent.sha256 = '0'.repeat(64))],
  ['record', (d) => (d.record.form.spec.error = 0.1)],
  ['version', (d) => (d.preview.fingerprint = 'unsealed')],
  ['approval', (d) => (d.preview.report.production = true)],
  ['pending', (d) => (d.preview.report.pending = [])],
  ['pose', (d) => (d.preview.report.states[1].path.sign = -1)],
  ['datum', (d) => (d.preview.report.states[0].datum = 'F2')],
  ['axial position', (d) => (d.preview.report.states[0].reach += 1)],
  ['clearance', (d) => (d.preview.report.states[1].path.checks[0].clearance += 1)],
  ['stroke', (d) => (d.preview.report.states[1].path.checks[1].span[0] = 20)],
  ['two tools', (d) => (d.preview.report.drivers.gap = 3)],
  ['fit', (d) => (d.preview.report.location.alternatives.relieved.reserve = -0.1)],
  ['contacts', (d) => d.preview.report.states[1].work.contacts.pop()],
  ['missing seat', (d) => delete d.preview.views[20].seat],
  ['missing driver', (d) => delete d.preview.items.driver2],
]
for (const [key, change] of bad)
  test('reject mismatched ' + key, () => {
    const data = answer()
    change(data)
    assert.throws(() => verifyRead(data, parent, detail, { identity: null }))
  })
test('a failed path stays failed until rebuilt', () => {
  const data = answer(tests.low)
  data.preview.report.issues = []
  assert.throws(() => verifyRead(data, parent, detail, { spec: tests.low.report.spec, base: first.ref }))
})
