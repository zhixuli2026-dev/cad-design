import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  focus,
  initial,
  match,
  numbers,
  offset,
  pathRange,
  proposed,
  releaseKey,
  same,
  verifyEdition,
  verifyRead,
  withHold,
} from '../src/holdingStudy.ts'

const j = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v054/service/journal.json', import.meta.url), 'utf8')
)
const { initial: proof, parent, mechanical, first, previous, second, tests } = j
const q = initial(parent.ref)
const detail = {
  fingerprint: parent.form.expected,
  report: {
    spec: parent.form.spec,
    meter: proof.report.meter,
    review: mechanical.form.spec.review,
    states: proof.report.states.map((s) => ({
      diameter: s.diameter,
      path: { sign: s.interface.side },
      land: s.interface.land,
      datum: s.interface.datum,
      slack: s.interface.slack,
      reach: s.interface.reach,
    })),
  },
}
function answer(p = proof, record = first) {
  const layers = Object.fromEntries(
    p.report.states.map((s) => [
      String(s.diameter),
      Object.fromEntries(
        ['base', 'yoke', 'shaft', 'seat', 'head', 'carrier', 'jaw', ...Object.keys(s.geometry)].map(
          (k) => [k, {}]
        )
      ),
    ])
  )
  return structuredClone({ parent, mechanical, record, preview: { ...p, views: layers, reused: [] } })
}
test('read source, historical editions, blocked trials and changed proposal', () => {
  assert.deepEqual(proof.report.spec, q)
  verifyRead(answer(proof, null), parent, detail, { identity: null })
  verifyRead(answer(proof, previous), parent, detail, { identity: first.ref.id })
  verifyRead(answer(tests.changed, second), parent, detail, { identity: null })
  for (const p of Object.values(tests))
    verifyRead(answer(p), parent, detail, { spec: p.report.spec, base: first.ref })
})
test('never silently round typed drives', () => {
  for (const v of ['2.01', '1.9', '11', ' 5', '', '0', '+8', 'NaN', '5.', '1e1', 'Infinity', '2,5']) {
    assert.equal(typeof numbers(q, v, '8'), 'string')
    assert.equal(typeof numbers(q, '8', v), 'string')
  }
  assert.ok(same(q, numbers(q, '8.0', '8')))
  assert.equal(numbers(q, '2', '10').release20, 2)
  assert.equal(releaseKey(32), 'release32')
  assert.ok(!match(first.ref, second.ref))
  assert.ok(!same(q, { ...q, release32: 3 }))
})
test('nested address keeps blank open vs parent-only navigation distinct', () => {
  assert.equal(withHold('?mount=a', null), '?mount=a')
  assert.equal(withHold('?mount=a', ''), '?mount=a&hold=')
  assert.equal(withHold('?mount=a', 'x&y'), '?mount=a&hold=x%26y')
})
test('two axes, hand reversal and clamped slider', () => {
  const s = tests.short.report.states[0]
  assert.deepEqual(pathRange(s), { min: 1, max: 54 })
  assert.deepEqual(offset(s, 0), { y: 1, z: 2 })
  assert.deepEqual(offset(s, 3), { y: 3, z: 2 })
  assert.deepEqual(offset(s, 6), { y: 6, z: 2 })
  assert.deepEqual(offset(s, 7.2), { y: 6, z: 3.2 })
  assert.deepEqual(offset(s, 92), { y: 6, z: 50 })
  assert.equal(offset({ ...s, interface: { ...s.interface, side: -1 } }, 6).y, -6)
  const upper = tests.upper.report.states[0]
  assert.deepEqual(pathRange(upper), { min: 0, max: 2 })
  assert.deepEqual(offset(upper, 1), { y: 0, z: 1 })
})
test('correct the selected batch without changing the other drive', () => {
  for (const key of ['short', 'secondOnly', 'upper', 'tool', 'top', 'end']) {
    const r = tests[key].report,
      s = r.states.find((t) => t.issues.length)
    assert.deepEqual(proposed(r.spec, s.issues[0], s), q)
  }
  const trial = { ...q, release20: 3, release32: 7.3 }
  assert.deepEqual(proposed(trial, 'end', tests.short.report.states[0]), { ...trial, release20: 8 })
  assert.equal(focus(tests.upper.report.states[0]).travel, 2)
  assert.equal(focus(tests.tool.report.states[0]).mode, 'tools')
  assert.equal(focus(tests.short.report.states[0]).travel, 4)
})
test('pinned save and base have to match', () => {
  verifyEdition(first, first.form)
  verifyEdition(previous, first.form)
  verifyEdition(second, second.form)
  assert.throws(() => verifyEdition(first, second.form))
  assert.throws(() => verifyEdition(first, { ...first.form, note: '另一方案' }))
  assert.throws(() => verifyEdition({ ...first, revision: 2 }))
  assert.throws(() => verifyRead(answer(), parent, detail, { identity: second.ref.id }))
  assert.throws(() => verifyRead(answer(), parent, detail, { spec: q, base: second.ref }))
  assert.throws(() => verifyRead(answer(proof, previous), parent, detail, { spec: q, base: first.ref }))
})
for (const [name, change] of [
  ['digest', (d) => (d.preview.fingerprint = '0'.repeat(64))],
  ['parent', (d) => (d.parent.sha256 = '0'.repeat(64))],
  ['mechanical', (d) => (d.mechanical.ref.seal = 'c'.repeat(64))],
  ['production', (d) => (d.preview.report.production = true)],
  ['pending', (d) => (d.preview.report.pending = [])],
  ['meter', (d) => (d.preview.report.meter.currentMargin = 1)],
  ['history', (d) => (d.record.form.spec.driver = 14)],
  ['mixed drives', (d) => (d.preview.report.states[1].path.release = 5)],
  ['mirrored end', (d) => (d.preview.report.states[1].interface.side = -1)],
  ['land', (d) => (d.preview.report.states[0].interface.land = 'L4')],
  ['tool', (d) => (d.preview.report.states[0].work.tool.gap = 0)],
  ['beam', (d) => (d.preview.report.states[0].work.beams[1].gap = 0.1)],
  ['motion', (d) => (d.preview.report.states[1].path.sweep[0].gap = 0.1)],
  ['incorrect first contact', (d) => (d.preview.report.states[1].path.first = 5)],
  ['missing bridge', (d) => delete d.preview.views['32'].bridge],
  ['old screw', (d) => (d.preview.views['20'].bolt0 = {})],
  ['missing driver', (d) => delete d.preview.views['32'].capTool1],
  ['invalid reuse', (d) => (d.preview.reused = [20, 20])],
])
  test('reject inconsistent ' + name, () => {
    const data = answer()
    change(data)
    assert.throws(() => verifyRead(data, parent, detail, { identity: null }))
  })
test('failed path cannot be presented as success', () => {
  const d = answer(tests.short)
  d.preview.report.issues = []
  d.preview.report.states[0].issues = []
  assert.throws(() => verifyRead(d, parent, detail, { spec: tests.short.report.spec, base: first.ref }))
})

const right = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v054/step/web/journal.json', import.meta.url), 'utf8')
)
const stepped = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v054/step/web/accepted.json', import.meta.url), 'utf8')
)
const atStep = {
  fingerprint: right.parent.form.expected,
  report: {
    spec: right.parent.form.spec,
    meter: right.blocked.report.meter,
    review: right.mechanical.form.spec.review,
    states: right.blocked.report.states.map((s) => ({
      diameter: s.diameter,
      path: { sign: s.interface.side },
      land: s.interface.land,
      datum: s.interface.datum,
      slack: s.interface.slack,
      reach: s.interface.reach,
    })),
  },
}
function confirmStep(data) {
  const body = answer(data, null)
  verifyRead({ ...body, parent: right.parent, mechanical: right.mechanical }, right.parent, atStep, {
    base: null,
    spec: stepped.report.spec,
  })
}
test('changing the contact diameter needs a new trial and a request for that exact batch', () => {
  const old = right.blocked.report.spec
  const spec = proposed(old, 'land', right.blocked.report.states[1])
  assert.deepEqual(spec, stepped.report.spec)
  assert.deepEqual(proposed(old, 'land', right.blocked.report.states[0]), old)
  assert.ok(!same(old, spec))
  const rejected = answer(right.blocked, null)
  verifyRead({ ...rejected, parent: right.parent, mechanical: right.mechanical }, right.parent, atStep, {
    identity: null,
  })
  confirmStep(stepped)
  assert.throws(() => confirmStep(right.blocked))
})
for (const field of ['height', 'tipLength', 'edge', 'pad', 'shoulderGap', 'ring', 'missing', 'other']) {
  test('reject wrong stepped-land response ' + field, () => {
    const copy = structuredClone(stepped)
    const [small, big] = copy.report.states
    if (field === 'pad') big.interface.pad = null
    else if (field === 'shoulderGap') big.work.shoulderGap = 0.45
    else if (field === 'ring') big.interface.step.ring[2] = 16
    else if (field === 'missing') delete big.interface.step
    else if (field === 'other') small.interface.step = big.interface.step
    else big.interface.step[field] += 0.1
    assert.throws(() => confirmStep(copy))
  })
}
