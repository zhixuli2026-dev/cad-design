import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { assertComparison, assertAdoption, assertEdition } from '../src/recordStudy.ts'

const { original, derived } = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v039/web/journal.json', import.meta.url), 'utf8')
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

test('the independently archived study can be adopted from this revision', () => {
  assertComparison(original, q, fixture())
  assertAdoption(original, fixture(), derived, accepted)
  assertEdition(derived, derived.ref.id)
})

for (const [field, bad] of [
  ['report.query.base.seal', '0'.repeat(64)],
  ['report.source', '1'.repeat(64)],
  ['report.new.sha256', r.old.sha256],
  ['report.choices.1.land.diameter', 30],
  ['report.axes.0.0', -7],
  ['report.proposal.axes.0.1', 0],
  ['newStudy.rays.1.name', 'L4'],
  ['report.proposal.extremes.0.hits.1', 'other'],
  ['report.proposal.geometry.ok', false],
  ['report.proposal.y', 3],
  ['report.proposal.fixedIssues.0', 'travel'],
  ['report.outcome', 'keep'],
  ['newStudy.request.offset', 0],
  ['nextStudy.request.basis', r.old.basis],
  ['report.current.end.side', 'right'],
  ['proposedStop', null],
]) {
  test('reject an inconsistent assessment of ' + field, () => {
    const x = fixture()
    const path = field.split('.')
    const last = path.pop()
    path.reduce((obj, k) => obj[k], x)[last] = bad
    assert.throws(() => assertComparison(original, q, x))
  })
}
test('an older acknowledgement or a changed explanation cannot become the new baseline', () => {
  assert.throws(() => assertAdoption(original, fixture(), original, accepted))
  assert.throws(() => assertAdoption(original, fixture(), { ...derived, reason: '自动推荐' }, accepted))
  assert.throws(() => assertAdoption(original, fixture(), { ...derived, change: null }, accepted))
  const bad = structuredClone(derived)
  bad.change.report.proposal.y = original.location.midY
  assert.throws(() => assertEdition(bad, bad.ref.id))
})
