import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { initial, parse, valid, option, belongs, file, focus, label } from '../src/retainerStudy.ts'
const req = initial({
  report: {
    request: {
      trial: { target: 'L1' },
      budget: { part: 400 },
      end: 'F1',
      reach: null,
      access: 'both',
      checksum: 'f'.repeat(64),
    },
  },
  fingerprint: 'a'.repeat(64),
})
const t = {
  format: 'cad-design/M12-retainer-1',
  provisional: true,
  request: req,
  issues: [],
  critical: 'travel',
  witness: Array(4),
  checks: Array(10).fill({ id: 'travel', stage: 'touch' }),
  axes: [
    [-6, -19.5],
    [6, -19.5],
  ],
  path: Array.from({ length: 20 }, (_, i) => ({
    stage: i === 19 ? 'work' : i === 7 ? 'touch' : 'ready',
    drivers: [0],
  })),
}
const d = { report: t, fingerprint: 'c'.repeat(64) }

test('分清套筒、杆长和工位尺寸，保留单位', () => {
  assert.deepEqual(parse('杆长改为 11.125 mm。'), { length: 11.125 })
  assert.deepEqual(parse('把套筒外径设为 11.5 毫米'), { diameter: 11.5 })
  assert.deepEqual(parse('台面退让改为 10 mm'), { setback: 10 })
  assert.deepEqual(parse('夹口偏差改为 150 μm'), { spread: 150 })
  assert.deepEqual(parse('两处同时操作'), { drive: 'together' })
  assert.deepEqual(parse('改为依次操作'), { drive: 'separate' })
})
test('拒绝否定、附加动作、缺单位和越界量', () => {
  for (const text of [
    '不要同时操作',
    '两处同时操作，直接出图',
    '下方净深改为 45',
    '夹口偏差改为0.2 mm',
    '杆长改为11.0001 mm',
    '可用行程改为-1 mm',
    '杆长改为17 mm',
    '套筒外径设为13微米',
  ])
    assert.equal(parse(text), undefined)
  assert.equal(valid('length', '9.'), false)
  assert.equal(valid('length', '9.999'), true)
})
test('只建议改变可行尺寸，不越过安装硬点', () => {
  const a = { ...t, issues: ['adjacent'], limits: { maxDiameter: 11.5 } }
  assert.deepEqual(option(a).patch, { diameter: 11.5 })
  assert.equal(option({ ...a, issues: ['wall'], limits: { maxDiameter: null } }), undefined)
  assert.equal(option({ ...a, issues: ['adjacent', 'floor'] }), undefined)
  assert.deepEqual(option({ ...a, issues: ['neck'], limits: { suggested: 12 } }).patch, { length: 12 })
  assert.equal(option({ ...a, issues: ['thread'] }), undefined)
})
test('识别回包条件、方向和动作遗漏', () => {
  assert.equal(belongs(d, req), true)
  for (const p of [{ length: 10 }, { drive: 'together' }, { thread: false }, { spread: 250 }])
    assert.equal(belongs(d, { ...req, setup: { ...req.setup, ...p } }), false)
  for (const p of [{ end: 'F4' }, { trial: { target: 'L2' } }, { budget: { part: 300 } }])
    assert.equal(
      belongs(d, { ...req, parent: { ...req.parent, request: { ...req.parent.request, ...p } } }),
      false
    )
  assert.equal(belongs({ ...d, report: { ...t, path: t.path.slice(1) } }, req), false)
  assert.equal(focus(t), 7)
  assert.match(label(t.path[7]), /平端贴底/)
  assert.match(label(t.path[7], true), /套入六角头/)
})
test('下载绑定条件、杆长、数量与载荷摘要', async () => {
  const manifest = {
    format: 'cad-design/M12-retainer-candidate-1',
    provisional: true,
    stem: 11,
    screwCount: 2,
    sha256: { 'study.json': d.fingerprint },
  }
  const p = {
    manifest,
    archive: btoa('readback'),
    sha256: createHash('sha256').update('readback').digest('hex'),
  }
  assert.equal(await (await file(d, p)).text(), 'readback')
  for (const patch of [{ provisional: false }, { screwCount: 1 }, { stem: 12 }, { sha256: {} }])
    await assert.rejects(file(d, { ...p, manifest: { ...manifest, ...patch } }), /出件条件/)
  await assert.rejects(file(d, { ...p, archive: btoa('changed') }), /摘要/)
  await assert.rejects(file({ ...d, report: { ...t, issues: ['wall'] } }, p), /出件条件/)
})
