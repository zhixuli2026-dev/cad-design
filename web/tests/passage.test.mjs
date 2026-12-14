import { test } from 'node:test'
import assert from 'node:assert/strict'
import { defaults, placement, recall, instant, header, part } from '../src/passageData.ts'
import { frame } from '../src/saddleData.ts'

test('readback in assembly coordinates preserves zeros, signs and Chinese origin', () => {
  const input = { ...defaults, owner: '总装', edition: 'R1', x: '48.2', rz: '90', ry: '-15' }
  const args = placement(input, 'a', { preview: 'b', inputs: {} }, 4, 'c')
  assert.deepEqual(args.pose, { x: 48.2, y: 0, z: 0, rx: 0, ry: -15, rz: 90, base: 4, sha256: 'c' })
  assert.deepEqual(recall(args), input)
  assert.match(header(args), /^[\x20-\x7e]+$/)
  assert.deepEqual(JSON.parse(header(args)), args)
  for (const y of ['', ' ', '-', '1200', '1e2', '1mm'])
    assert.throws(() => placement({ ...input, y }, 'a', {}, 4, 'c'))
  assert.equal(part('jaw1'), '+Y 夹指')
})
test('witness positions remain exact in both directions, including finger-only events', () => {
  for (const phase of ['withdraw', 'seat']) {
    const t = instant({ phase, pose: { x: 1.26, open: 0 }, progress: [1, 1.25] })
    assert.ok(Math.abs(frame(t).x - 1.26) < 1e-10)
    assert.equal(frame(t).opening, 0)
  }
  for (const phase of ['grip', 'release']) {
    const t = instant({ phase, pose: { x: 8, open: 1.013 }, progress: [1, 1.01] })
    assert.equal(frame(t).x, 8)
    assert.ok(Math.abs(frame(t).opening - 1.013) < 1e-10)
  }
  assert.equal(instant({ phase: 'seat', pose: null, progress: [1, 1.25] }), 4.25)
})
