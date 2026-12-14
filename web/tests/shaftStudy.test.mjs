import test from 'node:test'
import assert from 'node:assert/strict'
import {
  shaftQuestion,
  initialRequest,
  matchesLand,
  headline,
  firstLabel,
  readShaft,
} from '../src/shaftStudy.ts'

test('a standalone review question never authorizes modifying a hard point', () => {
  for (const q of [
    '检查阶梯轴',
    '接手 step 轴',
    '轴径一样，测到的是同一段吗？',
    '两束都打在目标段吗？',
    '阶梯轴怎么定位？',
  ])
    assert.ok(shaftQuestion(q), q)
  for (const q of [
    '不要检查阶梯轴',
    '接手 STEP 轴并发布',
    '换所有外圆',
    '阶梯轴怎么定位？然后移动头',
    '检查 Ø20 换型',
  ])
    assert.ok(!shaftQuestion(q), q)
})
const shaft = { basis: 'b', source: 's', diameter: 32, sha256: 'a' }
const changed = {
  pitch: 22,
  screen: true,
  delta: 4,
  microns: 32,
  mode: 'shift',
  axial: 'unknown',
  target: 'old',
  datumKey: 'ref',
  offset: 8,
}
const request = initialRequest(shaft, changed)
const t = {
  request,
  format: 'cad-design/M12-lands-1',
  provisional: true,
  support: { state: 'seated' },
  window: { reason: 'select' },
  blockers: [],
  inside: false,
  placement: { center: [0, 0, 60], freeSpin: true, unit: 'mm', freeY: true },
  rays: ['P01', 'P02'].map((code) => ({ code, hit: 'unassigned', range: { state: 'inside' } })),
}
test('rereading a file retains the station and invalidates all earlier face selections and positions', () => {
  assert.deepEqual(request, {
    ...shaft,
    pitch: 22,
    screen: true,
    delta: 4,
    microns: 32,
    mode: 'shift',
    target: null,
    datumKey: null,
    offset: 0,
  })
  assert.ok(matchesLand({ study: t }, request))
  for (const k of Object.keys(request))
    assert.equal(matchesLand({ study: t }, { ...request, [k]: 'changed' }), false)
  for (const patch of [
    { provisional: false },
    { target: { key: 'else' } },
    { datum: { key: 'datum' } },
    { placement: { ...t.placement, unit: 'inch' } },
    { placement: { ...t.placement, freeY: false } },
    { rays: t.rays.slice().reverse() },
  ])
    assert.equal(matchesLand({ study: { ...t, ...patch } }, request), false)
})
test('the first surface owns the reading, including equal readings on separate lands', () => {
  const wrong = {
    ...t,
    target: { name: 'L1' },
    rays: [t.rays[0], { ...t.rays[1], hit: 'other', name: 'L3', diameter: 32 }],
  }
  assert.equal(headline(t), '先选图样要求的外圆')
  assert.equal(headline(wrong), '量程内，P02 测错段')
  assert.equal(firstLabel(wrong.rays[1]), 'L3 · Ø32')
  assert.equal(firstLabel({ hit: 'edge' }), '交界处')
  assert.equal(firstLabel({ hit: 'miss' }), '无工件')
  assert.equal(headline({ ...wrong, blockers: ['screen'] }), 'P02 先碰到挡片')
  assert.equal(headline({ ...wrong, support: { state: 'interference' } }), '台肩侵入支承')
  const ok = { ...wrong, inside: true, rays: t.rays.map((r) => ({ ...r, hit: 'target' })) }
  assert.match(headline(ok), /仍自由/)
  assert.match(headline({ ...ok, blockers: ['height'] }), /轴高/)
  assert.match(headline({ ...ok, blockers: ['range'] }), /量程/)
})
test('empty and oversized jobs stop before a request', async () => {
  for (const size of [0, 2 * 1024 * 1024 + 1])
    await assert.rejects(() => readShaft({ size }, changed, new AbortController().signal), /2 MiB/)
})
