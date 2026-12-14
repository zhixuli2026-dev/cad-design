import assert from 'node:assert/strict'
import test from 'node:test'
import { preview, upper, download, contactVolume } from '../src/locatorData.ts'

test('the stepped preview is closed, outward and in assembly coordinates', () => {
  for (const [step, land, volume] of [
    [3.1, 6, 506.4],
    [3.1, 9, 567.6],
    [3.1, 5, 486],
    [5, 4, 496],
  ]) {
    for (const y of [-8, 12]) {
      const block = preview({ step, land }, [36.65, y, 22])
      const { positions, indices } = block.faces[0]
      assert.equal(indices.length, 84)
      assert.equal(block.edges.length, 24)
      const points = indices.map((i) => positions.slice(3 * i, 3 * i + 3))
      for (const [axis, low, high] of [
        [0, 36.65, 36.65 + step + 6],
        [1, y - 4, y],
        [2, 22, 42],
      ]) {
        const values = points.map((v) => v[axis])
        assert.equal(Math.min(...values), low)
        assert.equal(Math.max(...values), high)
      }
      const lines = new Set()
      let six = 0
      for (let i = 0; i < points.length; i += 3) {
        const [a, b, c] = points.slice(i, i + 3)
        for (const [p, q] of [
          [a, b],
          [b, c],
          [c, a],
        ]) {
          const edge = p + '>' + q
          assert(!lines.has(edge))
          lines.add(edge)
        }
        for (let j = 0; j < 3; j++) {
          const u = (j + 1) % 3,
            v = (j + 2) % 3
          six += a[j] * (b[u] * c[v] - b[v] * c[u])
        }
      }
      for (const edge of lines) assert(lines.has(edge.split('>').reverse().join('>')))
      assert(Math.abs(six / 6 - volume) < 1e-7)
    }
  }
})

test('both blocks contribute and displayed bounds never round down', () => {
  const contact = (volume) => ({ contacts: { carrier: { seat: { volume } } } })
  assert.equal(contactVolume({ proof: { placements: [contact(12.4), contact(12.4)] } }), 24.8)
  assert.equal(upper(0.130547119815), '0.130548')
  assert.equal(upper(0.018014925), '0.018015')
})

test('withhold failed, pending and incomplete packages', () => {
  const valid = { state: 'conditional', archive: 'AA==', sha256: 'a'.repeat(64) }
  for (const patch of [{ state: 'fail' }, { state: 'review' }, { archive: '' }, { sha256: '' }]) {
    assert.throws(() => download({ ...valid, ...patch }), /请先复验/)
  }
})
