import { test } from 'node:test'
import assert from 'node:assert/strict'
import { assertEdition, assertReopen, assertSave } from '../src/recordStudy.ts'

const ref = { id: 'first', seal: 'a'.repeat(64) }
const cond = {
  source: 'station',
  pitch: 22,
  diameter: 32,
  microns: 30,
  screen: false,
  mode: 'extend',
  delta: 0,
}
const trial = { ...cond, sha256: 'original', target: 'land', datumKey: 'plane' }
const request = { trial, reach: null, access: 'both' }
const fields = {
  title: 'F1',
  mode: 'new',
  base: null,
  reason: '保留孔距',
  todo: '确认工具',
  view: { mode: 1, index: 6, reverse: true, picked: 'toolB' },
}
const report = {
  provisional: true,
  request: { parent: { expected: 'fence', request }, setup: { drive: 'together' } },
  issues: ['adjacent'],
  datum: 'F1',
  land: 'L1',
  reach: 7.425,
  critical: 'adjacent',
  checks: Array.from({ length: 10 }, () => ({ id: 'adjacent' })),
  path: Array.from({ length: 12 }, (_, i) => ({
    stage: i === 11 ? 'work' : 'turn',
    drivers: i === 6 ? [0, 1] : [],
  })),
}
const record = {
  format: 'cad-design/M12-history-1',
  ...fields,
  ref,
  diameter: 32,
  report,
  fingerprint: 'fixed',
  dependencies: { sample: 'part', files: { part: 'original' }, station: 'station', window: 'win' },
  location: { targetKey: 'land', endKey: 'plane', midY: 4.575 },
  land: 'L1',
  datum: 'F1',
  issues: ['adjacent'],
}
const design = { report, fingerprint: 'fixed' }
const pack = {
  record,
  data: { source: 'station' },
  design,
  parent: {
    fingerprint: 'fence',
    report: {
      request,
      target: { key: 'land' },
      selected: 0,
      options: [{ end: { key: 'plane' } }],
      position: 4.575,
      reach: 7.425,
    },
    meshes: [1, 2, 3, 4],
  },
  result: { trial: { geometry: 'win', conditions: { ...cond, axial: 'proxy72' } } },
}

test('历史记录与步骤、实例和工件绑定', () => {
  assertEdition(record, ref.id)
  assert.throws(() => assertEdition(record, 'second'))
  for (const mismatch of [
    { format: 'obsolete' },
    { issues: [] },
    { diameter: 20 },
    { land: 'L2' },
    { datum: 'F4' },
    { view: { ...fields.view, index: 4 } },
    { view: { ...fields.view, picked: 'shaft' } },
    { view: { ...fields.view, index: 12 } },
    { view: { ...fields.view, mode: 5 } },
    { ref: { ...ref, seal: 'short' } },
    { dependencies: { ...record.dependencies, files: { part: 'other' } } },
  ])
    assert.throws(() => assertEdition({ ...record, ...mismatch }, ref.id))
})
test('历史只读数据必须与重开时的独立返回一致', () => {
  assertReopen(record, structuredClone(pack))
  for (const [path, value] of [
    ['data.source', 'other'],
    ['design.fingerprint', 'stale'],
    ['record.ref.seal', 'b'.repeat(64)],
    ['parent.report.options.0.end.key', 'other'],
    ['parent.report.target.key', 'different'],
    ['parent.report.position', 4],
    ['parent.report.request.access', 'none'],
    ['parent.meshes', []],
    ['result.trial.conditions.diameter', 20],
    ['result.trial.conditions', {}],
    ['result.trial.geometry', 'old'],
    ['design.report.request.setup.drive', 'separate'],
    ['record.reason', '替换'],
  ]) {
    const copy = structuredClone(pack),
      parts = path.split('.'),
      last = parts.pop()
    let row = copy
    for (const field of parts) row = row[field]
    row[last] = value
    assert.throws(() => assertReopen(record, copy))
  }
})
test('回执必须对应实际保存内容', () => {
  const command = { operation: ref.id, ...fields }
  assertSave(record, command, design)
  for (const mismatch of [
    { reason: '新解释' },
    { title: '另一版' },
    { todo: '' },
    { mode: 'fork' },
    { operation: 'another' },
    { base: ref },
    { view: { ...fields.view, reverse: false } },
  ])
    assert.throws(() => assertSave(record, { ...command, ...mismatch }, design))
  assert.throws(() => assertSave(record, command, { ...design, fingerprint: 'other' }))
})
