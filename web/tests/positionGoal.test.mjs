import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  approval,
  available,
  checkReview,
  decision,
  impact,
  result,
  verifyChange,
} from '../src/dutyChangeStudy.ts'
import { verifyBoard } from '../src/dutyStudy.ts'
import { assertEdition } from '../src/recordStudy.ts'
import { validate } from '../src/partStudy.ts'

const journal = (name) =>
  JSON.parse(
    readFileSync(new URL(`../../docs/evidence/data/v048/${name}/journal.json`, import.meta.url))
  )
const { study, D, impossible, boundary, protected: hold } = journal('service')
const [a, b] = study.report.slots

test('E 在手动两种调整之间，D 沿用会达不到新增目标', () => {
  for (const proof of [study, D, impossible, boundary, hold]) checkReview(proof)
  assert.deepEqual(available(a), ['goal', 'nearest', 'margin', 'defer'])
  assert.deepEqual(available(b), ['keep', 'defer'])
  assert.deepEqual(
    ['nearest', 'goal', 'margin'].map((m) => result(a, m).reach),
    [7.1, 6.6, 6.05]
  )
  assert.equal(result(a, 'goal').slack, 0.5)
  assert.equal(study.report.objective.worst.distance, 1)
  assert.equal(D.report.slots[0].check.report.outcome, 'keep')
  assert.equal(result(D.report.slots[0], 'goal').reach, 7.1)
  assert.equal(boundary.report.objective.reach, 6.05)
  assert.equal(impossible.report.objective.status, 'insufficient')
  assert.equal(hold.report.objective.status, 'protected')
})

test('委托不能授权硬点变更，保护项不能替换或暂缓', () => {
  assert.equal(impact(a, 'goal').scope, 'hard')
  assert.throws(() => decision(a, 'goal', '   '))
  for (const modes of [
    ['goal', 'defer'],
    ['margin', 'keep'],
    ['nearest', 'keep'],
    ['defer', 'keep'],
    ['goal', 'goal'],
  ]) {
    assert.throws(() => approval(study, modes, ['Q48', 'Q48'], '核实'))
  }
  for (const p of [hold, impossible])
    assert.throws(() => approval(p, ['goal', 'keep'], ['同意', ''], '确认'))
  const cmd = approval(study, ['goal', 'keep'], ['核准调整', ''], '按分工复核')
  assert.equal(cmd.actions[0].amendment.after, 6.6)
  assert.equal(cmd.actions[1].amendment, null)
  assert.equal(cmd.query.goal.target, a.target.key)
})

test('篡改限制、端面、定位距离、原位、另一工位和目标标签均被拦截', () => {
  for (const mutate of [
    (r) => delete r.query.goal,
    (r) => delete r.objective,
    (r) => (r.objective.target = b.target.key),
    (r) => (r.objective.owner = 'B'),
    (r) => (r.objective.protected = 'A'),
    (r) => (r.objective.allowedY[0] = 5.39999),
    (r) => (r.objective.allowedReach[1] = 6.601),
    (r) => (r.objective.worst.distance = 0.99),
    (r) => (r.objective.worst.ray = 'P01'),
    (r) => (r.objective.minimum = 0.500001),
    (r) => (r.objective.side = 'right'),
    (r) => (r.objective.end = 'e'.repeat(64)),
    (r) => (r.slots[1].byGoal = a.byGoal),
    (r) => (r.slots[0].byGoal.report.reach = 8),
    (r) => (r.slots[0].byGoal.report.proposal.geometry.ok = false),
    (r) => (r.slots[0].byGoal.report.proposal.fixedIssues = ['blocked']),
    (r) => (r.slots[0].byGoal.report.proposal.slack = 0.499999),
    (r) => (r.slots[0].byGoal.report.proposal.reach = 6.599),
    (r) => (r.slots[0].byGoal.report.impact.requiresChange = false),
  ]) {
    const copy = structuredClone(study)
    mutate(copy.report)
    assert.throws(() => checkReview(copy), String(mutate))
  }
})

for (const path of ['cpu', 'gl', 'transfer']) {
  test(`${path} 重开保留原话、目标、授权与两项修订`, () => {
    const j = journal(path)
    for (const row of [j.before, j.history, j.board]) {
      verifyBoard(row, row.ref.id, row.form)
      verifyChange(row)
      for (const { item } of row.stations) assertEdition(item, item.ref.id)
    }
    assert.equal(j.board.change.command.query.goal.text, study.report.query.goal.text)
    assert.deepEqual(j.board.stations[1].item.control, j.before.stations[1].item.control)
    const bad = structuredClone(j.board)
    bad.change.command.query.goal.text = '定位余量至少1mm'
    assert.throws(() => verifyChange(bad))
    const other = structuredClone(j.board)
    other.change.command.actions[1].decision = 'defer'
    assert.throws(() => verifyChange(other))
  })
}

test('工装清单与同一版核准的委托相符', () => {
  const { board, checked } = journal('transfer')
  validate(board, checked, true)
  for (const change of [
    (r) => delete r.instruction,
    (r) => delete r.objective,
    (r) => (r.objective.minimum = 0.7),
    (r) => (r.objective.protected = 'A'),
    (r) => (r.objective.reach = 7.1),
  ]) {
    const x = structuredClone(checked)
    change(x.report)
    assert.throws(() => validate(board, x, true))
  }
})
