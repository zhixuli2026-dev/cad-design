import test from 'node:test'
import assert from 'node:assert/strict'
import { start, sample, changes, reject, extract, unit, ticks } from '../src/performanceData.ts'

test('empty conditions carry no process claims, the example preserves a partial request and a veto', () => {
  const initial = start('P02', '保持转角')
  assert.equal(initial.guard, '')
  assert.equal(initial.travel, '')
  const v = reject(initial, 'yaw', 'coordination')
  const b = sample(v)
  assert.equal(b.point, 'P02')
  assert.equal(b.kind, 'trial')
  assert.equal(b.instruction, '保持转角')
  assert.deepEqual(b.rejected, ['yaw'])
  assert.deepEqual(reject(v, 'yaw'), initial)
  assert.equal(b.objections.yaw, 'coordination')
  assert.deepEqual(reject(v, 'yaw', 'defer').rejected, ['yaw'])
  const old = start('', '', {
    kind: 'declared',
    source: 'L02',
    budget: 'M01',
    travel: '0',
    yaw: '0.2',
    reserve: '0',
  })
  assert.equal(old.instruction, '量程至少留 0 mm，保持原工艺')
  assert.equal(old.bestX, '')
  assert.equal(old.guard, '')
  assert.equal(unit(null), '无解')
  assert.equal(unit(0), '0')
  assert.equal(ticks(664), '0.0664')
})

test('import reads a limited brief and never sends old geometry, chosen state or unrelated fields', () => {
  const sha = 'd'.repeat(64)
  const brief = sample(start())
  const record = {
    format: 'cad-design/performance-1',
    brief: { ...brief, unknown: 'do not send' },
    held: { state: 'pass' },
    choice: 'x',
    preview: sha,
  }
  assert.deepEqual(extract(JSON.stringify(record), sha), {
    choice: 'x',
    brief,
    expected: sha,
    preview: sha,
  })
  for (const bad of [
    { format: '' },
    { choice: 'constructor' },
    { choice: 'keepX' },
    { preview: 'bad' },
    ...[
      { instruction: 1 },
      { yaw: 0 },
      { kind: 'issued' },
      { objections: { pair: 'defer' } },
      { rejected: ['keep'] },
      { objections: { x: 'toString' }, rejected: ['x'] },
      { owner: 'y'.repeat(151) },
    ].map((v) => ({ brief: { ...brief, ...v } })),
  ]) {
    assert.throws(() => extract(JSON.stringify({ ...record, ...bad }), sha))
  }
})

test('one witness is used to decompose the signed distance change at each selected point', () => {
  const frames = [
    [0, 6, 7],
    [0.05, 6.04, 7.01],
    [-0.05, 5.97, 6.94],
  ].map(([u, a, b]) => ({ u, rays: [{ distance: a }, { distance: b }] }))
  const proof = {
    points: [
      { code: 'P01', worst: 1 },
      { code: 'P02', worst: 2 },
    ],
    frames,
  }
  const p = changes(proof, 1)
  assert.equal(p.translation, -0.05)
  assert.equal(p.code, 'P02')
  assert.ok(Math.abs(p.rotation + 0.01) < 1e-12)
  assert.equal(p.nominal + p.translation + p.rotation, p.end)
  assert.equal(changes(proof, 0).end, 6.04)
})
