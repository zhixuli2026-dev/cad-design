import test from 'node:test'
import assert from 'node:assert/strict'
import { ready, sample, down, interval, moveMesh, headline } from '../src/attitudeData.ts'

test('position and metrology controls need explicit finite limits and provenance', () => {
  assert.ok(ready(sample, 0.1))
  for (const patch of [
    { source: '   ' },
    { budget: '' },
    { reserve: '' },
    { travel: '-0.02' },
    { yaw: '3.1' },
    { travel: '1e-2' },
    { yaw: '0.00001' },
    { reserve: 'NaN' },
  ]) {
    assert.equal(ready({ ...sample, ...patch }, 0.1), false)
  }
  assert.equal(ready(sample, 0.01), false)
  assert.ok(ready({ ...sample, yaw: '0', travel: '0', budget: '', reserve: '0' }, 0))
})
test('the matrix rotates model faces and edges about a displaced axis without modifying the source', () => {
  const original = {
    faces: [{ positions: [34, 2, 63, 34, 0, 60], indices: [0, 1] }],
    edges: [
      [
        [34, 2, 63],
        [34, 0, 60],
      ],
    ],
  }
  const moved = moveMesh(original, [0, -1, 0, 34.04, 1, 0, 0, -34, 0, 0, 1, 0])
  assert.deepEqual(moved.faces[0].positions, [32.04, 0, 63, 34.04, 0, 60])
  assert.deepEqual(moved.edges[0].flat(), moved.faces[0].positions)
  assert.equal(original.edges[0][0][1], 2)
  assert.equal(original.faces[0].positions[0], 34)
})
test('hold bounds round outward, near-zero deficits remain visible and inconclusive comes first', () => {
  assert.equal(down(-1e-8), '-0.000001')
  assert.equal(interval([6.235092094, 6.331848055]), '6.23509 至 6.33185')
  assert.equal(headline({ state: 'fail', reasons: ['reserve'] }), '附加余量不足')
  assert.equal(headline({ state: 'fail', reasons: ['window'] }), '超出原测量窗口')
  assert.equal(headline({ state: 'review', reasons: ['reserve', 'stack'] }), '证据不足，需复核')
})
