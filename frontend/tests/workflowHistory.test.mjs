import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { startWorkflow, runWorkflow } from '../src/tableWorkflow.ts'
import {
  workflowRecord,
  matchHeaders,
  remapWorkflow,
  verifyRepeat,
  compareMeasures,
} from '../src/workflowHistory.ts'

const read = (text) => readDataset(new File([text], 'private-name.csv'))
const record = (table, plan) => workflowRecord(table, plan, runWorkflow(table, plan))
const table = await read(sampleTable)
const plan = startWorkflow(true).plan
const saved = await record(table, plan)
const followUp = await read(`Site,Follow-up score,Baseline fatigue,Unused
North,30,48,X
West,21,32,Y
North,19,25,Z
West,NA,55,Z
West,37,48,W
`)
const matches = matchHeaders(saved, followUp)
const mapped = { ...matches, c3: 'c2' }

test('save only referenced headers, plan, fingerprints and aggregate estimates', () => {
  assert.deepEqual(saved.labels, { c2: 'Baseline fatigue', c3: 'Week 8 fatigue', c4: 'Site' })
  assert.deepEqual(
    saved.estimates.map((e) => e.n),
    [14, 14, 13],
  )
  assert.deepEqual(Object.keys(saved.estimates[2]).sort(), [
    'n',
    'operation',
    'pearson',
    'spearman',
  ])
  assert.equal(saved.synthetic, true)
  assert.doesNotMatch(
    JSON.stringify(saved),
    /"ID"|private-name|question|points|pairs|distribution|"c1"/,
  )
})

test('identical input requires original bindings and matching output, regardless of focused chart', async () => {
  const original = matchHeaders(saved, table)
  assert.throws(
    () => remapWorkflow(saved, table, { ...original, c2: 'c3', c3: 'c2' }),
    /original column/,
  )
  const rerun = await record(table, { ...remapWorkflow(saved, table, original), focus: 0 })
  assert.equal(await verifyRepeat(JSON.parse(JSON.stringify(saved)), rerun), true)
  for (const changed of [
    { output: '0'.repeat(64) },
    { rows: 12 },
    { synthetic: false },
    { estimates: [] },
    { labels: { ...saved.labels, c3: 'Other' } },
  ]) {
    await assert.rejects(verifyRepeat(saved, { ...rerun, ...changed }), /different results/)
  }
})

test('reorder exact headers and require an explicit one-to-one binding for renamed columns', async () => {
  assert.deepEqual(matches, { c2: 'c3', c3: '', c4: 'c1' })
  assert.throws(() => remapWorkflow(saved, followUp, matches), /every saved field/)
  assert.throws(() => remapWorkflow(saved, followUp, { ...matches, c3: 'c1' }), /distinct/)
  assert.throws(() => remapWorkflow(saved, followUp, { ...matches, c3: 'c4' }), /Step 1/)
  const next = remapWorkflow(saved, followUp, mapped)
  assert.deepEqual(
    next.steps.map((s) => [s.x, s.y]),
    [
      ['c2', null],
      ['c2', 'c1'],
      ['c3', 'c2'],
    ],
  )
  const actual = await record(followUp, next)
  assert.equal(await verifyRepeat(saved, actual), false)
  assert.deepEqual(
    actual.estimates.map((e) => e.n),
    [4, 4, 4],
  )
  assert.doesNotMatch(JSON.stringify(actual), /Unused/)
  const rows = compareMeasures(actual, 1, saved)
  const row = (name) => rows.find((r) => r.metric === name)
  assert.equal(row('"North" · mean').current, 24.5)
  assert.equal(row('"South" · n').current, undefined)
  assert.equal(row('"West" · n').previous, undefined)
  assert.equal(row('"West" · n').current, 2)
  assert.equal(row('Missing').current, 1)
})

test('keep counts separate from missing rows and undefined correlations distinct from zero', async () => {
  const constant = await read(
    'ID,Baseline fatigue,Week 8 fatigue,Site\n1,3,4,North\n2,3,6,South\n3,3,6,\n',
  )
  const counts = { ...plan.steps[0], operation: 'counts', x: 'c4' }
  const result = await record(constant, { ...plan, steps: [...plan.steps, counts] })
  assert.deepEqual(result.estimates[3], {
    operation: 'counts',
    n: 2,
    categories: [
      { label: 'North', n: 1, mean: null },
      { label: 'South', n: 1, mean: null },
    ],
  })
  assert.equal(
    compareMeasures(result, 2, saved).find((row) => row.metric === 'Pearson r').current,
    null,
  )
  assert.equal(compareMeasures(result, 3).find((row) => row.metric === 'Missing').current, 1)
})

test('coverage snapshots use step denominators and omit individual data and group values', async () => {
  const { coverageFigure, coverageSummary, coveragePoints } = await import('../src/workflowCoverage.ts')
  const next = await record(followUp, remapWorkflow(saved, followUp, mapped))
  const figure = coverageFigure(saved, next, 'v1', 'This run')
  const summary = coverageSummary(figure)
  const points = coveragePoints(figure)
  assert.equal(summary.chart.synthetic, true)
  assert.equal(points.length, 6)
  assert.equal(points[0].value, 100 * 14 / 16)
  assert.equal(points[4].value, 100 * 13 / 16)
  assert.equal(points[5].value, 80)
  assert.match(summary.text, /4\/5 observed · 1 missing/)
  assert.doesNotMatch(JSON.stringify({ summary, figure }), /North|South|private-name|sha256/)
})

test('export aligned estimates by version with distinct absent, unavailable and zero values', async () => {
  const { workflowComparison, comparisonCSV } = await import('../src/workflowExport.ts')
  const constant = await read(
    'ID,Baseline fatigue,Week 8 fatigue,Site\n1,3,4,North\n2,3,6,West\n3,3,6,West\n',
  )
  const current = await record(constant, plan)
  current.labels.c3 = '=formula,"test"'
  const output = workflowComparison(
    { version: 2, snapshot: current },
    { version: 1, snapshot: saved },
  )
  const metric = (step, name) => output.records.find(r => r.version === 2 && r.step === step && r.metric === name)
  assert.equal(output.records[0].version, 1)
  assert.equal(metric(1, 'Missing').value, 0)
  assert.equal(metric(1, 'Missing').status, 'reported')
  assert.equal(metric(2, '"South" · n').status, 'absent')
  assert.equal(metric(3, 'Pearson r').status, 'unavailable')
  assert.equal(metric(3, 'Pearson r').value, null)
  assert.equal(metric(3, 'Spearman ρ').yUnit, plan.steps[2].yUnit)
  assert.equal(metric(1, 'Mean').outputSHA256, current.output)
  assert.doesNotMatch(JSON.stringify(output), /private-name|question|"ID"|points/)
  const csv = comparisonCSV(output)
  assert.ok(csv.includes('"\'=formula,""test"""'))
  assert.equal(csv.split('\r\n').length, output.records.length + 1)
})
