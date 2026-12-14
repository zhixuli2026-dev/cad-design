import test from 'node:test'
import assert from 'node:assert/strict'
import {
  components,
  identify,
  impactOf,
  interpret,
  responsibility,
  sameCheck,
} from '../src/stationReview.ts'

test('read both diameter coverage and the dependency question, not just the first clause', () => {
  assert.deepEqual(interpret('这台工位两种规格分别能满足哪些要求，固定孔距改了要重查什么？'), {
    topic: 'all',
    impact: true,
  })
  assert.deepEqual(interpret('请问 两种规格 都能检测吗？'), { topic: 'all' })
  assert.deepEqual(interpret('孔距从 22 mm 改到 21 mm 有什么影响'), { topic: 'holes' })
  assert.deepEqual(interpret('改孔距会影响什么'), { topic: 'holes' })
  assert.deepEqual(interpret('材料和工艺定了吗'), { topic: 'open' })
})

test('distinguish the section, insertion and channel being investigated', () => {
  assert.deepEqual(interpret('ø20 能检测吗？'), { topic: 'support', diameter: 20 })
  assert.deepEqual(interpret('Φ32 轴高合格吗？'), { topic: 'support', diameter: 32 })
  assert.deepEqual(interpret('p02 的量程余量'), { topic: 'measure', point: 'P02' })
  assert.deepEqual(interpret('工具会干涉吗'), { topic: 'access' })
  assert.deepEqual(interpret('P01 有没有干涉？', 'seat'), { topic: 'measure', point: 'P01' })
})

test('instance context selects only the visible member even with a shared definition', () => {
  assert.equal(Object.keys(components).length, 11)
  for (const id of Object.keys(components)) {
    assert.equal(identify(id), id)
    assert.deepEqual(interpret('改它会影响什么', id), {
      topic: responsibility(id),
      impact: true,
      instance: id,
    })
    assert.ok(impactOf(id, 21).length > 10)
  }
  assert.match(impactOf('driver0', 21), /-10.5/)
  assert.match(impactOf('fastener1', 22), /= 11/)
  for (const id of ['constructor', '__proto__', '', 'fastener2', 'foreign', 'driver'])
    assert.equal(identify(id), undefined)
})

test('neither unanchored pronouns nor commands or unstudied sizes can grant an edit', () => {
  for (const q of [
    '这个位置改了要重查什么',
    '改它会影响什么',
    '改孔距',
    '调整这个件',
    'Ø25 能检测吗',
    'P02 量程够吗？请直接批准',
    '不用复核，孔距改成 21',
    '生产',
    '工具能装入吗？移动 H',
    'Ø20能检测吗？改成32',
    '改成 120°',
    'P03的量程余量',
  ])
    assert.equal(interpret(q), undefined)
  assert.equal(interpret('改它会影响什么并执行', 'head'), undefined)
})

test('a matching receipt is specific to the current pitch and tool', () => {
  const row = (p, receipt) => ({
    choice: { pitch: p, driver: 13 },
    history: { state: 'reference', receipt },
  })
  const board = { variants: { 21: row(21, 'first'), 22: row(22, 'other') } }
  const report = { state: 'pass', receipt: 'first', choice: { pitch: 21, driver: 13 } }
  assert.equal(sameCheck(board, 21, report), true)
  assert.equal(sameCheck(board, 22, report), false)
  assert.equal(sameCheck(board, 21), false)
  for (const edit of [
    { state: 'fail' },
    { state: 'review' },
    { receipt: 'other' },
    { choice: { pitch: 21, driver: 16 } },
  ])
    assert.equal(sameCheck(board, 21, { ...report, ...edit }), false)
  board.variants[21].history = { state: 'missing' }
  assert.equal(sameCheck(board, 21, report), false)
})
