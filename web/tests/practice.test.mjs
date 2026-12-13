import test from 'node:test'
import assert from 'node:assert/strict'
import { angularBound, marginBound, choiceOf, matchRecord, fingerprint } from '../src/practiceData.ts'

test('displayed bounds do not improve the claim by rounding', () => {
  assert.equal(angularBound(1.3915031284134498), '1.39151')
  assert.equal(marginBound([{ margin: 0.616690325 }, { margin: 0.18330967 }]), '0.1833')
  assert.equal(marginBound([{ margin: -0.00001 }]), '-0.0001')
})
test('a manual change must refer to one of the authorized pairs', () => {
  const rows = [
    { pitch: 22, driver: 13 },
    { pitch: 22, driver: 16 },
  ]
  assert.equal(choiceOf(rows, 22, 16), rows[1])
  assert.throws(() => choiceOf(rows, 21, 13))
})
test('the uploaded package is only fingerprinted and the record cannot add CAD input', async () => {
  const sha = await fingerprint(new Blob(['abc']))
  assert.equal(sha, 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
  const entry = { mode: 'light', pitch: 20, driver: 13, source: 'task', expected: 'a'.repeat(64) }
  const match = (override = {}) =>
    matchRecord(JSON.stringify([{ ...entry, sha, command: 'injected', ...override }]), sha, 'task')
  assert.deepEqual(match(), entry)
  for (const change of [
    { sha: 'x' },
    { source: 'wrong' },
    { driver: 16 },
    { mode: 'tool' },
    { mode: 'read' },
    { pitch: 19 },
    { expected: 'invalid' },
  ])
    assert.throws(() => match(change))
  assert.throws(() => matchRecord(null, sha, 'task'))
  await assert.rejects(fingerprint(new Blob([])))
  await assert.rejects(fingerprint(new Blob([new Uint8Array(2 * 1024 * 1024 + 1)])))
})
