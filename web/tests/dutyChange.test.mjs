import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  approval,
  available,
  checkReview,
  decision,
  result,
  verifyChange,
} from '../src/dutyChangeStudy.ts'
import { verifyBoard } from '../src/dutyStudy.ts'
import { assertEdition } from '../src/recordStudy.ts'

const { before, D, wrong, board, history } = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v045/service/journal.json', import.meta.url))
)
const proof = board.change.review
const [a, b] = proof.report.slots

test('两次硬点声明、换件与返回历史都能按版打开', () => {
  for (const row of [before, board, history]) {
    verifyBoard(row, row.ref.id, row.form)
    verifyChange(row)
    for (const { item } of row.stations) assertEdition(item, item.ref.id)
  }
  assert.deepEqual(before.links, history.links)
  assert.equal(history.latest.id, board.ref.id)
  assert.deepEqual(board.stations[1].item.control, before.stations[1].item.control)
  assert.notDeepEqual(before.links[1], board.links[1])
})

test('D 仍准许原位，E 只有 A 要调整，禁止用另建绕开硬点', () => {
  for (const p of [D, proof]) checkReview(p)
  for (const x of D.report.slots) assert.deepEqual(available(x), ['keep', 'defer'])
  assert.deepEqual(available(a), ['nearest', 'margin', 'defer'])
  assert.deepEqual(available(b), ['keep', 'defer'])
  assert.equal(result(a, 'nearest').reach, 7.1)
  assert.equal(result(a, 'margin').reach, 6.05)
  assert.equal(result(a, 'defer'), null)
  for (const mode of ['keep', 'new']) assert.throws(() => decision(a, mode, '已确认'))
  assert.throws(() => decision(b, 'margin', '已确认'))
  const released = structuredClone(b)
  delete released.check.report.control
  assert.ok(available(released).includes('new'))
})

test('两段互换且无重合时不能按直径认领', () => {
  checkReview(wrong)
  for (const v of wrong.report.slots) {
    assert.equal(v.overlap, 0)
    assert.throws(() => decision(v, 'keep', ''))
    assert.throws(() => decision(v, 'defer', ''))
  }
})

test('硬点依据逐项核对，整单备注不能替代', () => {
  assert.throws(() => approval(proof, ['nearest', 'keep'], [' ', ''], '已确认'))
  assert.throws(() => approval(proof, ['defer', 'defer'], ['', ''], '已有记录'))
  assert.throws(() => approval(proof, ['defer', 'keep'], ['', ''], ' '))
  const hold = approval(proof, ['defer', 'keep'], ['', ''], '仅确认 B')
  assert.equal(hold.actions[0].reach, null)
  assert.equal(hold.actions[1].amendment, null)
  const cmd = approval(proof, ['nearest', 'keep'], [' 更改单签字 ', ''], ' 新件 ')
  assert.equal(cmd.expected, proof.fingerprint)
  assert.equal(cmd.reason, '新件')
  assert.deepEqual(cmd.actions[0].amendment, {
    rule: a.check.report.control.updated,
    before: 7.3,
    after: 7.1,
    reason: '更改单签字',
  })
  assert.equal(cmd.actions[1].reach, 17.425)
})

for (const [reason, edit] of Object.entries({
  错误射线: (s) => (s.worst.ray = 'P01'),
  测点与段边不符: (s) => (s.worst.rayY += 0.001),
  隐去最坏边距: (s) => (s.worst = null),
  错误方向: (s) => (s.worst.direction = 1),
  同径段偷换: (s) => (s.target = b.target),
  混用旧凭据: (s) => (s.near.report.query.base = b.prior),
  原位变化: (s) => (s.check.report.current.center[1] += 0.001),
})) {
  test('复核拒绝' + reason, () => {
    const copy = structuredClone(proof)
    edit(copy.report.slots[0])
    assert.throws(() => checkReview(copy))
  })
}

for (const [reason, edit] of Object.entries({
  伪造核准值: (o) => (o.change.command.actions[0].amendment.after = 7.1),
  旧版换成新件: (o) => (o.change.command.query.base = o.ref),
  遗漏沿用项: (o) => (o.stations[1] = null),
  拼接试算: (o) => (o.stations[0].item.change.fingerprint = a.near.fingerprint),
  交换分工: (o) => o.owners.reverse(),
})) {
  test('重开拒绝' + reason, () => {
    const copy = structuredClone(board)
    edit(copy)
    assert.throws(() => verifyChange(copy))
  })
}
