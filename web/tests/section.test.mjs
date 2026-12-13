import test from 'node:test'
import assert from 'node:assert/strict'
import { checkSection, compareStation, angles, diameters } from '../src/section.ts'

test('only 110° admits both diameters at the initial worst-case inputs', () => {
  const first = compareStation(0.03, true)
  assert.deepEqual(
    first.common.map((o) => o.angle),
    [110]
  )
  assert.deepEqual(
    first.current.map((r) => [r.height, r.ok]),
    [
      [47.79, true],
      [40.47, true],
    ]
  )
  assert.equal(first.choices[3].pair[0].contact, false)
  assert.equal(first.choices[0].pair[1].reason, '无可行高度')
})

test('a continuous solution is not proof of an available nominal 0.01 mm height', () => {
  const changed = compareStation(0.032, false)
  const [s, l] = changed.current
  assert.ok(s.ok)
  assert.ok(!l.ok && l.contact && l.low < l.high && !l.grid)
  assert.equal(l.low.toFixed(6), '40.465402')
  assert.equal(l.high.toFixed(6), '40.469776')
  assert.equal(l.zMax.toFixed(6), '60.100224')
  assert.equal(l.margin.toFixed(9), '-0.000223513')
  assert.equal(l.reason, '无可用步距')
  assert.deepEqual(
    changed.alternative.map((s) => [s.angle, s.height]),
    [
      [110, 47.79],
      [120, 41.52],
    ]
  )
  assert.equal(compareStation(0.032, true).alternative, undefined)
})

test('all UI positions agree with enumerating available height ticks and extreme corners', () => {
  for (let microns = 0; microns <= 50; microns++) {
    for (const angle of angles)
      for (const d of diameters) {
        const section = checkSection(d, angle, microns / 1000)
        const corners = []
        for (const dir of [-1, 1])
          for (const taper of [-1, 1])
            for (const drift of [-1, 1]) {
              const r = (d + 0.1 * dir) / 2
              const theta = ((angle / 2 + 0.02 * taper) * Math.PI) / 180
              corners.push([r / Math.sin(theta) + (drift * microns) / 1000, r * Math.cos(theta)])
            }
        let found = false
        for (let tick = 3500; tick < 5100; tick++) {
          if (
            corners.every(
              ([k, x]) => k + tick / 100 >= 59.9 && k + tick / 100 <= 60.1 && x >= 5.5 && x <= 12
            )
          ) {
            found = true
            break
          }
        }
        assert.equal(section.ok, found)
      }
  }
})

test('out-of-scope values and uncertain boundaries do not produce a pass', () => {
  for (const value of [NaN, Infinity, -0.1, 0.101])
    assert.throws(() => compareStation(value, false), RangeError)
  assert.throws(() => checkSection(24, 110, 0.03), RangeError)
  assert.throws(() => checkSection(32, 115, 0.03), RangeError)
  const e = checkSection(32, 110, 0, 40.47).margin
  const edge = checkSection(32, 110, e, 40.47)
  assert.ok(!edge.ok && edge.uncertain)
})
