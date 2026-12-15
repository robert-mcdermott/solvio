import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  checkPayload,
  selectedCheck,
  nextChecks,
  extend,
  checkNotes,
} from '../src/adaptiveAnalysis.ts'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { calculate } from '../src/dataPlans.ts'
import {
  runWorkflow,
  startWorkflow,
  workflowSummary,
  workflowFigure,
} from '../src/tableWorkflow.ts'
import { changes, makeRecord, reproduce } from '../src/chatReplay.ts'
import { proposeRevision } from '../src/chatRevisions.ts'

const file = async (text) => readDataset(new File([text], 'private-table.csv'))
const table = await file(sampleTable)
const plan = startWorkflow(true).plan
const [outcome, , scatter] = plan.steps
const results = runWorkflow(table, plan)

test('the oncology workflow suggests only missing checks, scoped to the reviewed options', () => {
  const choices = nextChecks(table, plan.steps, results)
  assert.deepEqual(
    choices.map((c) => c.option.signal),
    ['incomplete_pairs', 'baseline_coverage', 'group_totals'],
  )
  assert.equal(choices[0].step.x, 'c2')
  const selected = [{ ...choices[0], option: { ...choices[0].option, privateRows: table.rows } }]
  const data = checkPayload('  Compare denominators ', 16, 'common', selected)
  assert.deepEqual(data, {
    question: 'Compare denominators',
    total: 16,
    missing: 'common',
    options: [
      {
        basis: 3,
        signal: 'incomplete_pairs',
        observed: 13,
        measure: 'Baseline fatigue',
        group: null,
      },
    ],
  })
  assert.equal(selectedCheck({ choice: 1 }, selected), selected[0])
  assert.equal(selectedCheck({ choice: 0 }, selected), null)
  for (const bad of [
    { choice: 2 },
    { choice: 1, code: 'run' },
    { choice: true },
    { choice: 0.1 },
    null,
    { choice: -1 },
  ]) {
    assert.throws(() => selectedCheck(bad, selected))
  }
})

test('appending preserves previous results, limits runs to four and reproduces chart and trace', async () => {
  const candidate = nextChecks(table, plan.steps, results)[0]
  const next = extend(table, plan.steps, results, [], candidate, 'model')
  assert.equal(next.results[0], results[0])
  assert.equal(next.results[3].report.observed, 15)
  assert.deepEqual(nextChecks(table, next.plan.steps, next.results), [])
  assert.throws(() => extend(table, next.plan.steps, next.results, next.checks, candidate, 'model'))
  const settings = { kind: 'workflow', plan: { ...next.plan, focus: 2 }, checks: next.checks }
  const snapshot = workflowSummary(table, next.results, 2, next.checks)
  const figure = workflowFigure(next.results, 2)
  const run = await makeRecord({
    input: table.sha256,
    settings,
    report: next.results.map((r) => r.report),
  })
  const replay = await reproduce(table, { ...snapshot, figure, run })
  assert.deepEqual(replay.checks, next.checks)
  assert.match(snapshot.text, /Model suggestion after step 3/)
  assert.match(snapshot.text, /15 available measurements, 2 outside complete pairs/)
  assert.equal(figure.pairs.length, 13)
  await assert.rejects(
    reproduce(table, {
      ...snapshot,
      figure,
      run: { ...run, settings: { ...settings, checks: [] } },
    }),
    /differs/,
  )
  assert.deepEqual(proposeRevision('Show step 1', settings).settings.checks, next.checks)
})

test('a missing outcome leads to coverage by site, then to full group counts', () => {
  const steps = [{ ...outcome, unit: 'points' }]
  const first = [calculate(table, steps[0])]
  const options = nextChecks(table, steps, first)
  assert.deepEqual(
    options.map((c) => c.option.group),
    ['Site', 'Week 8 fatigue'],
  )
  const grouped = extend(table, steps, first, [], options[0], 'browser')
  assert.equal(grouped.plan.steps[1].unit, 'points')
  assert.match(checkNotes(grouped.results, grouped.checks)[0], /North 8\/8, South 6\/8/)
  const more = nextChecks(table, grouped.plan.steps, grouped.results)
  assert.deepEqual(
    more.map((c) => c.option.signal),
    ['group_totals', 'baseline_coverage'],
  )
  const counts = extend(
    table,
    grouped.plan.steps,
    grouped.results,
    grouped.checks,
    more[0],
    'model',
  )
  assert.equal(counts.results[2].report.observed, 16)
  assert.deepEqual(
    nextChecks(table, counts.plan.steps, counts.results).map((c) => c.option.signal),
    ['baseline_coverage'],
  )
  assert.deepEqual(changes({ kind: 'table', plan: steps[0] }, { kind: 'workflow', ...counts }), [
    'Added 2 diagnostic checks',
  ])
})

test('preserve the missing rule and do not group by unique labels, coded IDs or unrelated numbers', async () => {
  const data = await file(
    'Row,Measurement,Participant ID,ID,Unique,Arm\n1,3,A,001,abc,X\n2,,B,002,def,Y\n3,4,A,001,ghi,X\n',
  )
  const step = { ...outcome, x: 'c2', missing: 'blank' }
  const options = nextChecks(data, [step], [calculate(data, step)])
  assert.deepEqual(
    options.map((c) => c.option.group),
    ['Arm'],
  )
  assert.equal(options[0].step.missing, 'blank')
  const complete = { ...step, x: 'c1' }
  assert.deepEqual(nextChecks(data, [complete], [calculate(data, complete)]), [])
})

test('an undefined correlation can lead to an available summary without inventing coefficients', async () => {
  const data = await file('ID,A,B\n1,1,2\n2,1,3\n3,1,4\n')
  const first = [calculate(data, scatter)]
  const options = nextChecks(data, [scatter], first)
  assert.equal(options[0].option.signal, 'undefined_correlation')
  const next = extend(data, [scatter], first, [], options[0], 'browser')
  const text = workflowSummary(data, next.results, 1, next.checks).text
  assert.match(text, /constant among complete pairs/)
  assert.doesNotMatch(text, /Pearson r =/)
  assert.throws(() => workflowSummary(data, next.results, 0, next.checks), /constant/)
})
