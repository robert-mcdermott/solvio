import assert from 'node:assert/strict'
import { test } from 'node:test'
import { parseTable, readDataset, walkingFile } from '../src/dataset.ts'
import {
  investigationFields,
  investigationScope,
  localInvestigationWorkflow,
  walkingWorkflowQuestion,
} from '../src/investigationPlan.ts'
import {
  modelWorkflow,
  runWorkflow,
  workflowCoverage,
  workflowIssues,
  workflowSummary,
} from '../src/tableWorkflow.ts'
import { checkPayload, extend, nextChecks } from '../src/adaptiveAnalysis.ts'
import { makeRecord, recalculate, reproduce } from '../src/chatReplay.ts'

const table = await readDataset(walkingFile())
const fields = investigationFields(table)
const plan = localInvestigationWorkflow(walkingWorkflowQuestion, fields)
const [summary, scatter] = plan.steps
const labels = fields.slice(0, 2).map((f, i) => ({ ...f, label: i ? 'After' : 'Before' }))
const scope = investigationScope(table, fields.slice(0, 2), labels, walkingWorkflowQuestion)

test('browser and model select the same two methods without splitting a correlation', () => {
  const raw = {
    steps: [
      { operation: 'summary', x: 'c3', y: null, missing: 'blank' },
      { operation: 'scatter', x: 'c2', y: 'c3', missing: 'blank' },
    ],
  }
  assert.deepEqual(modelWorkflow(raw, labels), plan)
  assert.equal(plan.focus, 1)
  assert.deepEqual(workflowIssues(table, plan, scope), ['', ''])
  const steps = localInvestigationWorkflow(
    'Summarize week 8 walking distance; compare it by site\nCount site. Treat NA as missing.',
    fields,
  ).steps
  assert.deepEqual(
    steps.map((s) => s.operation),
    ['summary', 'groups', 'counts'],
  )
  assert.ok(steps.every((s) => s.missing === 'common'))
  for (const text of [
    'Plot X and Y',
    'a;b;c;d;e',
    'count site blanks only; summarize distance treating NA as missing',
  ])
    assert.throws(() => localInvestigationWorkflow(text, fields))
})

test('investigation preflight checks every step after edits, including hidden headers and mixed units', () => {
  for (const [patch, reason] of [
    [{ operation: 'counts', x: 'c4', y: null }, /reviewed list/],
    [{ unit: 'feet' }, /unit conflicts/],
    [summary, /different calculation/],
  ]) {
    const draft = { ...plan, steps: [summary, { ...scatter, ...patch }] }
    assert.match(workflowIssues(table, draft, scope)[1], reason)
    assert.throws(() => runWorkflow(table, draft, scope), reason)
  }
  const t = parseTable('Baseline,Week 8\n1,2\n3,4', ',')
  const f = investigationFields(t)
  const s = investigationScope(t, f, f, '')
  const conflicting = {
    focus: 0,
    steps: [
      { ...summary, x: 'c1', unit: 'kg' },
      { ...scatter, x: 'c1', y: 'c2', unit: 'lb' },
    ],
  }
  assert.throws(() => runWorkflow(t, conflicting, s), /same unit/)
})

test('check requests honor omitted fields and aliases even when extending a single result', () => {
  const results = runWorkflow(table, plan, scope)
  const first = [summary],
    output = [results[0]]
  const unscoped = nextChecks(table, first, output)
  const site = unscoped.find((c) => c.step.y === 'c4')
  assert.ok(site)
  assert.throws(
    () => extend(table, first, output, [], site, 'browser', scope),
    /no longer available/,
  )
  const choices = nextChecks(table, first, output, scope)
  assert.deepEqual(
    choices.map((c) => c.option.signal),
    ['baseline_coverage'],
  )
  const payload = checkPayload('Review availability', 12, 'blank', choices)
  assert.deepEqual(payload.options, [
    { basis: 1, signal: 'baseline_coverage', observed: 10, measure: 'Before', group: 'After' },
  ])
  assert.doesNotMatch(JSON.stringify(payload), /P01|ID|Site|walking|North|\.csv/)
  const next = extend(table, first, output, [], choices[0], 'browser', scope)
  assert.equal(next.results[0], output[0])
  assert.equal(next.results[1].report.observed, 12)
  assert.match(workflowCoverage(table, next.results), /10 shared across all steps/)
})

test('equal observed counts can include different rows under the shared missing rule', () => {
  const t = parseTable('A,B\n1,NA\n,2\n3,3\n4,4', ',')
  const steps = ['c1', 'c2'].map((x) => ({ ...summary, x, missing: 'common' }))
  const result = runWorkflow(t, { steps, focus: 0 })
  const note = workflowCoverage(t, result)
  assert.match(
    note,
    /Step 1 \(3\/4\).*Step 2 \(3\/4\).*2 shared across all steps. Equal counts cover different rows/,
  )
  assert.match(workflowCoverage(t, [result[0], result[0]]), /same observed rows/)
})

test('workflow replay keeps the adaptive check, row overlap and chosen chart without changing older summaries', async () => {
  const results = runWorkflow(table, plan, scope)
  const options = nextChecks(table, plan.steps, results, scope)
  const next = extend(
    table,
    plan.steps,
    results,
    [],
    options.find((c) => c.option.signal === 'baseline_coverage'),
    'model',
    scope,
  )
  const settings = {
    kind: 'workflow',
    plan: { ...next.plan, focus: 1 },
    checks: next.checks,
    rowCoverage: true,
  }
  const { snapshot, figure, report } = recalculate(table, settings, true)
  assert.equal(figure.pairs.length, 10)
  assert.match(snapshot.text, /10 shared across all steps/)
  assert.match(snapshot.text, /Step 3 · Model suggestion after step 2/)
  assert.doesNotMatch(snapshot.text, /P01|Before|After|Site/)
  const run = await makeRecord({ settings, input: table.sha256, report })
  const repeated = await reproduce(table, { ...snapshot, figure, run })
  assert.deepEqual(repeated.figure, figure)
  const legacy = workflowSummary(table, results, 1)
  assert.match(legacy.text, /Denominators can differ/)
  assert.deepEqual(recalculate(table, { kind: 'workflow', plan }, false).snapshot, legacy)
})
