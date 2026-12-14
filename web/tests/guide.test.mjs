import { test } from 'node:test'
import assert from 'node:assert/strict'
import { blank, fields, makeTask, sample, linkKey, longest } from '../src/guideData.ts'
const tool = {
  pin: 7,
  shoulder: 3,
  sides: [
    { id: 6, span: [8] },
    { id: 4, span: [3] },
  ],
}
const fixed = { seat: 6, bores: [{ id: 7 }], directions: [{ id: 5 }] }
const input = (patch = {}, allowed = false) =>
  makeTask('station', 'raw', blank, { ...sample, ...patch }, allowed)
test('role of the same face number depends on the selected solid', () => {
  assert.equal(linkKey({ tool, fixed }, true, 7), 'pin')
  assert.equal(linkKey({ tool, fixed }, false, 7), 'bore')
  assert.equal(linkKey({ tool, fixed }, true, 6), 'side')
  assert.equal(linkKey({ tool, fixed }, false, 6), 'seat')
  assert.equal(linkKey({ tool, fixed }, true, 8), undefined)
})
test('unique extension or explicit direction', () => {
  assert.equal(longest({ tool }), 6)
  assert.equal(longest({ tool: { sides: [{ id: 2, span: [8] }, ...tool.sides] } }), null)
})
test('reopening settings retains limits but requires renewed phase consent', () => {
  const old = input({ manual: '4.75' }, true)
  assert.equal(input(fields(old)).phase, 'unconfirmed')
  assert.deepEqual(input(fields(old), true), old)
  assert.equal(input().limits.pinMin, 2.58)
  assert.throws(() => input({ pinMin: '' }))
  assert.throws(() => input({ travel: '1 2' }))
  assert.throws(() => input({ xmin: 'NaN' }))
})
test('missing boundaries and drawing are unknown, never a zero tolerance assumption', () => {
  const f = {
    ...sample,
    drawing: '',
    pinMin: '',
    pinMax: '',
    boreMin: '',
    boreMax: '',
    owner: '',
    xmin: '',
    ymin: '',
    zmin: '',
    xmax: '',
    ymax: '',
    zmax: '',
  }
  assert.equal(input(f).limits, null)
  assert.equal(input(f).beam, null)
})
