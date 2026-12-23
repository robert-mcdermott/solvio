import test from 'node:test'
import assert from 'node:assert/strict'
import { investigateReplication, findings, siteLabels } from '../src/replication.ts'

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
