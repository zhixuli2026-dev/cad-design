import assert from 'node:assert/strict'
import test from 'node:test'
import { limitProbe, margins } from '../src/limitProbe.ts'
const plate = [31.5, -8, 30, 39.8, 8, 76]
const base = [-36, -24, 20, 36.6, 24, 30]

test('outer dimension follows its controlling solid', () => {
  assert.deepEqual(limitProbe('outside', plate, base, 40).points, [
    [39.8, -8, 76],
    [40, -8, 76],
  ])
  assert.deepEqual(limitProbe('outside', plate, [-36, -24, 20, 40.1, 24, 30], 40).points, [
    [40.1, -24, 30],
    [40, -24, 30],
  ])
})
test('show only the contact patch or the separation when no contact exists', () => {
  assert.deepEqual(limitProbe('bearing', plate, base, 40).points, [
    [31.5, -8, 30],
    [36.6, -8, 30],
  ])
  assert.equal(limitProbe('bearing', [37, -8, 30, 42, 8, 76], base, 43).label, '底脚离开基座')
  assert.equal(limitProbe('bearing', plate, [-36, -24, 20, 41, 24, 30], 42).points[1][0], 39.8)
})
test('replayed report order does not reorder the three results', () => {
  const a = margins({ seat: 1, bearing: 2, outside: 3 })
  assert.deepEqual(a, margins({ bearing: 2, outside: 3, seat: 1 }))
  assert.deepEqual(
    a.map(([k]) => k),
    ['seat', 'bearing', 'outside']
  )
})
