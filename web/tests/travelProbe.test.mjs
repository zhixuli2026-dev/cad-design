import test from 'node:test'
import assert from 'node:assert/strict'
import { travelProbe } from '../src/travelProbe.ts'

const sample = {
  offset: 40,
  terminal: true,
  travel: {
    status: 'fail',
    where: 'inside',
    distance: 40,
    at: 20,
    start: 13,
    required: 1,
    reserve: 1e-6,
  },
}
const rows = [{ offset: 0 }, sample]
test('The measured starting gap yields an interior trial, never a verdict', () => {
  assert.deepEqual(travelProbe(rows, null, null), { distance: 6, spare: 12, at: 20, target: 40 })
  assert.equal(travelProbe(rows, null, 1), undefined)
  assert.equal(travelProbe(rows, '4', null), undefined)
  assert.equal(travelProbe([...rows, { offset: 6 }], null, null), undefined)
})
test('No suggestion on start conflict, ambiguous range or bad terminal', () => {
  for (const diff of [
    { where: 'start' },
    { where: 'finish' },
    { start: 1 },
    { start: 1.0000002 },
    { status: 'review' },
    { at: 0 },
  ]) {
    assert.equal(
      travelProbe([{ ...sample, travel: { ...sample.travel, ...diff } }], null, null),
      undefined
    )
  }
  assert.equal(travelProbe([{ ...sample, terminal: false }], null, null), undefined)
  assert.equal(travelProbe([{ offset: 0 }], null, null), undefined)
})
