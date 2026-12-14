import test from 'node:test'
import assert from 'node:assert/strict'
import { asksChangeover, matches, outcome, summary } from '../src/windowStudy.ts'

test('whole question can open a study without granting a modelling operation', () => {
  for (const q of [
    '支承截面合格，为什么小轴还不能测？保留检测头和基座，能先做什么？',
    '请问 Ø20 换型',
    '检查Φ20换型',
    '小轴为什么不能测？',
    'Ø20量程够吗',
  ])
    assert.equal(asksChangeover(q), true, q)
  for (const q of [
    '检查Ø20换型，顺便挪头',
    'Ø20换型并放行',
    'Ø32换型',
    '改它',
    'Ø20能检测吗',
    '不要检查Ø20换型',
    '把头移开',
  ])
    assert.equal(asksChangeover(q), false, q)
})
const conditions = {
  source: 'test',
  pitch: 21,
  diameter: 20,
  microns: 30,
  axial: 'proxy72',
  screen: false,
  delta: 0,
  mode: 'extend',
}
const trial = {
  format: 'cad-design/M12-window-study-1',
  conditions,
  provisional: true,
  cut: { d: 20, ok: true },
  other: { cut: { d: 32 } },
  rays: ['P01', 'P02'].map((code) => ({ code, hit: 'shaft', coverage: { state: 'outside' } })),
  inWindow: false,
}
test('response belongs to every active control and both instances', () => {
  const result = { meshes: { shaft: {}, seat: {} }, trial }
  assert.ok(matches(result, conditions))
  for (const key of Object.keys(conditions))
    assert.equal(matches(result, { ...conditions, [key]: null }), false)
  assert.equal(matches({ ...result, meshes: { seat: {} } }, conditions), false)
  assert.equal(
    matches({ ...result, trial: { ...trial, rays: trial.rays.toReversed() } }, conditions),
    false
  )
  assert.equal(matches({ ...result, trial: { ...trial, provisional: false } }, conditions), false)
  assert.equal(matches({ trial: { format: 'cad-design/station-review-1' } }, conditions), false)
})
test('a numerical fit cannot override a blocked ray, absent axial basis or failed section', () => {
  assert.match(summary(trial), /不足/)
  const fit = { ...trial, inWindow: true }
  assert.match(summary({ ...fit, cut: { ok: false } }), /超限/)
  assert.match(summary({ ...fit, rays: [{ hit: 'screen' }] }), /挡片/)
  assert.match(summary({ ...fit, rays: [{ hit: 'unknown' }] }), /缺轴长/)
  assert.match(outcome({ state: 'inside', margin: 0.000002 }), /0\.000002/)
  assert.match(outcome({ state: 'edge', margin: 0 }), /待核/)
  assert.match(outcome({ state: 'outside', margin: -0.000003, side: 'near' }), /过近/)
})
