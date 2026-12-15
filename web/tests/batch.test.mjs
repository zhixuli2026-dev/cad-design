import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { checkProof, checkRecord, checkView, equal, reason, span } from '../src/batchStudy.ts'

const source = (key) =>
  JSON.parse(
    readFileSync(
      new URL('../../docs/evidence/data/v050/' + key + '/journal.json', import.meta.url),
      'utf8'
    )
  )
const service = source('service')
const first = service.first
const q = first.form.query

test('versioned study and original counterfactual inputs survive reopening', () => {
  for (const name of ['service', 'gl', 'cpu', 'transfer']) {
    const data = source(name)
    for (const record of [data.first, data.second, data.third, data.prior].filter(Boolean)) {
      checkRecord(record, record.ref.id, record.form)
    }
  }
  for (const p of Object.values(service.studies)) checkProof(p, p.report.query)
  assert.equal(span(first.proof.report.decision.intersection), '5 至 8.35')
  assert.equal(reason(first.proof.report.decision.first), 'Ø20 · P01 · 超出量程')
})
test('acknowledgements belong to an ordered pair', () => {
  const { form, proof } = structuredClone(first)
  assert.throws(() => checkProof(proof, { ...q, parts: [...q.parts].reverse() }))
  assert.throws(() =>
    checkRecord(first, form.operation, { ...form, confirm: [...form.confirm].reverse() })
  )
  assert.throws(() => checkRecord(first, form.operation, { ...form, expected: '0'.repeat(64) }))
  assert.throws(() => checkRecord(first, form.operation, { ...form, decision: 'authorize' }))
  assert.equal(equal({ a: 3, b: [1] }, { b: [1], a: 3 }), true)
  assert.equal(equal([1], { 0: 1 }), false)
})
for (const [name, change] of Object.entries({
  source: (r) => {
    r.states[0].source = r.states[1].source
  },
  stale: (r) => {
    r.query.screen = true
  },
  shifted: (r) => {
    r.states[1].beams[1].trial[0] += 1
  },
  unverified: (r) => {
    r.states[1].geometry = null
  },
  miss: (r) => {
    r.states[0].beams[0].hit = 'other'
  },
  margin: (r) => {
    r.states[0].beams[0].coverage.margin = 2
  },
  outcome: (r) => {
    r.decision.outcome = 'range'
  },
  shared: (r) => {
    r.states[0].reach = 6.6
  },
  extension: (r) => {
    r.decision.range.suggestion = 5.644
  },
  orientation: (r) => {
    r.states[1].end.side = 'right'
  },
  unsafe: (r) => {
    r.provisional = false
  },
})) {
  test('reject mismatched study ' + name, () => {
    const copy = structuredClone(service.second.proof)
    change(copy.report)
    assert.throws(() => checkProof(copy, service.second.form.query))
  })
}
test('a longer range cannot override a blocked probe', () => {
  const copy = structuredClone(service.studies.screen)
  copy.report.decision.range.suggestion = 7
  assert.throws(() => checkProof(copy, copy.report.query))
})
test('changed workpiece must not be rendered against an older study', () => {
  const x = {
    ...first.proof,
    views: first.proof.report.states.map((r) => ({
      part: { part: { axis: r.axis }, diameter: r.diameter, sha256: r.source, basis: r.basis },
      scene: {
        placement: r.placement,
        target: r.land,
        datum: r.end,
        request: { pitch: q.pitch, delta: 0 },
        rays: r.beams,
      },
      stop: {},
      result: { trial: { cut: r.cut } },
    })),
  }
  checkView(x, q, first)
  assert.throws(() => checkView(x, q, service.second))
  x.views[0].part.sha256 = service.third.form.query.parts[0].sha256
  assert.throws(() => checkView(x, q))
})
