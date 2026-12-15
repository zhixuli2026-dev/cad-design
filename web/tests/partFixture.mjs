import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// The older handover journals contain the manifest, not its parent board. Recover
// the real file selection only after confirming the same E bytes and both lands.
const archived = JSON.parse(
  readFileSync(new URL('../../docs/evidence/data/v045/service/journal.json', import.meta.url))
).board.change.command.query

export function edition(x) {
  return structuredClone({
    ...x,
    dependencies: { sample: 'workpiece.step', files: { 'workpiece.step': x.source } },
    report: { reach: x.reach, request: { setup: x.setup } },
  })
}
export function board({ report: r }) {
  assert.equal(r.source, archived.sha256)
  assert.deepEqual(
    r.stations.map((s) => s.after.location.targetKey),
    archived.selection.targets
  )
  assert.equal('goal' in archived, false)
  const { id, seal } = r.previous
  const query = { ...archived, base: { id, seal } }
  return structuredClone({
    ...r,
    ref: r.query.base,
    form: { base: r.previous, reason: r.reason },
    targets: r.stations.map((s) => s.target),
    stations: r.stations.map((s) => ({ item: edition(s.after) })),
    change: {
      command: {
        query,
        actions: r.stations.map((s) => ({
          prior: s.before.ref,
          decision: s.decision,
          amendment: s.amendment,
        })),
      },
      review: {
        report: {
          query,
          source: r.stations[0].before.source,
          slots: r.stations.map((s) => ({ owner: s.owner })),
        },
      },
    },
  })
}
