import { test } from 'node:test'
import assert from 'node:assert/strict'
import { tableExecution } from '../src/execution.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { schema } from '../src/dataPlans.ts'
import { parseTable } from '../src/dataset.ts'
import { generatedGoal, prepareAnalysis, verifiedAnalysis } from '../src/generatedAnalysis.ts'

const csv =
  'Ozone,Temp,Wind,Solar.R,site_notes\n' +
  [12, 40, 6, 24, 29, 18, 58, 26, 31, 64, 9, 12, 41]
    .map((v, i) => [v, 60 + i, (i * 3) % 5, i === 3 ? 'NA' : (i * i) % 11, 'unused'].join(','))
    .join('\n')
const table = { ...parseTable(csv, ','), sha256: 'a'.repeat(64) }
const fields = schema(table)
const ask =
  'Use Podman to regress log(Ozone) on Temp, adjusting for Wind and Solar.R. Show a sensitivity plot.'

test('select generated regression for either chat entry point, keeping all covariates', () => {
  assert.equal(suggestTool(ask, []).id, 'plan_browser')
  const route = tableExecution(ask, fields)
  assert.equal(route.kind, 'generated')
  assert.equal(route.goal.engine, 'podman')
  assert.deepEqual(
    generatedGoal(
      'Is ln(Ozone) associated with Temp after adjusting for Wind and Solar.R in Docker?',
    ),
    { ...route.goal, engine: 'docker' },
  )
  const plan = prepareAnalysis(route.goal, fields, table)
  assert.deepEqual(plan.selection.transforms, ['ln', 'raw', 'raw', 'raw'])
  assert.equal(plan.selection.excluded, 1)
  assert.equal(plan.selection.included, 12)
  assert.deepEqual(JSON.parse(plan.data)[0], [12, 60, 0, 0])
  assert.equal(plan.checks.length, 5)
  assert.doesNotMatch(plan.data, /unused|Ozone/)
})

test('unsupported constraints and invalid projections never yield a simplified model', () => {
  for (const q of [
    'Run this in Python: print(42)',
    'Regress y on x',
    'Regress log(y) on x among cases',
    'Use Python to regress y on x where age > 18',
    'Use Docker to regress y on x in Podman',
    'Regress ln(y) on x with interactions',
  ])
    assert.equal(generatedGoal(q), undefined, q)
  for (const q of [
    'Regress log(Ozone) on Temp adjusting for Age',
    'Regress log(Ozone) on Temp and temp',
    'Regress ln(Wind) on Temp',
    'Regress log(Ozone) on site_notes',
  ])
    assert.throws(
      () => prepareAnalysis(generatedGoal(q), fields, table),
      /numeric|different|undefined/,
    )
})

test('reject changed sample, adjustment slope or any sensitivity interval before charting', () => {
  const plan = prepareAnalysis(generatedGoal(ask), fields, table)
  for (const change of [
    (r) => r.n--,
    (r) => (r.slopes[2] += 1),
    (r) => (r.intervals[3][1] = NaN),
    (r) => (r.intervals.at(-1)[2] += 0.001),
    (r) => r.intervals.pop(),
  ]) {
    const result = structuredClone(plan.expected)
    change(result)
    assert.throws(() => verifiedAnalysis(plan, result, 'test'), /withheld/)
  }
  const summary = verifiedAnalysis(plan, plan.expected, 'test')
  assert.equal(summary.figure.outcome, 'ln(Ozone)')
  assert.equal(summary.figure.n, 12)
  assert.match(summary.text, /Omit Solar.R/)
  assert.doesNotMatch(summary.text, /unused/)
})

test('requests to check regression in R require agreement on every result', () => {
  for (const q of [
    'Use R to regress Ozone on Temp adjusting for Solar.R and Wind',
    'Regress Ozone on Temp adjusting for Solar.R and Wind and verify in R.',
    'Use Python and R to regress Ozone on Temp and Solar.R and Wind in Docker',
  ]) {
    const route = tableExecution(q, fields)
    assert.equal(route.kind, 'generated')
    assert.equal(route.goal.verifyR, true)
    const plan = prepareAnalysis(route.goal, fields, table)
    assert.equal(plan.selection.verify_r, true)
    const { n, slopes, intervals } = plan.expected
    assert.throws(() => verifiedAnalysis(plan, plan.expected, 'test'), /R check/)
    const r_values = [n, ...slopes, ...intervals.flat()]
    verifiedAnalysis(plan, { ...plan.expected, r_values }, 'test')
    for (let i = 0; i < r_values.length; i++) {
      const altered = r_values.slice()
      altered[i] += 0.01
      assert.throws(
        () => verifiedAnalysis(plan, { ...plan.expected, r_values: altered }, 'test'),
        /R check/,
      )
    }
  }
  assert.equal(tableExecution('Run logistic regression in R', fields).kind, 'blocked')
  assert.equal(generatedGoal(ask).verifyR, undefined)
})
