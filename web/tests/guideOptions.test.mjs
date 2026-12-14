import { closest } from '../src/guideOptions.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { begin, taskFor, intent, statement, trial, eligible, choose, view } from '../src/guideOptions.ts'
const input = { instruction: 'old', manual: 4.1 }
test('an unfilled brief never authorizes a direction change or a cut', () => {
  const d = begin()
  assert.deepEqual(intent(d.text), { policy: 'ask', cut: false })
  assert.equal(taskFor(input, d, '+X').axial, null)
  assert.equal(taskFor(input, d, '+X').grip, null)
  assert.equal(taskFor(input, d, '+X').manual, null)
  assert.throws(() => taskFor(input, { ...d, text: '随便改' }, '+X'))
})
test('direction and material are independent privileges', () => {
  for (const p of ['fixed', 'ask', 'open'])
    for (const cut of [false, true]) {
      const text = statement(p, cut)
      assert.deepEqual(intent(text), { policy: p, cut })
      assert.deepEqual(
        taskFor(input, { ...begin(), axes: ['-X'], text }, '+Y').directions,
        p === 'fixed' ? ['+Y'] : ['-X', '+Y']
      )
    }
})
test('blank sources do not silently load engineering values', () => {
  for (const k of ['owner', 'stroke', 'drawing', 'width', 'left', 'plateMax']) {
    const d = { ...begin(), values: { ...trial, [k]: '' } }
    assert.throws(() => taskFor(input, d, '+X'))
  }
})
test('a second engineer can restore the exact briefing and footprint', () => {
  const d = { ...begin(), values: trial }
  const q = taskFor(input, d, '+X')
  assert.deepEqual(q.grip.window, [23, -16, 45, -6])
  assert.deepEqual(q.axial.pinMin, 7.9)
  assert.deepEqual(taskFor(input, begin(q), '+X'), q)
})
test('only permitted rows can be chosen and selection refers to the exact variant', () => {
  const a = { axis: '-X', state: 'ready', issues: [], witness: 'v' }
  const b = { comparison: { order: ['-X'], preview: 'p' } }
  for (const state of ['blocked', 'ask']) assert.throws(() => choose(b, { ...a, state }, []))
  assert.equal(eligible(a, ['-X']), false)
  assert.equal(eligible({ ...a, issues: ['limits'] }, []), false)
  assert.throws(() => choose(b, a, ['-X']))
  const r = choose(b, a, ['+X'])
  assert.deepEqual([r.pick, r.witness, r.preview, r.veto], ['-X', 'v', 'p', ['+X']])
})
test('drawing a new choice keeps the initial Part 21 shape as a reference', () => {
  const b = {
    comparison: { rules: { reference: '+X' }, request: { axial: { travelMax: 12.5 } } },
    models: { '+X': { original: 'initial' }, '-X': { candidate: 'other', grip: 'grip' } },
  }
  const row = { axis: '-X', review: {} }
  const result = view(b, row)
  assert.deepEqual(
    [result.ghost, result.candidate, result.grip, result.maxTravel],
    ['initial', 'other', 'grip', 12.5]
  )
})

test('closest tool position is clipped at either end of the available travel', () => {
  const b = [0, 0, 16.5, 2, 3, 18]
  const beam = { lo: [0, 0, 14], hi: [2, 1, 15] }
  assert.equal(closest(b, beam, 12.5), 2.75)
  assert.equal(closest(b, beam, 1), 1)
  assert.equal(closest(b, { ...beam, lo: [0, 0, 22], hi: [2, 1, 23] }, 10), 0)
})
