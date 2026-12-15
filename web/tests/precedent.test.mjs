import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { checkReview, approval, verifyChange } from '../src/dutyChangeStudy.ts'
import { verifyBoard } from '../src/dutyStudy.ts'
import { assertEdition } from '../src/recordStudy.ts'
import { validate } from '../src/partStudy.ts'

const journal = (name) =>
  JSON.parse(
    readFileSync(new URL(`../../docs/evidence/data/v049/${name}/journal.json`, import.meta.url))
  )
const service = journal('service')
const { board: active, changed, ignored } = service

for (const path of ['cpu', 'gl', 'service']) {
  test(`${path} 可回查原设计、当前职责与连续换件记录`, () => {
    const { old, prior, board, history } = journal(path)
    for (const row of [old, prior, board, history]) {
      verifyBoard(row, row.ref.id, row.form)
      verifyChange(row)
      for (const { item } of row.stations) assertEdition(item, item.ref.id)
    }
    const { review, command } = board.change
    assert.deepEqual(command.query.precedent, prior.ref)
    assert.deepEqual(review.report.comparison.basis.links, prior.links)
    assert.deepEqual(review.report.comparison.basis.source, prior.ref)
    assert.equal(review.report.comparison.result, path === 'gl' ? 'keep' : 'adjust')
    assert.notEqual(review.report.objective.target, review.report.comparison.basis.target)
    assert.deepEqual(prior.links, history.links)
    assert.equal(history.latest.id, board.ref.id)
    assert.equal('precedent' in prior.change.command.query, false)
  })
}
test('仅复用目标，不能复用原硬点批准', () => {
  const review = active.change.review
  assert.throws(() => approval(review, ['goal', 'keep'], ['', ''], '同上次'))
  const cmd = approval(review, ['goal', 'keep'], ['第 4 版就绪', ''], '按当前定位条件重查')
  assert.equal(cmd.actions[0].amendment.before, 7.1)
  assert.equal(cmd.actions[0].amendment.after, 6.6)
  assert.equal(cmd.actions[0].amendment.rule, service.prior.stations[0].item.control.updated)
  assert.equal(cmd.actions[1].amendment, null)
  const second = journal('gl').board.change.review
  assert.ok(
    approval(second, ['goal', 'keep'], ['', ''], '两项可沿用').actions.every((a) => a.amendment === null)
  )
})

test('改写 0.8 和忽略先例可各自独立复核', () => {
  checkReview(changed)
  checkReview(ignored)
  assert.equal(changed.report.comparison.basis.minimum, 0.5)
  assert.equal(changed.report.objective.minimum, 0.8)
  assert.equal(changed.report.comparison.changedGoal, true)
  assert.equal(changed.report.objective.reach, 6.3)
  assert.ok(!ignored.report.query.precedent && !ignored.report.comparison && !ignored.report.objective)
  assert.throws(() => approval(ignored, ['goal', 'keep'], ['同意', ''], '本次'))
})

test('更改历史改动、原件、方向、余量和本次结论后都要拒绝', () => {
  for (const alter of [
    (r) => (r.comparison.atCurrent = 0.5),
    (r) => (r.comparison.currentWindow = [4.4, 7]),
    (r) => r.comparison.basis.links.reverse(),
    (r) => (r.comparison.basis.workpiece = r.query.sha256),
    (r) => (r.comparison.basis.target = r.objective.target),
    (r) => (r.comparison.basis.side = 'right'),
    (r) => (r.comparison.basis.achieved = 0.4),
    (r) => (r.comparison.basis.evidence = 'tested'),
    (r) => (r.comparison.basis.after = 7.3),
    (r) => (r.comparison.basis.axis = 'X'),
    (r) => (r.comparison.result = 'keep'),
    (r) => (r.comparison.changedGoal = true),
    (r) => delete r.query.precedent,
    (r) => delete r.comparison,
    (r) => (r.query.precedent.seal = 'f'.repeat(64)),
  ]) {
    const clone = structuredClone(active.change.review)
    alter(clone.report)
    assert.throws(() => checkReview(clone), String(alter))
  }
})

test('不接受重开时换来源、换系列、倒置版次或拿另一项授权', () => {
  for (const alter of [
    (x) => (x.review.report.comparison.basis.series = 'other'),
    (x) => (x.review.report.comparison.basis.revision = 4),
    (x) => (x.command.query.precedent.id = active.ref.id),
    (x) => (x.command.actions[0].amendment.rule = service.old.links[0].id),
    (x) => delete x.command.query.precedent,
  ]) {
    const row = structuredClone(active)
    alter(row.change)
    assert.throws(() => verifyChange(row), String(alter))
  }
})

test('交接引用必须指向同一次采用', () => {
  validate(active, service.checked, true)
  for (const alter of [
    (r) => delete r.comparison,
    (r) => (r.comparison.basis.source.id = active.ref.id),
    (r) => (r.comparison.basis.revision = 2),
    (r) => (r.comparison.basis.minimum = 0.6),
    (r) => (r.comparison.atCurrent = 0.1),
    (r) => (r.comparison.result = 'keep'),
    (r) => (r.comparison.changedGoal = true),
  ]) {
    const copy = structuredClone(service.checked)
    alter(copy.report)
    assert.throws(() => validate(active, copy, true), String(alter))
  }
})
