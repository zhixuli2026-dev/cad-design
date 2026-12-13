import assert from 'node:assert/strict'
import test from 'node:test'
import { matches, midpoint, resetGroup, groupReady } from '../src/coverage.ts'
const tasks = ['P01', 'P02'].map((code, i) => ({
  code,
  revision: 'R1',
  owner: i ? 'B' : 'A',
  sight: { confirmed: true },
}))
const g = { mode: 'split', confirmed: true, source: 'minutes', tasks }
const c = {
  tasks: tasks.map((t, i) => ({ code: t.code, passed: [i] })),
  pending: [],
  uncovered: [],
  state: 'ready',
  layouts: tasks.map((t, i) => ({ station: t.owner, index: i, codes: [t.code] })),
}
const rows = tasks.map((t, i) => ({
  offset: 2 + i * 2,
  mechanical: true,
  eligible: true,
  readings: tasks.map((u, j) => ({
    code: u.code,
    status: i === j ? 'pass' : 'fail',
    reason: i === j ? 'hit' : i === 0 ? 'short' : 'long',
    selected: 0,
    samples: [{}],
  })),
}))
test('the trial must lie strictly inside a distance gap', () => {
  assert.equal(midpoint('disjoint', rows, null), 3)
  assert.equal(midpoint('pending', rows, null), undefined)
  assert.equal(midpoint('disjoint', rows, '3'), undefined)
  assert.equal(midpoint('disjoint', [rows[0], { ...rows[1], offset: 2.0000001 }], null), undefined)
  const changed = structuredClone(rows)
  changed[0].readings[1].reason = 'blocked'
  assert.equal(midpoint('disjoint', changed, null), undefined)
})
test('all duties and roles need fresh, unique inputs', () => {
  assert.ok(groupReady(g))
  assert.ok(!groupReady({ ...g, tasks: [tasks[0], tasks[0]] }))
  const reset = resetGroup(g)
  assert.ok(!reset.confirmed && reset.tasks.every((t) => !t.sight.confirmed))
  assert.ok(groupReady(g))
})
test('reject changed roles, duplicated duties, stale placement or evidence', () => {
  assert.ok(matches(g, g, c, rows, 0))
  for (const change of [
    (d) => d.q.tasks.reverse(),
    (d) => (d.q.tasks[0].owner = 'either'),
    (d) => (d.q.source = 'new'),
    (d) => d.c.layouts[0].codes.push('P02'),
    (d) => (d.c.layouts[1].index = 0),
    (d) => (d.c.layouts[1].station = 'A'),
    (d) => (d.c.tasks[1].passed = []),
    (d) => (d.rows[1].mechanical = false),
    (d) => (d.rows[0].readings[0].selected = 1),
    (d) => (d.rows[1].eligible = false),
  ]) {
    const d = structuredClone({ c, rows, q: g })
    change(d)
    assert.ok(!matches(g, d.q, d.c, d.rows, 0))
  }
})
