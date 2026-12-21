import test from 'node:test'
import assert from 'node:assert/strict'
import { runRegression } from '../src/regression.ts'
import { siteGoal } from '../src/regressionPlan.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { previewRevision, proposeRevision } from '../src/chatRevisions.ts'
import { suggestTool } from '../src/toolSuggestions.ts'

const plan = { outcome: 'c1', exposure: 'c2', adjust: ['c3'], investigation: true }
function table(train = false, binary = false) {
  const rows = Array.from({ length: train ? 150 : 160 }, (_, i) => {
    const k = train ? i + 1000 : i
    const x = Math.sin(k)
    const z = k % 7
    const y = binary
      ? Number(k % 5 < 2)
      : 2 * x + z + 0.02 * Math.cos(5 * k) + (i >= 90 && !train ? 7 : 0)
    return [
      binary ? String(y) : y.toFixed(8),
      x.toFixed(8),
      String(z),
      String(k),
      'Private' + (i < 30 ? 1 : i < 90 ? 2 : i < 150 ? 3 : 4),
    ]
  })
  return {
    name: 'local.csv',
    sha256: (train ? 'a' : 'b').repeat(64),
    columns: ['score', 'dose', 'age', 'participant_id', 'site'],
    rows,
    delimiter: ',',
  }
}
const a = table(true)
const settings = { ...plan, external: 'b'.repeat(64), site: 'c5' }
const run = (b = table()) => runRegression(a, settings, b)
test('frozen scores follow original row positions, withhold small sites and weight other sites by complete rows', () => {
  const b = table()
  b.rows[3][0] = 'NA'
  b.rows[34][2] = ''
  const { figure, snapshot } = run(b)
  const [x, y, z, w] = figure.sites.groups
  assert.deepEqual([x.n, y.n, z.n, w.n], [29, 59, 60, 10])
  assert.equal(w.stats, undefined)
  assert.equal(figure.external.n, 158)
  assert.ok(z.stats.gap > z.stats.margin)
  assert.ok(
    Math.abs(
      z.stats.gap - (z.stats.score ** 2 - (29 * x.stats.score ** 2 + 59 * y.stats.score ** 2) / 88),
    ) < 1e-10,
  )
  assert.match(snapshot.text, /at Site 3/)
  assert.match(snapshot.text, /Across all sites, .* of 158 complete rows/)
  assert.match(snapshot.text, /Site 3 .* vs .*gap .* to .*bias .*outside /)
  assert.ok(siteGoal('Compare performance across three hospitals'))
  assert.match(snapshot.text, /Site 4 .*withheld/)
  assert.doesNotMatch(JSON.stringify({ figure, snapshot }), /Private|local.csv|"complete"|"main"/)
  b.rows[134][0] = '50'
  const edited = run(b)
  assert.equal(z.stats.predicted, edited.figure.sites.groups[2].stats.predicted)
  assert.deepEqual(figure.intervals, edited.figure.intervals)
})
test('site scoring checks labels, roles, repeated subjects and cohort distinctness', () => {
  const b = table()
  b.rows[0][4] = 'NA'
  assert.throws(() => run(b), /Supply a site/)
  assert.throws(() => runRegression(a, { ...settings, site: 'c3' }, table()), /separate from/)
  assert.throws(() => runRegression(a, { ...settings, site: 'c4' }, table()), /identifier/)
  assert.throws(() => runRegression(a, { ...settings, external: undefined }), /separate validation/)
  assert.throws(
    () =>
      runRegression(a, { ...settings, transport: 'c'.repeat(64) }, table(), {
        ...table(),
        sha256: 'c'.repeat(64),
      }),
    /frozen model/,
  )
  b.rows[0][3] = b.rows[1][3]
  assert.throws(() => run(b), /repeated identifiers/)
})
test('binary sites with too few events are excluded from comparisons', () => {
  const b = table(false, true)
  for (const row of b.rows.slice(0, 30)) row[0] = '0'
  const compare = () => runRegression(table(true, true), { ...settings, event: 1 }, b)
  const result = compare()
  assert.equal(result.figure.sites.groups[0].stats, undefined)
  assert.equal(result.figure.sites.groups[1].stats.observed, 0.6)
  for (const row of b.rows.slice(30, 90)) row[0] = '0'
  assert.throws(compare, /two sites/)
})
test('replay verifies both cohorts and never serializes the local site key', async () => {
  const prior = { kind: 'regression', plan }
  const { figure, report, snapshot } = runRegression(a, plan)
  const saved = {
    ...snapshot,
    figure,
    run: await makeRecord({ settings: prior, input: a.sha256, report }),
  }
  const q = 'How well does this model generalize across hospitals?'
  const proposal = proposeRevision(q, prior)
  assert.ok(proposal.sites)
  assert.match(suggestTool(q, []).name, /across sites/)
  const result = (await previewRevision(a, saved, proposal, table(), undefined, 'c5')).snapshot
  assert.deepEqual(result.figure, run().figure)
  assert.equal(proposeRevision(q, result.run.settings), undefined)
  await reproduce(a, result, table())
  result.figure.sites.groups[0].stats.gap += 1
  await assert.rejects(reproduce(a, result, table()), /differs/)
  assert.equal(siteGoal('Validate on a new population'), false)
  assert.equal(siteGoal('Explain multi-site validation'), false)
  assert.equal(siteGoal('What papers tested this across hospitals?'), false)
})
