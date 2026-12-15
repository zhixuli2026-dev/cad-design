import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { assertExport, checkedFile, running, ticket } from '../src/exportStudy.ts'

const read = (file) =>
  readFileSync(new URL('../../docs/evidence/data/v043/service/' + file, import.meta.url))
const {
  versions: [old, changed],
  status: [first, last],
  during,
} = JSON.parse(read('journal.json'))
const raw = read('shifted.zip')
const headers = {
  'Content-Type': 'application/zip',
  'Content-Length': String(raw.length),
  'X-Cad-Export': first.job.id,
  'X-Cad-Record': first.base.id,
  'X-Cad-Seal': first.base.seal,
  'X-Cad-Sha256': first.job.file.sha256,
}

test('出件总是指向操作时的版本，新版本仅供导航', () => {
  assertExport(old, first)
  assertExport(changed, last)
  assertExport(old, during)
  assert.equal(running(during.job), true)
  assert.equal(running(first.job), false)
  assert.equal(first.latest.id, changed.ref.id)
  assert.equal(ticket(first).base.id, old.ref.id)
  assert.throws(() => ticket(during))
  assert.throws(() => assertExport(old, last))
  assert.throws(() => assertExport(changed, first))
})

test('拒绝错版、错件、错单位和非法阶段', () => {
  for (const edit of [
    (r) => {
      r.base.seal = last.base.seal
    },
    (r) => {
      r.series = last.base.id
    },
    (r) => {
      r.revision++
    },
    (r) => {
      r.latest.revision = 4
    },
    (r) => {
      r.source = last.source
    },
    (r) => {
      r.land = last.land
    },
    (r) => {
      r.reach = 6.3
    },
    (r) => {
      r.datum = 'F2'
    },
    (r) => {
      r.unit = 'inch'
    },
    (r) => {
      r.design = last.design
    },
    (r) => {
      r.job.phase = 'failed'
    },
    (r) => {
      r.job.phase = 'toString'
    },
    (r) => {
      r.job.file = null
    },
    (r) => {
      r.job.file.size = 0
    },
    (r) => {
      r.job.file.sha256 = 'abc'
    },
    (r) => {
      r.job.attempt = 2
    },
    (r) => {
      r.job.runs = 0
    },
    (r) => {
      r.job.previous = r.job.id
    },
    (r) => {
      r.job.updated = 'yesterday'
    },
  ]) {
    const r = structuredClone(first)
    edit(r)
    assert.throws(() => assertExport(old, r))
  }
})

test('下载绑定任务、记录和内容，文件名含系列、版次、测量段及外伸', async () => {
  const result = await checkedFile(old, first, new Response(raw, { headers }))
  assert.equal(
    result.name,
    `m12-${old.series.slice(0, 8)}-v04-L4-17.2mm-${first.job.id.slice(0, 8)}.zip`
  )
  assert.deepEqual(Buffer.from(result.bytes), raw)
  const corrupt = Buffer.from(raw)
  corrupt[128] ^= 1
  for (const [body, patch] of [
    [raw, { 'X-Cad-Export': last.job.id }],
    [raw, { 'X-Cad-Record': last.base.id }],
    [raw, { 'X-Cad-Seal': last.base.seal }],
    [raw, { 'X-Cad-Sha256': last.job.file.sha256 }],
    [raw, { 'Content-Type': 'application/json' }],
    [raw, { 'Content-Length': '123' }],
    [raw.subarray(0, 32), {}],
    [corrupt, {}],
    [read('D.zip'), {}],
  ])
    await assert.rejects(
      checkedFile(old, first, new Response(body, { headers: { ...headers, ...patch } }))
    )
})

test('已取消、排队、重算和写入中的任务不能领取', () => {
  for (const phase of ['cancelled', 'queued', 'original', 'fence', 'parts', 'checking', 'storing']) {
    const x = { ...first, job: { ...first.job, phase, file: null } }
    assertExport(old, x)
    assert.throws(() => ticket(x))
    assert.throws(() => assertExport(old, { ...x, job: { ...x.job, file: first.job.file } }))
  }
  const x = { ...first, job: { ...first.job, phase: 'failed', file: null, failure: 'storage' } }
  assertExport(old, x)
  assert.throws(() => ticket(x))
  assert.throws(() => assertExport(old, { ...x, job: { ...x.job, failure: 'bad' } }))
})
