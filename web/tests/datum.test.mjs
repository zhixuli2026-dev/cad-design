import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  lastMatrix,
  vertexShift,
  toMatrix,
  apply,
  fmt,
  display,
  selectable,
  flip,
  rule,
  direction,
  changed,
} from '../src/datumData.ts'
test('read a local point in station coordinates, transform edge and face together, retain source', () => {
  const pos = { x: 48.2, y: 7, z: 30, rx: 0, ry: 0, rz: 90 },
    m = toMatrix(pos)
  const point = [8, 1.2, 14]
  assert.deepEqual(apply(m, point).map(fmt), [47, 15, 44])
  const source = { faces: [{ positions: point }], edges: [[point]] }
  const view = display(source, m)
  assert.deepEqual(view.faces[0].positions, view.edges[0][0])
  assert.deepEqual(point, [8, 1.2, 14])
  const frame = [0, -1, 0, 12, 1, 0, 0, -5, 0, 0, 1, 2]
  const old = lastMatrix(pos, frame)
  assert.deepEqual(apply(old, [10.8, 3, 16]).map(fmt), [47, 15, 44])
  assert.equal(fmt(vertexShift(source, display(source, [1, 0, 0, 3, 0, 1, 0, 4, 0, 0, 1, 0]))), 5)
  const alt = toMatrix({ x: 36.2, y: 12, z: 28, rx: 0, ry: 0, rz: 0 })
  assert.deepEqual(apply(alt, [10.8, 3, 16]).map(fmt), [47, 15, 44])
  assert.deepEqual(
    changed({ pose: { rz: 90, z: 30, y: 7, x: 48.2, ry: 0, rx: 0 } }, pos),
    [0, 0, 0, 0, 0, 0]
  )
})
test('never equate a mesh group with a STEP plane on index alone', () => {
  const mesh = { faces: [{ id: 0, positions: [1, 2, 3, 1, 4, 5, 1, 0, 9] }] }
  const face = { id: 1, n: [1, 0, 0], center: [1, 0, 0] }
  const check = (p) => selectable(mesh, { count: 1, planes: [p] })
  assert.ok(check(face))
  assert.ok(!check({ ...face, id: 2 }))
  assert.ok(!check({ ...face, n: [0, 0, 1] }))
  assert.ok(!check({ ...face, center: [1.01, 0, 0] }))
})
test('flip normal independently from signed offset, preserve partial input', () => {
  assert.equal(flip('同向偏置 -3 mm'), '反向偏置 -3 mm')
  assert.equal(rule('同向', '0.'), '同向偏置 0. mm')
  assert.equal(rule('同向', '0'), '同向贴合')
  assert.equal(direction([0, 0, -1]), '−Z')
})

test('a small nonzero pose is transferable without exponential notation', async () => {
  const { placement, recall, defaults } = await import('../src/passageData.ts')
  const plan = { preview: 'model', inputs: {} }
  const req = placement({ ...defaults, ry: '-0.0000000001', z: '0.0000002' }, 'source', plan, 1, 'a')
  const recovered = recall(req)
  assert.equal(recovered.ry, '-0.0000000001')
  assert.equal(recovered.z, '0.0000002')
  assert.deepEqual(placement(recovered, 'source', plan, 1, 'a'), req)
})
