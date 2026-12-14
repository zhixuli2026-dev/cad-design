import test from 'node:test'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { initial, instruction, belongs, conclusion, verifiedFile } from '../src/fenceStudy.ts'

const q = initial({
  study: { request: { diameter: 32, datumKey: 'L', target: 'face', pitch: 22 } },
  checksum: 'a'.repeat(64),
})
const d = {
  report: {
    format: 'cad-design/M12-fence-1',
    provisional: true,
    request: q,
    target: { key: 'face' },
    poses: Array(4).fill(null),
    options: ['L', 'R'].map((key) => ({ end: { key } })),
    issues: [],
    reach: 7.425,
    selected: 0,
  },
  fingerprint: 'f'.repeat(64),
  meshes: Array(4).fill({}),
}
const t = d.report

test('端面与外伸联改，换端清除旧值，试改偏差保留当前尺寸', () => {
  assert.deepEqual(instruction('按负Y端面定位，把外伸量调到 9.85 mm。', t), { end: 'L', reach: 9.85 })
  assert.deepEqual(instruction('改用右端定位', t), { end: 'R', reach: null })
  assert.deepEqual(instruction('安装残差设为 180 微米', t), {
    budget: { ...q.budget, mount: 180 },
    reach: 7.425,
  })
  assert.equal(q.budget.mount, 100)
})

test('不截取否定句，混合意图、错单位与越界值均不执行', () => {
  for (const s of [
    '不要按左端定位',
    '按右端定位并改底板',
    '外伸改为10',
    '外伸改到3mm',
    '外伸改为10.5000001毫米',
    '测点投影设为201μm',
    '离挡间隙设为0.1mm',
    '外伸改为10 mm，随即下载',
  ])
    assert.equal(instruction(s, t), undefined)
})

test('换工件、条件变化、端面错配或缺少极限几何时拒收旧结果', () => {
  assert.equal(belongs(d, q), true)
  for (const patch of [
    { access: 'none' },
    { reach: 7.425 },
    { checksum: 'x' },
    { end: 'R' },
    { trial: { ...q.trial, pitch: 21 } },
    { budget: { ...q.budget, mount: 110 } },
  ])
    assert.equal(belongs(d, { ...q, ...patch }), false)
  assert.equal(belongs({ ...d, meshes: d.meshes.slice(1) }, q), false)
  assert.equal(belongs({ ...d, report: { ...t, provisional: false } }, q), false)
})

test('公称命中后仍区分极限错段、装入干涉与安装条件缺失', () => {
  const ok = { support: { state: 'seated' }, rays: [{ hit: 'target' }] }
  const bad = { support: { state: 'interference' }, rays: [] }
  const study = { ...t, issues: ['outside'], poses: [ok, { ...ok, rays: [{ hit: 'other' }] }, ok, ok] }
  assert.equal(conclusion(study), '公称命中，极限测错段')
  assert.equal(conclusion({ ...study, poses: [ok, ok, ok, bad] }), '装入时台肩干涉')
  assert.equal(conclusion({ ...study, poses: [ok, bad, ok, bad] }), '极限位置台肩干涉')
  assert.equal(conclusion({ ...study, issues: ['access'] }), '这一端没有安装条件')
})

test('下载逐字节验摘要并绑定本次尺寸、试算和候选属性', async () => {
  const manifest = {
    format: 'cad-design/M12-fence-candidate-1',
    provisional: true,
    mm: t.reach,
    sha256: { 'study.json': d.fingerprint },
  }
  const p = {
    manifest,
    archive: btoa('test'),
    sha256: createHash('sha256').update('test').digest('hex'),
  }
  assert.equal(await (await verifiedFile(d, p)).text(), 'test')
  for (const delta of [{ mm: 10.5 }, { provisional: false }, { sha256: {} }])
    await assert.rejects(verifiedFile(d, { ...p, manifest: { ...manifest, ...delta } }), /试算不一致/)
  await assert.rejects(verifiedFile(d, { ...p, archive: btoa('tampered') }), /摘要不符/)
  await assert.rejects(verifiedFile({ ...d, report: { ...t, issues: ['outside'] } }, p), /试算不一致/)
})
