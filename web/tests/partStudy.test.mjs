import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { validate, archive, amount, query, bind } from '../src/partStudy.ts'
const data = (name) =>
  readFileSync(new URL('../../docs/evidence/data/v046/service/' + name, import.meta.url))
const { preview, missing, checked, queued, history, single } = JSON.parse(data('journal.json'))
function edition(x) {
  return structuredClone({
    ...x,
    dependencies: { sample: 'workpiece.step', files: { 'workpiece.step': x.source } },
    report: { reach: x.reach, request: { setup: x.setup } },
  })
}
function board({ report: r }) {
  return structuredClone({
    ...r,
    ref: r.query.base,
    form: { base: r.previous, reason: r.reason },
    targets: r.stations.map((s) => s.target),
    stations: r.stations.map((s) => ({ item: edition(s.after) })),
    change: {
      command: {
        actions: r.stations.map((s) => ({
          prior: s.before.ref,
          decision: s.decision,
          amendment: s.amendment,
        })),
      },
      review: {
        report: {
          source: r.stations[0].before.source,
          slots: r.stations.map((s) => ({ owner: s.owner })),
        },
      },
    },
  })
}
test('preview, absent files, queued, checked and later issue retain the exact board', () => {
  const origin = board(checked)
  assert.deepEqual(query(origin), checked.report.query)
  for (const row of [preview, missing, queued, checked, history])
    validate(origin, row, row !== preview && row !== queued)
  assert.throws(() => validate(origin, preview, true))
  assert.throws(() => validate(origin, checked, false))
})
test('one saved edition with only screw length changed', () => {
  const { before, after } = single.report.stations[0]
  const origin = { ...edition(after), mode: 'append' }
  validate(origin, single, true)
  assert.deepEqual(query(origin), single.report.query)
  assert.equal(amount(before, 'jaw'), amount(after, 'jaw'))
  assert.equal(amount(before, 'screw'), 11)
  assert.equal(amount(after, 'screw'), 10.5)
  assert.throws(() => bind(before, origin))
})
test('reject wrong station, issue, hard point or mixed source', () => {
  for (const edit of [
    (s) => (s.target = 'L4'),
    (s) => (s.owner = 'B'),
    (s) => (s.before.ref.seal = '1'.repeat(64)),
    (s) => (s.after.source = s.before.source),
    (s) => (s.after.control.datumY += 1),
    (s) => (s.after.control.updated = s.before.control.updated),
    (s) => s.after.latest.revision--,
    (s) => (s.decision = 'keep'),
    (s) => (s.amendment.reason = 'stale'),
  ]) {
    const x = structuredClone(checked)
    edit(x.report.stations[0])
    assert.throws(() => validate(board(checked), x, true))
  }
})
test('reject duplicate installation, swapped model, invalid file status, stage counted twice or false reuse', () => {
  for (const edit of [
    (s) => s.after.evidence.parts.screw.poses.fill(s.after.evidence.parts.screw.poses[0]),
    (s) => s.after.evidence.parts.screw.poses[1].translate[2]++,
    (s) => (s.after.evidence.parts.jaw.step = s.before.evidence.parts.jaw.step),
    (s) => s.after.evidence.parts.fence.value++,
    (s) => (s.after.evidence.parts.jaw.poses[0].rotateZ = 0),
    (s) => (s.after.job.phase = 'queued'),
    (s) => (s.after.state = 'missing'),
    (s) => (s.after.job.file = null),
    (s) => s.lines[1].quantity--,
    (s) => s.lines[2].quantity++,
    (s) => (s.lines[0].result = 'same'),
    (s) => (s.lines[1].same.document = false),
    (s) => (s.lines[0].plan = 'keep'),
  ]) {
    const x = structuredClone(checked)
    edit(x.report.stations[0])
    assert.throws(() => validate(board(checked), x, true))
  }
})
test('incomplete inspection cannot claim completion or equality', () => {
  const x = structuredClone(missing)
  x.report.complete = true
  assert.throws(() => validate(board(checked), x, true))
  x.report.complete = false
  x.report.stations[0].lines[1].result = 'same'
  assert.throws(() => validate(board(checked), x, true))
})
function download(x, headers = {}, replace = false) {
  const body = data(x.report.complete ? 'handover.zip' : 'missing.zip')
  const sha = createHash('sha256').update(body).digest('hex')
  if (replace) body[20] ^= 1
  return new Response(body, {
    headers: {
      'Content-Type': 'application/zip',
      'Content-Disposition':
        'attachment; filename="m12-' +
        x.report.query.base.id.slice(0, 8) +
        '-parts-' +
        (x.report.complete ? 'checked' : 'partial') +
        '.zip"',
      'Content-Length': String(body.length),
      'X-Cad-Parts': x.fingerprint,
      'X-Cad-Sha256': sha,
      ...headers,
    },
  })
}
test('check real partial and complete downloads against the receipt', async () => {
  for (const x of [missing, checked]) {
    const got = await archive(x, download(x))
    assert.ok(got.name.endsWith(x === missing ? 'partial.zip' : 'checked.zip'))
    assert.deepEqual(Buffer.from(got.bytes), data(x === missing ? 'missing.zip' : 'handover.zip'))
  }
  await assert.rejects(archive(checked, download(checked, {}, true)))
  await assert.rejects(archive(history, download(checked)))
  await assert.rejects(archive(preview, download(preview)))
  for (const headers of [
    { 'Content-Length': '0' },
    { 'Content-Length': '1' },
    { 'Content-Type': 'text/html' },
    { 'Content-Disposition': 'attachment' },
    { 'X-Cad-Parts': single.fingerprint },
  ]) {
    await assert.rejects(archive(checked, download(checked, headers)))
  }
})
