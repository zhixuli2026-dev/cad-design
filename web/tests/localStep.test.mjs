import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { assertComparison, assertAdoption, assertEdition } from '../src/recordStudy.ts'
import { fileHeader, readLocalPart, postPart } from '../src/localStep.ts'

const { original, derived } = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v040/web/journal.json', import.meta.url), 'utf8')
)
const r = derived.change.report
const q = r.query
const trial = original.report.request.parent.request.trial

function model(id, state) {
  return [
    {
      ...id,
      diameter: 32,
      part: {
        axis: 'Z',
        center: id.center,
        rotation: id.rotation,
        unit: 'mm',
        length: 72,
        lands: r.choices.map((x) => x.land),
      },
    },
    {
      ...state,
      datum: state.end,
      placement: { center: state.center, localCenter: id.center, rotation: id.rotation },
      request: { source: trial.source, basis: id.basis, sha256: id.sha256, offset: state.center[1] },
    },
  ]
}

function fixture() {
  const [oldPart, oldStudy] = model(r.old, r.original)
  const [newPart, newStudy] = model(r.new, r.current)
  const nextStudy = model(r.new, r.proposal.at)[1]
  return JSON.parse(
    JSON.stringify({
      ...derived.change,
      oldPart,
      oldStudy,
      newPart,
      newStudy,
      nextStudy,
      proposedStop: {},
      data: { source: trial.source },
      result: { trial: { geometry: original.dependencies.window } },
    })
  )
}

const accepted = {
  operation: derived.ref.id,
  title: derived.title,
  reason: derived.reason,
  todo: derived.todo,
}

test('a locally chosen part and its sealed report can be reopened', () => {
  assertComparison(original, q, fixture())
  assertAdoption(original, fixture(), derived, accepted)
  assertEdition(derived, derived.ref.id)
})

for (const [field, bad] of [
  ['newPart.part.axis', 'X'],
  ['newPart.part.unit', 'in'],
  ['newPart.part.rotation.1.2', -1],
  ['newPart.part.center.2', 46],
  ['newPart.part.length', 75],
  ['oldStudy.placement.localCenter.1', 0],
  ['newStudy.placement.rotation.2.1', 1],
  ['report.query.size', 0],
  ['report.query.axis', null],
  ['report.query.sha256', r.old.sha256],
]) {
  test('mismatched file comparison ' + field, () => {
    const x = fixture()
    const path = field.split('.')
    const last = path.pop()
    path.reduce((obj, k) => obj[k], x)[last] = bad
    assert.throws(() => assertComparison(original, x.report.query, x))
  })
}

test('file hashing works with duplicate names and format case', async () => {
  const controller = new AbortController()
  const read = (name, part) =>
    readLocalPart(
      new File(
        [readFileSync(new URL('../../docs/evidence/data/v040/' + part + '.step', import.meta.url))],
        name
      ),
      controller.signal
    )
  const a = await read('工件.STP', 'A'),
    alias = await read('副本.step', 'A'),
    b = await read('工件.STP', 'B')
  assert.equal(a.sha256, q.sha256)
  assert.equal(a.raw.size, q.size)
  assert.equal(a.sha256, alias.sha256)
  assert.notEqual(a.sha256, b.sha256)
  await assert.rejects(postPart('compare', b, controller.signal, q), /重新对照/)
  await assert.rejects(postPart('adopt', b, controller.signal, { query: q }), /重新对照/)
  await assert.rejects(read('fake.exe', 'A'), /\.step/)
  await assert.rejects(readLocalPart(new File([], 'a.step'), controller.signal), /2 MiB/)
  await assert.rejects(
    readLocalPart(new File([new Uint8Array(2 * 1024 * 1024 + 1)], 'a.step'), controller.signal),
    /2 MiB/
  )
  controller.abort()
  await assert.rejects(read('工件.step', 'A'), { name: 'AbortError' })
})

test('titles and engineering notes survive an ASCII-only upload header', () => {
  const text = '夹具⌀32 复核 F1 · 测量段 L4 𠀀'
  const data = { ...accepted, query: q, title: text, reason: text, todo: text }
  const h = fileHeader(data)
  assert.match(h, /^[\x20-\x7e]+$/)
  assert.deepEqual(JSON.parse(h), data)
})

test('an unrelated object cannot inherit the source receipt', () => {
  for (const change of [
    (x) => (x.dependencies.sample = 'catalog.step'),
    (x) => (x.change.report.query.axis = 'Y'),
    (x) => (x.change.report.query.sha256 = r.old.sha256),
  ]) {
    const item = structuredClone(derived)
    change(item)
    assert.throws(() => assertEdition(item, item.ref.id))
  }
})
