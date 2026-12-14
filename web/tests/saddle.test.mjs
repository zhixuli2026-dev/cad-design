import { test } from 'node:test'
import assert from 'node:assert/strict'
import { frame, stops, crossbar, jaw, blockers } from '../src/saddleData.ts'

test('closed during every point of travel, opens only at handover', () => {
  assert.deepEqual(
    stops.map(([v]) => {
      const { x, opening } = frame(v)
      return [x, opening]
    }),
    [
      [8, 3],
      [8, 0],
      [0, 0],
      [0, 0],
      [0, 0],
      [8, 0],
      [8, 3],
    ]
  )
  for (let i = 0; i <= 240; i++) {
    const p = frame(i / 10)
    assert.ok(p.x >= 0 && p.x <= 8 && p.opening >= 0 && p.opening <= 3)
    if (p.opening > 0) assert.equal(p.x, 8)
    const r = frame(24 - i / 10)
    assert.ok(Math.abs(r.x - p.x) < 1e-8 && Math.abs(r.opening - p.opening) < 1e-8)
  }
})

function volume(mesh) {
  const coords = mesh.faces[0].positions
  let total = 0
  for (let i = 0; i < coords.length; i += 9) {
    const [a, b, c, d, e, f, g, h, k] = coords.slice(i, i + 9)
    total += a * (e * k - f * h) - b * (d * k - f * g) + c * (d * h - e * g)
  }
  return total / 6
}

test('symmetric wings occupy the expected world coordinates and have closed orientation', () => {
  for (const [w, d] of [
    [26, 4.5],
    [27, 4.5],
    [29, 3.5],
    [25.2, 5.4],
  ]) {
    const data = crossbar({ origin: [41.25, -w / 2, 18], width: w, depth: d })
    assert.equal(data.edges.length, 24)
    assert.ok(Math.abs(volume(data) - (w * 4 + 6 * 28) * d) < 1e-8)
    const pts = data.edges.flat()
    for (const q of [
      [41.25, -w / 2, 18],
      [41.25 + d, w / 2, 22],
      [41.25 + d, 3, 50],
      [41.25, -3, 50],
    ]) {
      assert.ok(pts.some((p) => p.every((v, i) => v === q[i])))
    }
  }
  assert.equal(volume(jaw([41.5, -6, 43, 44, -3, 49])), 45)
})
test('the same tool fits seated but crosses the permitted boundary during release', () => {
  const [item] = blockers({ issues: ['travel'], reserve: -0.55 })
  assert.ok(item.includes('0.55') && item.includes('退出'))
  assert.deepEqual(blockers({ issues: [] }), [])
})
