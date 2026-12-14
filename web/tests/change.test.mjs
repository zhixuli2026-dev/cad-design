import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { loadRecord, room, volume, blankAction } from '../src/changeData.ts'
import { extract } from '../src/performanceData.ts'

const ticket = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v027/web-change.json', import.meta.url))
)
const doc = (v) => {
  const text = JSON.stringify(v)
  return { text, sha: createHash('sha256').update(text).digest('hex') }
}
const load = (files) => loadRecord(files, true, extract)
test('read the bounded change ticket, never accept foreign inputs', () => {
  assert.deepEqual(load([doc(ticket)]), ticket)
  assert.throws(() => loadRecord([doc(ticket)], false, extract), /入口不同/)
  for (const patch of [
    { extra: 'no' },
    { updates: Array(9).fill(ticket.updates[0]) },
    { setup: { ...ticket.setup, permission: 'modify' } },
    { first: '' },
    { origin: 'project' },
  ]) {
    assert.throws(() => load([doc({ ...ticket, ...patch })]))
  }
  assert.throws(() => load([]))
  assert.throws(() => load([doc(ticket), doc(ticket)]))
})
test('use only matching decision and legacy setting records, in either order', () => {
  const j = doc({
    ...ticket.decision,
    format: 'cad-design/performance-1',
    origin: 'practice',
    scope: ticket.scope,
    held: { receipt: 'c'.repeat(64) },
  })
  const b = { origin: 'practice', held: 'c'.repeat(64), decision: j.sha }
  const r = {
    state: 'conditional',
    preload: true,
    plan: { basis: b, format: 'cad-design/setting-1', setup: ticket.setup },
  }
  const old = load([j, doc(r)])
  assert.deepEqual(load([doc(r), j]), old)
  assert.equal(old.first, doc(r).sha)
  assert.equal(old.decision.expected, j.sha)
  assert.deepEqual(old.updates, [])
  for (const patch of [
    { revision: {} },
    { state: 'review' },
    { preload: false },
    { plan: { ...r.plan, basis: { ...b, decision: 'f'.repeat(64) } } },
  ]) {
    assert.throws(() => load([j, doc({ ...r, ...patch })]))
  }
})
test('do not discard manual locks when continuing from a handover', () => {
  const a = blankAction({ lockSpacing: true, lockLand: false, gap: 2.5 })
  assert.equal(a.lockSpacing, true)
  assert.equal(a.instruction, '')
  assert.equal(a.owner, '')
  assert.equal(room(5.4), 2.5)
  assert.equal(room(6), 1.9)
  assert.equal(Number(volume({ land: 5.4, step: 3.1 }).toFixed(2)), 494.16)
})
