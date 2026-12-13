import test from 'node:test'
import assert from 'node:assert/strict'
import { rangeTrial } from '../src/rangeTrial.ts'
const a = {
  offset: 0,
  mechanical: false,
  sight: { status: 'pass', selected: 0, samples: [{ status: 'pass', reason: 'hit', at: 0 }] },
}
const b = {
  offset: 6,
  mechanical: true,
  sight: { status: 'fail', selected: 0, samples: [{ status: 'fail', reason: 'long', at: 0 }] },
}
test('A short intermediate position requires a new solve', () => {
  assert.deepEqual(rangeTrial([a, b], null, null), { offset: 3, low: 0, high: 6 })
  assert.equal(rangeTrial([a, b], '2', null), undefined)
  assert.equal(rangeTrial([a, b], null, 1), undefined)
})
test('No implied range repair for obstruction or an unrepresentable midpoint', () => {
  for (const reason of ['below', 'blocked', 'parallel', 'edge', 'unproven']) {
    const bad = { ...b, sight: { ...b.sight, samples: [{ reason, at: 0, status: 'fail' }] } }
    assert.equal(rangeTrial([a, bad], null, null), undefined)
  }
  assert.equal(rangeTrial([a, { ...b, offset: 0.0000001 }], null, null), undefined)
  assert.equal(rangeTrial([{ ...a, mechanical: true }, b], null, null), undefined)
})
