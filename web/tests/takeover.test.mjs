import { test } from 'node:test'
import { strict as assert } from 'node:assert'
import { readFileSync } from 'node:fs'
import { checked } from '../src/metrologyStudy.ts'
import { verify, checkAnswer, address, focusParam, validateNote } from '../src/takeoverStudy.ts'

const j = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v056/service/journal.json', import.meta.url), 'utf8')
)
const w = j.initial,
  ref = j.first.ref
w.assembly.views = Object.fromEntries(
  Object.entries(w.boxes).map(([d, rows]) => [
    d,
    Object.fromEntries(Object.keys(rows).map((k) => [k, {}])),
  ])
)
const initial = { d: 20, part: 'shaft', mode: 'installed', code: 'P01', pose: 'nominal' }
function read(s, n = null) {
  checked(s.data, s.data.parent, s.assembly, { identity: ref.id })
  verify(s, ref.id, ref.seal, n)
}
test('Both installed assemblies match their placed source and pinned versions', () => {
  read(w)
  assert.deepEqual(j.warm, [20, 32])
  const f = { ...initial, d: 32, part: 'seat', mode: 'section', code: 'P02', pose: 'near' }
  const params = new URLSearchParams(address('?practice=1&records=&cpu', ref, f, j.root.ref))
  assert.deepEqual(focusParam(params, initial), f)
  assert.equal(params.get('stamp'), j.root.ref.seal)
  assert.equal(params.get('basis'), ref.seal)
  assert.ok(params.has('cpu'))
  assert.deepEqual(
    focusParam(new URLSearchParams('object=__proto__&ray=P04&view=bad&d=50&pose=no'), initial),
    initial
  )
})
for (const [k, a] of Object.entries(j.cases)) {
  test('Validate service response ' + k, () => {
    const q = a.analysis?.report.query ?? { meter: ref }
    checkAnswer(w, q, a)
    if (a.analysis) {
      const preview = a.analysis.report.after
      checked({ ...w.data, preview }, w.data.parent, w.assembly, {
        base: ref,
        spec: preview.report.spec,
        intent: '',
      })
      assert.throws(() => checkAnswer(w, { ...q, target: 23 }, a))
    }
  })
}
test('A notice is pinned to a specific version, statement and result', () => {
  const stock = { ...w, notes: [j.root, j.line], selected: j.cases.root }
  read(stock, j.root.ref)
  assert.throws(() => read(stock, j.line.ref))
  assert.throws(() => read(stock))
  assert.throws(() => validateNote(j.root, j.second.ref))
  assert.throws(() => validateNote(j.root, ref, j.line.form))
  validateNote(j.line, ref, j.line.form)
})
test('Withdraw access on stale links or mismatched placed parts', () => {
  for (const change of [
    (s) => s.project.history.reverse(),
    (s) => s.project.history[1].latest.revision++,
    (s) => (s.project.locked = true),
    (s) => (s.project.history[2].ref.id = ref.id),
    (s) => (s.project.history[3].expected = ref.seal),
    (s) => s.boxes[20].shaft[4]++,
    (s) => s.boxes[32].shaft[2]++,
    (s) => delete s.assembly.views[20].shaft,
    (s) => (s.data.record.latest = j.second.ref),
  ]) {
    const s = structuredClone(w)
    change(s)
    assert.throws(() => read(s))
  }
})
test('Reject incorrect people, affected uses, limits and derived eligibility', () => {
  for (const change of [
    (s) => (s.production = true),
    (s) => (s.accepted = true),
    (s) => (s.qualified = true),
    (s) => s.modifiedBodies.push('shaft'),
    (s) => (s.pending = []),
    (s) => (s.focus[3] = 'bogus'),
    (s) => (s.states[0].lines[0].action = 'check'),
    (s) => s.affected.pop(),
    (s) => (s.primary = 'method'),
    (s) => (s.states[1].lines[0].physical.margin = 1),
    (s) => s.screen.common.push(120),
    (s) => s.screen.windows[32][2].grid.push(40.47),
    (s) => (s.screen.windows[20][3].flank = true),
    (s) => (s.canTry = false),
    (s) => (s.states[1].axisAfter = 0.1),
  ]) {
    const r = structuredClone(j.cases.root)
    change(r.analysis.report)
    assert.throws(() => checkAnswer(w, j.root.form.query, r))
  }
})
