import { strict as assert } from 'node:assert'
import { readFileSync } from 'node:fs'
import { createHash, randomUUID } from 'node:crypto'
import test from 'node:test'
import { readAssembly, receipt } from '../src/mechanismProgress.ts'

// The archived review has two different working positions and an external range decision.
const {
  original: base,
  first,
  second,
  limit: preview,
} = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v051/service/journal.json', import.meta.url), 'utf8')
)
const ticket = {
  attempt: randomUUID(),
  request: { spec: preview.report.spec, base: first.ref },
  fresh: false,
}
const open = { attempt: ticket.attempt, request: { review: base.ref, identity: null }, fresh: false }
function packets() {
  return [
    { type: 'source', origin: base.proof.fingerprint, record: first.ref },
    { type: 'plan', order: base.proof.report.states.map((s) => s.diameter), reused: true },
    ...preview.report.states.map((s, i) => ({
      type: 'position',
      diameter: s.diameter,
      reach: s.axial.reach,
      reused: i === 1,
    })),
    { type: 'result', record: first, preview },
  ].map((event) => ({ attempt: ticket.attempt, ...structuredClone(event) }))
}
const row = (v) => JSON.stringify(v) + '\n'
function encode(data = packets()) {
  const digest = createHash('sha256').update(row(data[4])).digest('hex')
  return data.map(row).join('') + row({ type: 'done', attempt: ticket.attempt, sha256: digest })
}
const type = 'application/x-ndjson; charset=utf-8'
function read(s, form = ticket, cb = () => {}, signal = new AbortController().signal, mime = type) {
  return readAssembly(new Response(s, { headers: { 'Content-Type': mime } }), form, base, signal, cb)
}
const text = encode()
test('split UTF8 and result event across arbitrary boundaries', async () => {
  const bytes = new TextEncoder().encode(text)
  const events = []
  const stream = new ReadableStream({
    start(c) {
      for (let i = 0; i < bytes.length; i += 41) c.enqueue(bytes.subarray(i, i + 41))
      c.close()
    },
  })
  const answer = await read(stream, ticket, (t) => events.push(t))
  assert.deepEqual(answer.record, first)
  assert.deepEqual(answer.preview, preview)
  assert.equal(events.length, 4)
  assert.equal(receipt(answer.positions), 'Ø20 重算，Ø32 沿用')
  assert.equal(receipt(answer.positions.map((p) => ({ ...p, reused: false }))), '两批均已重算')
  assert.equal(receipt(answer.positions.map((p) => ({ ...p, reused: true }))), '两批沿用已核对结果')
})
test('initial read, historical identity and forced calculation', async () => {
  const data = packets()
  data[0].record = null
  data[4].record = null
  for (const i of [1, 2, 3]) data[i].reused = false
  assert.equal((await read(encode(data), { ...open, fresh: true })).record, null)
  assert.deepEqual(
    (await read(text, { ...open, request: { ...open.request, identity: first.ref.id } })).record,
    first
  )
  await assert.rejects(read(text, { ...open, request: { ...open.request, identity: second.ref.id } }))
  await assert.rejects(read(text, { ...ticket, fresh: true }))
  data[2].reused = true
  await assert.rejects(read(encode(data), { ...open, fresh: true }))
})
for (const [name, change] of Object.entries({
  'different attempt': (r) => (r[3].attempt = randomUUID()),
  'wrong source': (r) => (r[0].origin = 'other'),
  'wrong base seal': (r) => (r[0].record.seal = second.ref.seal),
  'missing record': (r) => (r[0].record = null),
  'missing plan': (r) => (r[1].type = 'position'),
  'inverted order': (r) => r[1].order.reverse(),
  'repeated position': (r) => (r[3] = r[2]),
  'numeric flag': (r) => (r[3].reused = 1),
  'widened reach': (r) => (r[2].reach += 0.001),
  'wrong units': (r) => (r[3].reach = String(r[3].reach)),
  'result for another version': (r) => (r[4].record = second),
  'different origin': (r) => (r[4].preview.report.origin = first.ref.seal),
  'missing second pose': (r) => r[4].preview.report.states.pop(),
  'swapped final positions': (r) => r[4].preview.report.states.reverse(),
  'inconsistent result': (r) => (r[4].preview.report.states[1].axial.reach += 0.001),
})) {
  test(name + ' fails even with a valid closing hash', async () => {
    const data = packets()
    change(data)
    await assert.rejects(read(encode(data)))
  })
}
test('EOF must occur exactly after the digest and have valid UTF-8', async () => {
  for (const tail of ['\n', '\r', ' ', row({}), text]) await assert.rejects(read(text + tail))
  for (const n of [1, 2, 100]) await assert.rejects(read(text.slice(0, -n)))
  const body = text.slice(0, text.lastIndexOf('\n', text.length - 2) + 1)
  await assert.rejects(read(body))
  await assert.rejects(read(text.replace('"type":"result"', '"type": "result"')))
  await assert.rejects(read(text, ticket, undefined, undefined, 'application/json'))
  await assert.rejects(read(new Uint8Array([0xf0, 0x28, 0x8c, 0x28])))
  await assert.rejects(read(new Uint8Array(24 * 1024 * 1024 + 1)))
})
test('changed version, invalid input and unavailable storage remain distinct', async () => {
  for (const [reason, expected] of [
    ['changed', /已变化/],
    ['input', /安装条件/],
    ['unavailable', /交接包/],
  ]) {
    await assert.rejects(read(row({ attempt: ticket.attempt, type: 'error', reason })), expected)
  }
})
test('cancel after a position, even if the complete result is already buffered', async () => {
  const controller = new AbortController()
  await assert.rejects(
    read(
      text,
      ticket,
      (t) => {
        if (t.includes('Ø32')) controller.abort()
      },
      controller.signal
    ),
    { name: 'AbortError' }
  )
  await assert.rejects(read(text, ticket, undefined, controller.signal), { name: 'AbortError' })
})
test('an old attempt and a different review cannot populate a new panel', async () => {
  await assert.rejects(read(text, { ...ticket, attempt: randomUUID() }))
  await assert.rejects(
    read(text, { ...open, request: { review: { ...base.ref, id: randomUUID() }, identity: null } })
  )
})
