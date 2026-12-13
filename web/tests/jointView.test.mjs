import test from 'node:test'
import assert from 'node:assert/strict'
import { insertion, summarize } from '../src/jointView.ts'
test('both screws follow +Z and seat on the underside without changing the hole group', () => {
  for (const y of [-11, 11]) {
    const foot = [34, y, 20]
    assert.deepEqual(insertion(foot, 0), [34, y, 6])
    assert.deepEqual(insertion(foot, 7.5), [34, y, 13.5])
    assert.deepEqual(insertion(foot, 14), [34, y, 20])
    assert.deepEqual(foot, [34, y, 20])
  }
})
test('a blocked start can be missed when looking only at the installed pose', () => {
  assert.equal(summarize(-2), '当前位置侵入 2 mm')
  assert.equal(summarize(0), '当前工具接触下界')
  assert.equal(summarize(12), '当前位置净距 12 mm')
})
