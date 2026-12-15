import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import {
  declaration,
  assertDeclared,
  assertEdition,
  applicable,
  amendmentFor,
  assertAdoption,
  assertSave,
} from '../src/recordStudy.ts'

const {
  versions: [first, locked, edit, kept, changed],
  fork,
  nearest,
} = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v042/series.json', import.meta.url), 'utf8')
)
const bind = declaration(first, 'hard', ' ' + locked.reason + ' ', locked.ref.id)
const amend = amendmentFor(changed.change.report, changed.control.reason)

function action(e) {
  const { ref, title, reason, todo } = e
  return { operation: ref.id, title, reason, todo }
}

test('补录外伸只能增加设计依据，不能替换工位几何或参照', () => {
  assert.equal(bind.decision, 'declare')
  assert.deepEqual([bind.side, bind.reach, bind.previous], ['left', 17.2, null])
  assertDeclared(first, bind, locked)
  assert.throws(() => assertDeclared(first, { ...bind, scope: 'trial' }, locked))
  assert.throws(() => assertDeclared(first, { ...bind, previous: edit.ref.id }, locked))
  assert.throws(() =>
    assertDeclared(first, bind, { ...locked, location: { ...locked.location, window: [-9, 3] } })
  )
  const release = declaration(edit, 'prefer', '改为建议', changed.ref.id)
  assert.deepEqual([release.decision, release.previous], ['release', locked.ref.id])
})

test('普通编辑和另存携带硬点，本版试值不跨版', () => {
  assert.equal(applicable(first), undefined)
  assert.equal(applicable({ ...locked, control: { ...locked.control, scope: 'trial' } }), undefined)
  for (const v of [edit, fork]) {
    const cmd = { ...action(v), mode: v.mode, view: v.view, base: v.base }
    assertSave(v, cmd, v, locked)
    assert.throws(() => assertSave({ ...v, control: undefined }, cmd, v, locked))
    assert.throws(() => assertSave({ ...v, control: { ...v.control, scope: 'prefer' } }, cmd, v, locked))
  }
})

test('换原点没有改硬点，换段必须显式选择变更', () => {
  assertAdoption(edit, kept.change, kept, action(kept))
  assert.throws(() => amendmentFor(kept.change.report, '没有冲突'))
  assert.throws(() => amendmentFor(changed.change.report, '  '))
  assert.deepEqual([amend.rule, amend.before, amend.after], [locked.ref.id, 17.2, 6.3])
  assertAdoption(kept, changed.change, changed, { ...action(changed), amendment: amend })
  for (const bad of [
    undefined,
    { ...amend, rule: kept.ref.id },
    { ...amend, reason: changed.reason },
    amendmentFor(nearest.report, changed.control.reason),
  ]) {
    assert.throws(() =>
      assertAdoption(kept, changed.change, changed, { ...action(changed), amendment: bad })
    )
  }
})

test('重开时拒绝总装坐标、变更历史和试算建议不一致的记录', () => {
  for (const x of [first, locked, edit, kept, changed, fork]) assertEdition(x, x.ref.id)
  for (const mutate of [
    (e) => {
      delete e.control
    },
    (e) => {
      e.control.side = 'right'
    },
    (e) => {
      e.control.datumY = 30.3
    },
    (e) => {
      e.control.origin = kept.ref.id
    },
    (e) => {
      e.control.prior.reach = 6.3
    },
    (e) => {
      e.control.base = first.ref
    },
    (e) => {
      e.change.report.impact.delta = -9.6
    },
    (e) => {
      e.change.report.impact.available = [4, 20]
    },
    (e) => {
      e.change.report.impact.nearest = 6.3
    },
    (e) => {
      e.change.report.query.strategy = 'nearest'
    },
    (e) => {
      e.control.event = 'adjust'
    },
    (e) => {
      e.control.unit = 'in'
    },
  ]) {
    const v = structuredClone(changed)
    mutate(v)
    assert.throws(() => assertEdition(v, v.ref.id))
  }
})
