import { searchResults } from '../src/resultSearch.ts'
import { plotKind, plotRequest, savedResults, recallSource } from '../src/chartRecall.ts'
import { tableFigure, selectedValue } from '../src/chatFigures.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { calculate, checkPlan, coverage, localPlan, modelPlan, schema } from '../src/dataPlans.ts'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { comparisonCsv, followupStats } from '../src/comparison.ts'
import { boxPlot } from '../src/boxPlot.ts'
import { analysisJson, readReplay, replayTable } from '../src/replay.ts'
import { tableSummary } from '../src/resultSummary.ts'
import { nextChecks, extend } from '../src/adaptiveAnalysis.ts'
import { workflowRecord, measures } from '../src/workflowHistory.ts'
import { workflowSummary } from '../src/tableWorkflow.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'

const read = (text) => readDataset(new File([text], 'private.csv'))
const sample = await read(sampleTable)
const step = { operation: 'followup', x: 'c2', y: 'c3', unit: '', yUnit: '', missing: 'common' }
const prompt = 'Compare Baseline fatigue by whether Week 8 fatigue is missing. Treat NA as missing.'

test('use different denominators for follow-up coverage and available baseline measurements', () => {
  const { plan, notice } = localPlan(prompt, schema(sample))
  assert.equal(notice, '')
  assert.deepEqual(plan, step)
  assert.equal(coverage(sample, plan), '14 recorded · 2 missing follow-up')
  const analysis = calculate(sample, plan)
  const { report, series } = analysis
  assert.equal(report.version, 'solvio-followup-1')
  const { withValue, withoutValue, difference, percent } = followupStats(report)
  assert.equal(percent, 12.5)
  assert.deepEqual([withValue.count, withValue.observed, withValue.missing], [14, 13, 1])
  assert.deepEqual([withoutValue.count, withoutValue.observed], [2, 2])
  assert.equal(withoutValue.statistics.mean, 65.5)
  assert.ok(Math.abs(difference - (65.5 - 696 / 13)) < 1e-10)
  assert.deepEqual(series[1].rows, [5, 14])
  assert.ok(series[0].rows.includes(4))
  assert.match(boxPlot(report, 175).title, /availability of Week 8/)
  assert.match(comparisonCsv(report), /follow_up_column/)
  const summary = tableSummary(analysis, true)
  assert.match(summary.text, /baseline available 13\/14/)
  assert.match(summary.text, /missing minus recorded.*11.9615/)
  assert.doesNotMatch(summary.text, /North|South|private.csv/)
})

test('keep zero, handle missing baseline in an entire group and validate numeric follow-up', async () => {
  const t = await read('ID,Baseline,Week 8\n1,0,NA\n2,,0\n3,9,n\/a\n4,NULL,NULL\n')
  const a = calculate(t, step)
  assert.deepEqual(
    a.series.map((g) => g.rows),
    [[2], [1, 3, 4]],
  )
  assert.equal(followupStats(a.report).difference, null)
  const s = tableSummary(a, false)
  assert.equal(s.chart.rows.length, 1)
  assert.equal(s.chart.rows[0].value, 4.5)
  assert.match(s.text, /difference .*unavailable/)
  assert.match(checkPlan(t, { ...step, missing: 'blank' }), /Review the missing-value rule/)
  for (const text of ['1,1,3\n2,2,4', '1,1,NA\n2,2,', '1,2,unknown\n2,3,', '1,,1\n2,,']) {
    const bad = await read('ID,Baseline,Week 8\n' + text + '\n')
    assert.ok(checkPlan(bad, step))
    assert.throws(() => calculate(bad, step))
  }
  assert.throws(() =>
    modelPlan({ operation: 'followup', x: 'c2', y: 'c4', missing: 'common' }, schema(sample)),
  )
})

test('replay uses status grouping even with many distinct follow-up values', async () => {
  const a = calculate(sample, step)
  const saved = analysisJson(a, { width: 175, palette: 'teal' })
  const replay = await readReplay(new File([saved], 'followup.json'))
  assert.deepEqual(replayTable(sample, replay).plan, step)
  assert.ok(replayTable(sample, replay).verification.matched)
  replay.saved.groups[1].count = 4
  assert.equal(replayTable(sample, replay).verification.matched, false)
})

test('reversed scatter axes still select baseline and retain the diagnostic on replay', async () => {
  const previous = { ...step, operation: 'scatter', x: 'c3', y: 'c2', yUnit: 'points' }
  const results = [calculate(sample, previous)]
  const choice = nextChecks(sample, [previous], results).find(
    (c) => c.option.signal === 'baseline_coverage',
  )
  assert.deepEqual(choice.step, { ...step, unit: 'points' })
  const next = extend(sample, [previous], results, [], choice, 'model')
  const { plan, checks } = next
  const record = await workflowRecord(sample, plan, next.results)
  assert.deepEqual(
    record.estimates[1].categories.map((c) => [c.n, c.total]),
    [
      [13, 14],
      [2, 2],
    ],
  )
  assert.equal(measures(record.estimates[1], 16)[0].value, 12.5)
  const run = await makeRecord({
    input: sample.sha256,
    settings: { kind: 'workflow', plan, checks },
    report: next.results.map((r) => r.report),
  })
  const summary = workflowSummary(sample, next.results, plan.focus, checks)
  assert.match(summary.text, /Model suggestion after step 1/)
  assert.deepEqual((await reproduce(sample, { ...summary, run })).checks, checks)
  const figure = tableFigure(next.results[1])
  assert.equal(figure.kind, 'followup')
  assert.equal(plotKind(summary), 'followup')
  assert.equal(plotRequest('Show the follow-up box plot'), 'followup')
  assert.doesNotMatch(JSON.stringify(figure), /sha256|rows|private.csv|position|sampleSD/)
  const focus = selectedValue(summary.chart, figure, 1)
  assert.equal(focus.label, 'Follow-up missing')
  assert.match(focus.detail, /2 of 2 baseline values available · median 65.5/)
  assert.deepEqual((await reproduce(sample, { ...summary, run, figure })).figure, figure)
})

test('grouped boxes retain quartiles and missing groups without individual measurements', async () => {
  const table = await read('arm,score\nA,1\nA,2\nA,3\nA,4\nA,5\nB,NA\n,6')
  const plan = { ...step, operation: 'groups', y: 'c1' }
  const result = calculate(table, plan)
  const summary = tableSummary(result, false)
  const figure = tableFigure(result)
  assert.equal(figure.kind, 'grouped')
  const turns = [
    { id: 'a', plan: { savedAnalysis: true }, status: 'complete', attachment: { ...summary, figure } },
  ]
  assert.equal(recallSource(turns, undefined, 'Show the box plot again').kind, 'grouped')
  const [hit] = searchResults(savedResults(turns), 'Missing label')
  assert.equal(hit.point.index, 2)
  assert.equal(plotKind(summary), 'grouped')
  assert.equal(plotRequest('Show my grouped box plot again'), 'grouped')
  assert.deepEqual(figure.groups[0].statistics, { min: 1, q1: 2, median: 3, q3: 4, max: 5 })
  assert.doesNotMatch(JSON.stringify(figure), /sha256|rows|private.csv|position|sampleSD|values/)
  assert.match(selectedValue(summary.chart, figure, 1).detail, /0 of 1 values available · no estimate/)
  assert.equal(selectedValue(summary.chart, figure, 2).label, 'Missing label')
  const run = await makeRecord({ input: table.sha256, settings: { kind: 'table', plan }, report: result.report })
  assert.deepEqual((await reproduce(table, { ...summary, run, figure })).figure, figure)
})
