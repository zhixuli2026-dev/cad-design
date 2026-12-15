import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readProgress } from '../src/partStudy.ts'

const frames = (name) =>
  JSON.parse(
    readFileSync(new URL('../../docs/evidence/data/v047/cpu/' + name + '.json', import.meta.url))
  )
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

const cold = frames('cold')
const expected = cold.at(-1).proof
const origin = board(expected)
const encode = (rows) => new TextEncoder().encode(rows.map((row) => JSON.stringify(row) + '\n').join(''))
const response = (body, type = 'application/x-ndjson') =>
  new Response(body, { headers: { 'Content-Type': type } })
const parse = (rows, fresh = false) =>
  readProgress(origin, fresh, response(encode(rows)), new AbortController().signal, () => {})
test('consume real UTF-8 records split across chunks with no premature export', async () => {
  const data = encode(cold)
  const partial = []
  const stream = new ReadableStream({
    start(controller) {
      for (let i = 0; i < data.length; i += 29) controller.enqueue(data.slice(i, i + 29))
      controller.close()
    },
  })
  const got = await readProgress(origin, false, response(stream), new AbortController().signal, (x) =>
    partial.push(x)
  )
  assert.deepEqual(got.receipt, expected)
  assert.deepEqual(
    partial.map((x) => x.count),
    [0, 1, 2, 3, 4]
  )
  assert.ok(partial.every((x) => !x.report.complete && !x.report.checked))
  assert.equal(partial[1].report.stations[0].lines[0].result, 'unknown')
  assert.equal(partial[2].report.stations[0].lines[0].result, 'changed')
  assert.equal(partial[2].report.stations[1].lines[0].result, 'unknown')
  assert.equal(partial[4].report.stations[1].lines[0].result, 'same')
})
test('fresh and warm reports agree on every delivered field', async () => {
  const again = await parse(frames('warm'))
  const fresh = await parse(frames('force'), true)
  assert.ok(again.progress.steps.every((x) => x.mode === 'retained'))
  assert.ok(fresh.progress.steps.every((x) => x.mode === 'computed'))
  assert.deepEqual(again.receipt, fresh.receipt)
  await assert.rejects(parse(frames('warm'), true))
  const mixed = frames('force')
  mixed[1].mode = 'retained'
  await assert.rejects(parse(mixed, true))
})
test('reject mixed or damaged observations even if the final receipt is intact', async () => {
  for (const change of [
    (a) => (a[1].index = 1),
    (a) => (a[1].when = 'after'),
    (a) => (a[1].ref.id = a[2].ref.id),
    (a) => (a[1].mode = 'incomplete'),
    (a) => a[1].evidence.parts.screw.poses.pop(),
    (a) => a[1].lines[1].quantity++,
    (a) => (a[1].state = 'missing'),
    (a) => (a[2].lines[0].result = 'same'),
    (a) => a[3].evidence.parts.screw.volume++,
    (a) => (a[0].proof.report.stations[0].before.packageSeal = ''),
    (a) => a[0].proof.report.stations[0].before.job.attempt++,
    (a) => (a[1].type = 'foreign'),
    (a) => a.splice(1, 1),
    (a) => a.splice(1, 0, a[1]),
    (a) => a.push(a.at(-1)),
    (a) => a.splice(1, 0, a[0]),
    (a) => (a.at(-1).proof.report.complete = false),
  ]) {
    const copy = structuredClone(cold)
    change(copy)
    await assert.rejects(parse(copy))
  }
})
test('interruption, bad types, oversized frames and stale terminals fail closed', async () => {
  for (let i = 0; i < cold.length; i++) await assert.rejects(parse(cold.slice(0, i)))
  const signal = new AbortController().signal
  for (const r of [
    response(encode(cold).slice(0, -1)),
    response(encode(cold), 'application/json'),
    response(new Uint8Array(2 * 1024 * 1024 + 1)),
    response(new Uint8Array([0xff])),
  ]) {
    await assert.rejects(readProgress(origin, false, r, signal, () => {}))
  }
  await assert.rejects(parse([...cold.slice(0, -1), { type: 'error', reason: 'changed' }]), /已变化/)
  await assert.rejects(parse([{ type: 'error', reason: 'unavailable' }]), /中断/)
})
test('stop midway through a buffered response discards all later records', async () => {
  const c = new AbortController(),
    seen = []
  await assert.rejects(
    readProgress(origin, false, response(encode(cold)), c.signal, (p) => {
      seen.push(p.count)
      if (p.count === 1) c.abort()
    }),
    { name: 'AbortError' }
  )
  assert.deepEqual(seen, [0, 1])
  assert.deepEqual((await parse(cold)).receipt, expected)
})
