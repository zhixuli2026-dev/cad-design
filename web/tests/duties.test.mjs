import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { approval, compatible, problem, route, verifyBoard, verifyProposal } from '../src/dutyStudy.ts'

const { boards, proofs } = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v044/service/journal.json', import.meta.url))
)
const [partial, full, exchange, changed] = boards
const [left, right] = full.stations.map((s) => s.item)

test('两段同径仍是两项职责，复核四次决策的关联', () => {
  for (const b of boards) verifyBoard(b, b.ref.id, b.form)
  assert.equal(partial.stations[1], null)
  assert.deepEqual(exchange.owners, ['B', 'A'])
  assert.deepEqual(exchange.links, full.links)
  assert.notDeepEqual(full.links, changed.links)
  assert.equal(compatible(left, proofs.brief.report.tasks[0].report), true)
  assert.equal(compatible(left, proofs.brief.report.tasks[1].report), false)
  assert.equal(compatible(right, proofs.change.report.tasks[1].report), false)
})

test('未分、分站和同站换位需要明确的不同决策', () => {
  assert.equal(route(['A', null]), 'partial')
  assert.equal(route(['A', 'A']), 'relocate')
  assert.equal(route(['B', 'A']), 'split')
  const req = approval(proofs.brief, ['A', null], full.links, '检测', 'Q17', null)
  assert.deepEqual(
    req.duties.map((d) => d.link),
    [left.ref, null]
  )
  assert.equal(req.decision, 'partial')
  assert.ok(problem(proofs.brief.report, [null, null]))
  assert.ok(problem(proofs.swap.report, ['A', 'B']))
  assert.equal(problem(proofs.swap.report, ['A', 'A']), '')
  for (const key of ['unclear', 'once', 'occupied'])
    assert.throws(() => approval(proofs[key], ['A', 'B'], [null, null], '检测', 'Q17', null))
})

test('校验实际区间、间隔、方向和原件', () => {
  for (const proof of Object.values(proofs)) verifyProposal(proof, proof.report.query)
  for (const mutate of [
    (r) => {
      r.advice.ends[0].gap = 0
    },
    (r) => {
      r.advice.ends[1].intersection = [2, 3]
    },
    (r) => {
      r.advice.ends.reverse()
    },
    (r) => {
      r.tasks[1].report.axis = 'X'
    },
    (r) => {
      r.advice.ends[0].moves = 5.65
    },
    (r) => {
      r.advice.ends[1].permitted = true
    },
    (r) => {
      r.query.sha256 = changed.source
    },
    (r) => {
      r.tasks[1].report.target = r.tasks[0].report.target
    },
  ]) {
    const p = structuredClone(proofs.brief)
    mutate(p.report)
    assert.throws(() => verifyProposal(p, proofs.brief.report.query))
  }
})

test('拒绝错位的工位、分工、意图、版本、原件和过期回执', () => {
  for (const mutate of [
    (b) => {
      b.stations.reverse()
    },
    (b) => {
      b.links.reverse()
    },
    (b) => {
      b.form.duties[1].owner = 'A'
    },
    (b) => {
      b.form.duties[0].target = b.form.duties[1].target
    },
    (b) => {
      b.form.decision = 'partial'
    },
    (b) => {
      b.form.reason = '另一依据'
    },
    (b) => {
      b.stations[1].item.location.midY = 4.7
    },
    (b) => {
      b.stations[0].item.fingerprint = 'a'.repeat(64)
    },
    (b) => {
      b.stations[0].latest.revision = 0
    },
    (b) => {
      b.source = changed.source
    },
    (b) => {
      b.latest.revision = 1
    },
  ]) {
    const x = structuredClone(full)
    mutate(x)
    assert.throws(() => verifyBoard(x, full.ref.id, full.form))
  }
  assert.throws(() => verifyBoard(full, full.ref.id, partial.form))
})
