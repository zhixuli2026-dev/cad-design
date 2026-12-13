import test from 'node:test'
import assert from 'node:assert/strict'
import { trialBetween } from '../src/trialBetween.ts'

function study() {
  return {
    recommended: null,
    request: { manual: null, deviation: { scope: 'actual' } },
    options: [
      {
        offset: 2,
        deviation: {
          status: 'fail',
          reserve: 1e-6,
          deficit: 0.1999999999999993,
          witness: { status: 'separate' },
        },
      },
      { offset: 2.5, deviation: { status: 'outside', deficit: 0.2 } },
    ],
  }
}
test('offers a new trial strictly inside the remaining interval without editing inputs', () => {
  const plan = study()
  const before = structuredClone(plan)
  assert.equal(trialBetween(plan).offset, 2.25)
  assert.deepEqual(plan, before)
})
test('no suggestion without clear authority, distance witness or space for a new position', () => {
  for (const change of [
    (p) => (p.recommended = 1),
    (p) => (p.request.manual = '2.2'),
    (p) => (p.request.deviation.scope = 'nominal'),
    (p) => (p.options[0].deviation.status = 'review'),
    (p) => (p.options[0].deviation.witness.status = 'contact'),
    (p) => (p.options[1].deviation.deficit = 0.3),
    (p) => (p.options[1].deviation.deficit = 0.29999998),
  ]) {
    const plan = study()
    change(plan)
    assert.equal(trialBetween(plan), undefined)
  }
  assert.equal(trialBetween(), undefined)
})
