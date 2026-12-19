import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { schema, projection, calculate } from '../src/dataPlans.ts'
import {
  directWorkflow,
  modelWorkflow,
  exampleQuestion,
  suggestsWorkflow,
  runWorkflow,
  startWorkflow,
  workflowIssues,
  workflowSummary,
  workflowFigure,
} from '../src/tableWorkflow.ts'
import { changes, makeRecord, reproduce } from '../src/chatReplay.ts'
import { previewRevision, proposeRevision } from '../src/chatRevisions.ts'
import { modelSummary } from '../src/chatFigures.ts'

const table = await readDataset(new File([sampleTable], 'private-name.csv'))
const fields = schema(table).slice(1)
const plan = startWorkflow(true).plan
const steps = plan.steps.map(({ operation, x, y, missing }) => ({ operation, x, y, missing }))
const [summary, groups, scatter] = steps

test('recognize compound questions without treating a single plot as multiple steps', () => {
  assert.ok(suggestsWorkflow(exampleQuestion))
  assert.ok(suggestsWorkflow('Count categories in Site and summarize baseline fatigue.'))
  assert.ok(!suggestsWorkflow('Plot a scatter plot of scores versus time.'))
  assert.ok(!suggestsWorkflow('Compare fatigue by site.'))
})

test('the planning request contains only the reviewed schema and one question', () => {
  const request = projection(
    'Explore scores',
    fields.map((f) => ({ ...f, rows: [123], label: 'column ' + f.id })),
    { id: 'route', model: 'model', provider: 'provider' },
    'default',
  )
  assert.deepEqual(Object.keys(request).sort(), [
    'columns',
    'model',
    'provider',
    'question',
    'reasoning',
    'route',
  ])
  assert.doesNotMatch(JSON.stringify(request), /Baseline|ID|North|private-name|rows|sha256|c1/)
  assert.deepEqual(modelWorkflow({ steps }, fields), plan)
})
test('model output is validated as a whole against only the selected columns', () => {
  const empty = [...fields, { id: 'c5', kind: 'empty', label: 'No data' }]
  for (const bad of [
    [],
    [summary],
    [summary, summary],
    [summary, groups, scatter, groups, summary],
    [summary, { ...groups, y: 'c1' }],
    [summary, { ...scatter, x: 'c4' }],
    [summary, { ...scatter, y: 'c2' }],
    [summary, { ...groups, y: 'c5' }],
    [summary, { ...groups, missing: 'blank' }],
    [summary, { ...groups, code: 'extra' }],
    [summary, { ...groups, operation: 'custom' }],
    [summary, { ...scatter, x: 'step1' }],
  ]) {
    assert.throws(() => modelWorkflow({ steps: bad }, empty))
  }
  assert.throws(() => modelWorkflow({ steps, rows: [] }, fields))
})
test('review catches duplicates, invalid columns and missing codes before execution', () => {
  assert.ok(workflowIssues(table, startWorkflow(false).plan).every(Boolean))
  assert.throws(() => runWorkflow(table, { ...plan, focus: 3 }), /valid result/)
  assert.throws(
    () => runWorkflow(table, { ...plan, steps: [...plan.steps, plan.steps[1]] }),
    /Step 4/,
  )
  assert.throws(
    () =>
      runWorkflow(table, { ...plan, steps: plan.steps.map((s) => ({ ...s, missing: 'blank' })) }),
    /data row 5/,
  )
})
test('independent steps use different observed sets, never cumulative exclusions', () => {
  const results = runWorkflow(table, plan)
  assert.deepEqual(
    results,
    plan.steps.map((step) => calculate(table, step)),
  )
  assert.deepEqual(
    results.map((r) => r.report.observed),
    [14, 14, 13],
  )
  assert.deepEqual(
    results.map((r) => r.report.missing),
    [2, 2, 3],
  )
  assert.equal(workflowFigure(results, 2).pairs.length, 13)
  const counts = { ...plan.steps[0], operation: 'counts', x: 'c4' }
  const four = runWorkflow(table, { focus: 3, steps: [...plan.steps, counts] })
  assert.equal(four[3].report.observed, 16)
  assert.match(workflowSummary(table, four, 3).text, /Step 4 · Synthetic example · Category counts/)
})
test('save and reproduce every step, with only the selected chart in chat', async () => {
  const results = runWorkflow(table, plan)
  const settings = { kind: 'workflow', plan }
  const run = await makeRecord({
    input: table.sha256,
    settings,
    report: results.map((r) => r.report),
  })
  const saved = { ...workflowSummary(table, results, 2), figure: workflowFigure(results, 2), run }
  const projected = JSON.stringify(modelSummary(saved))
  assert.match(projected, /Step 1 .*Numeric summary/)
  assert.match(projected, /Step 2 .*Group comparison/)
  assert.match(projected, /Step 3 .*Correlation/)
  assert.doesNotMatch(projected, /private-name|sha256|\x22pairs\x22|\x22run\x22|\x22steps\x22/)
  assert.deepEqual((await reproduce(table, JSON.parse(JSON.stringify(saved)))).results, results)
  const proposal = proposeRevision('Show step 2', settings)
  assert.deepEqual(changes(settings, proposal.settings), ['Chart step 3 → 2'])
  const { snapshot } = await previewRevision(table, saved, proposal)
  assert.match(snapshot.chart.title, /Group comparison/)
  assert.equal(snapshot.figure.kind, 'grouped')
  assert.equal(snapshot.figure.groupBy, 'Site')
  assert.deepEqual((await reproduce(table, { ...snapshot, figure: undefined })).results, results)
  assert.deepEqual((await reproduce(table, snapshot)).results, results)
  assert.ok(proposeRevision('Show step 5', settings).error)
  const tamper = structuredClone(saved)
  tamper.run.settings.plan.steps[0].x = 'c2'
  await assert.rejects(reproduce(table, tamper), /differs/)
  await assert.rejects(
    reproduce(table, { ...saved, text: saved.text.replace('14 observed', '15 observed') }),
    /differs/,
  )
})

test('draft explicit multi-step requests with oriented axes and no partial matches', () => {
  const cols = [
    { id: 'c1', label: 'Age', kind: 'number' },
    { id: 'c2', label: 'HDL_level', kind: 'number' },
    { id: 'c3', label: 'Arm', kind: 'label' },
    { id: 'c4', label: 'patient_id', kind: 'number' },
  ]
  const question =
    'Please count arm, summarize HDL level, compare HDL level by arm, then plot HDL level versus age in my CSV.'
  const { plan } = directWorkflow(question, cols)
  assert.equal(plan.focus, 3)
  assert.deepEqual(plan.steps.map(({ operation, x, y }) => [operation, x, y]), [
    ['counts', 'c3', null],
    ['summary', 'c2', null],
    ['groups', 'c2', 'c3'],
    ['scatter', 'c1', 'c2'],
  ])
  assert.ok(directWorkflow('Summarise age and correlate age with HDL level', cols))
  for (const text of [
    'Summarize age and plot age versus HDL level for women only',
    'Summarize age and plot age versus HDL level and calculate adjusted p-values',
    'Summarize age, summarize age',
    'Summarize arm and count age',
    'Count patient id and summarize age',
    'Summarize age and compare HDL level by age',
    'Summarize age and plot HDL level versus itself',
    'Summarize age, plot HDL level versus age, fit a model',
  ]) assert.equal(directWorkflow(text, cols), undefined, text)
  assert.equal(directWorkflow(question, [...cols, { ...cols[1], id: 'c5', label: 'HDL level' }]), undefined)
})
