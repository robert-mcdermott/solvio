import test from 'node:test'
import assert from 'node:assert/strict'
import { replicationRequest, investigateReplication, findings, siteLabels } from '../src/replication.ts'

function sample(events, labels) {
  const rows = [],
    source = { columns: ['site'], rows: [] }
  const aligned = { actual: [], predictions: [], errors: [], fields: [[]] }
  const original = { ...aligned, errors: [], predictions: [] }
  for (const [j, count] of events.entries()) {
    for (let k = 0; k < 50; k++) {
      const y = Number(k < count)
      rows.push(['id' + rows.length, String(y), String(k)])
      source.rows.push([labels[j]])
      aligned.actual.push(y)
      aligned.fields[0].push(k)
      aligned.predictions.push(0.5)
      aligned.errors.push(0.25)
      original.predictions.push(1)
      original.errors.push(1 - y)
    }
  }
  return { source, rows, aligned, original }
}
test('outcome mix recovers the gap without refitting and leave-one-out uses frozen losses', () => {
  const b = sample([20, 20], ['A', 'B'])
  const c = sample([45, 35], ['X', 'Y'])
  for (let i = 0; i < 10; i++) {
    c.rows.splice(i * 2, 0, ['row' + i, '0', ''])
    c.source.rows.splice(i * 2, 0, ['X'])
  }
  const { report, groups } = investigateReplication(b, c, c.source, true)
  assert.equal(report.test.observed, 0.8)
  assert.equal(report.test.predicted, 0.5)
  assert.equal(report.fields[0].standardized, 0.35)
  assert.deepEqual(report.excluded, { n: 10, observed: 0 })
  assert.equal(report.fields[1].testMissing, 10)
  assert.equal(report.sites[0].n, 50)
  assert.equal(report.sites[0].total, 60)
  assert.equal(report.sites[1].observed, 0.7)
  assert.ok(Math.abs(report.sites[0].without - 0.05) < 1e-12)
  assert.equal(groups.length, 110)
  assert.doesNotMatch(JSON.stringify(report), /"X"|"Y"|row1/)
  const notes = findings(report, ['disease', 'age'], true)
  assert.match(notes[0], /outcome proportions/)
  assert.match(notes[3], /Omitting Site 1/)
})
test('suppress ambiguous site columns, missing labels, small cells and rare outcomes', () => {
  const b = sample([10, 30], ['one', 'two'])
  for (const [counts, labels, expected] of [
    [[49, 20], ['one', 'two'], 'sparse'],
    [[12, 20], ['site', 'Site'], 'ambiguous'],
    [[10, 20], ['one', 'NA'], 'missing'],
    [[11, 24], ['one', 'one'], 'single'],
  ]) {
    const c = sample(counts, labels)
    const { report, groups } = investigateReplication(b, c, c.source, true)
    assert.equal(report.siteStatus, expected)
    assert.deepEqual(report.sites, [])
    assert.equal(groups, undefined)
  }
  assert.equal(siteLabels({ ...b.source, columns: ['hospital_id', 'site'] }).status, 'ambiguous')
  const c = sample([40, 20], ['one', 'two'])
  c.source.rows[0] = ['third']
  const { report } = investigateReplication(b, c, c.source, true)
  assert.equal(report.siteStatus, 'sparse')
})

import { propose, checkExplanations, verdict, bootstrap } from '../src/explanationTest.ts'

test('checks match site labels across reordered cohorts and retain predictions that fail', () => {
  const b = sample([20, 20], ['A', 'B'])
  const c = sample([45, 35], ['X', 'Y'])
  const { report } = investigateReplication(b, c, c.source, true)
  const tests = propose(report)
  assert.deepEqual(
    tests.map((h) => h.kind),
    ['mix', 'calibration', 'site'],
  )
  const test = { metric: 'Brier score', evaluation: { exploration: report }, followup: { tests } }
  const d = sample([45, 5], ['Y', 'X'])
  const { checks, groups } = checkExplanations(test, b, d, c.source, d.source)
  assert.equal(groups[0], 2)
  assert.equal(groups[99], 1)
  assert.equal(verdict(tests[2], checks[2]), 'Opposite direction')
  const unmatched = sample([45, 5], ['Y', 'Z'])
  const unavailable = checkExplanations(test, b, unmatched, c.source, unmatched.source)
  assert.deepEqual(unavailable.checks[2], { reason: 'sites' })
  assert.equal(unavailable.groups, undefined)
  const sparse = sample([49, 35], ['Y', 'X'])
  const withheld = checkExplanations(test, b, sparse, c.source, sparse.source)
  assert.deepEqual(withheld.checks[2], { reason: 'groups' })
  assert.equal(withheld.groups, undefined)
  assert.deepEqual(unavailable.checks.slice(0, 2), checks.slice(0, 2))
  assert.equal(verdict(tests[0], { interval: [0.1, 0, 0.2] }), 'Inconclusive')
  assert.deepEqual(
    bootstrap(30, 3, () => 1),
    { reason: 'unstable' },
  )
})

test('RMSE contrast pools squared errors in each resample and uses only known outcomes', () => {
  const b = sample([20, 20], ['A', 'B'])
  const d = sample([45, 35], ['X', 'Y'])
  for (let i = 0; i < 10; i++) d.rows.push(['extra' + i, '2', ''])
  d.rows.push(['extra10', '', ''])
  const tests = [
    { kind: 'mix', index: 1, sign: 1 },
    { kind: 'missing', index: 0, sign: 1 },
  ]
  const test = {
    metric: 'RMSE',
    evaluation: { exploration: { fields: [{}, { split: 19 }] } },
    followup: { tests },
  }
  d.aligned.fields[0].fill(30, 0, 50)
  const { checks } = checkExplanations(test, b, d, b.source, d.source)
  assert.ok(Math.abs(checks[0].interval[0] - (Math.sqrt((0.6 * 20) / 80) - Math.sqrt(0.2))) < 1e-9)
  assert.equal(checks[1].interval[0], 1.2)
  assert.equal(verdict(tests[1], checks[1]), 'Supported')
})

test('request an evidence comparison from cohort checks without intercepting other tasks', () => {
  for (const q of [
    'Compare these explanations with published evidence',
    'What does the literature say about these unexpected findings?',
    'Why did our model fail to generalize?',
    'Investigate these findings and write a research report.',
    'Search PubMed to help explain the failed replication',
  ])
    assert.equal(replicationRequest(q), true, q)
  for (const q of [
    'Register these explanations for @me/data.csv',
    "Don't search PubMed for these results",
    'What papers came out this week?',
    'Reproduce the results',
    'Export my plot',
  ])
    assert.equal(replicationRequest(q), false, q)
})
