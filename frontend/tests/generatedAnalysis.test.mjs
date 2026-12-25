import { test } from 'node:test'
import assert from 'node:assert/strict'
import { tableExecution } from '../src/execution.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { schema } from '../src/dataPlans.ts'
import { parseTable } from '../src/dataset.ts'
import { hash } from '../src/visits.ts'
import {
  generatedGoal,
  prepareAnalysis,
  verifiedAnalysis,
  replayMatrix,
} from '../src/generatedAnalysis.ts'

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

test('an explicit R group check covers every pair and Holm-adjusted probability', () => {
  const csv = 'level,weight\nA,5\nA,6\nA,7\nB,3\nB,7\nB,9\nC,12\nC,14\nC,15\nC,NA'
  const data = { ...parseTable(csv, ','), sha256: 'b'.repeat(64) }
  const question = 'Use R to compare mean weight by level in this table.'
  assert.match(suggestTool(question, []).name, /group differences with Python and R/)
  const route = tableExecution(question, schema(data))
  assert.equal(route.kind, 'generated')
  const plan = prepareAnalysis(route.goal, schema(data), data)
  assert.equal(plan.method, 'groups')
  assert.equal(plan.selection.verify_r, true)
  assert.equal(plan.selection.excluded, 1)
  const { n, series, metrics } = plan.expected
  const raw = metrics.map((m) => m[3])
  const order = [0, 1, 2].sort((a, b) => raw[a] - raw[b])
  const [x, y, z] = order.map((i) => raw[i])
  const adjusted = [3 * x, Math.max(3 * x, 2 * y), Math.max(3 * x, 2 * y, z)]
  const holm = raw.map((_, i) => Math.min(1, adjusted[order.indexOf(i)]))
  const r_values = [n, ...series.flat(), ...metrics.flat(), ...holm]
  const checked = verifiedAnalysis(plan, { ...plan.expected, r_values }, 'test')
  assert.equal(checked.figure.metrics.length, 3)
  assert.equal(checked.figure.r_values, undefined)
  assert.throws(() => verifiedAnalysis(plan, plan.expected, 'test'), /R check/)
  const plain = prepareAnalysis({ ...route.goal, verifyR: undefined }, schema(data), data)
  assert.throws(
    () => verifiedAnalysis(plain, { ...plan.expected, r_values }, 'test'),
    /Unexpected R/,
  )
  for (let i = 0; i < r_values.length; i++) {
    const altered = r_values.slice()
    altered[i] += 0.01
    assert.throws(
      () => verifiedAnalysis(plan, { ...plan.expected, r_values: altered }, 'test'),
      /R check/,
    )
  }
  assert.equal(generatedGoal('Use R to profile this table.'), undefined)
  assert.equal(generatedGoal('Use R to compare weight by level for women only.'), undefined)
})

test('R curve requests verify both prediction errors, centered coefficients and each diagnostic bin', () => {
  for (const question of [
    'Use R to compare linear and quadratic fits for Ozone versus Temp in this table.',
    'Is the relationship between Ozone and Temp nonlinear? Verify in R.',
    'Fit a quadratic regression of Ozone on Temp using R.',
  ]) {
    const route = tableExecution(question, fields)
    assert.equal(route.kind, 'generated', question)
    assert.equal(route.goal.verifyR, true)
    assert.match(suggestTool(question, []).name, /linear and quadratic fits/)
    const plan = prepareAnalysis(route.goal, fields, table)
    assert.equal(plan.method, 'curve')
    assert.equal(plan.selection.verify_r, true)
    assert.deepEqual(plan.selection.columns, [0, 1])
    const { n, series, metrics } = plan.expected
    const r_values = [n, ...series.flat(), ...metrics.flat()]
    const checked = verifiedAnalysis(plan, { ...plan.expected, r_values }, 'checked')
    assert.equal(checked.figure.method, 'curve')
    assert.equal(checked.figure.r_values, undefined)
    assert.match(checked.text, /Leave-one-out RMSE/)
    assert.throws(() => verifiedAnalysis(plan, plan.expected, 'test'), /R check/)
    for (let i = 0; i < r_values.length; i++) {
      const altered = r_values.slice()
      altered[i] += 0.001
      assert.throws(
        () => verifiedAnalysis(plan, { ...plan.expected, r_values: altered }, 'test'),
        /R check/,
      )
    }
    const plain = prepareAnalysis({ ...route.goal, verifyR: undefined }, fields, table)
    assert.throws(
      () => verifiedAnalysis(plain, { ...plan.expected, r_values }, 'test'),
      /Unexpected R/,
    )
  }
  for (const q of [
    'Use R to fit a quadratic regression of Ozone on Temp adjusted for Wind',
    'Use R to explore Ozone versus Temp',
    'Use R to compare linear and quadratic fits for Ozone on Temp in cases only',
  ])
    assert.equal(tableExecution(q, fields).kind, 'blocked', q)
})

test('replay verifies source, numeric matrix, selected columns, labels and every slope', async () => {
  const plan = prepareAnalysis(generatedGoal(ask), fields, table)
  const { selection, labels, data, expected: output } = plan
  const job = { selection, sha256: await hash(data), output }
  assert.equal(await replayMatrix(table, job, labels), data)
  await assert.rejects(replayMatrix({ ...table, sha256: 'f'.repeat(64) }, job, labels))
  await assert.rejects(replayMatrix(table, { ...job, sha256: table.sha256 }, labels))
  await assert.rejects(replayMatrix(table, job, labels.slice().reverse()))
  for (const patch of [
    { transforms: ['raw', 'raw', 'raw', 'raw'] },
    { columns: [0, 1, 3, 2] },
    { excluded: 0 },
    { verify_r: true },
    { columns: [0, 1, 2, 20] },
  ])
    await assert.rejects(
      replayMatrix(table, { ...job, selection: { ...selection, ...patch } }, labels),
    )
  const slopes = output.slopes.slice()
  slopes[2] += 0.1
  await assert.rejects(replayMatrix(table, { ...job, output: { ...output, slopes } }, labels))
})

test('replay checks category order, exact projections and numeric summaries', async () => {
  const source = {
    ...parseTable('group,value\nA,5\nA,6\nB,2\nB,3\nB,NA', ','),
    sha256: 'c'.repeat(64),
  }
  for (const q of ['Use Python to compare value by group', 'Use Python to profile this table']) {
    const plan = prepareAnalysis(generatedGoal(q), schema(source), source)
    const { labels, levels, selection, data, expected: output } = plan
    const job = { selection, output, sha256: await hash(data) }
    assert.equal(await replayMatrix(source, job, labels, levels), data)
    await assert.rejects(replayMatrix(source, job, labels, [...levels, 'new']))
    const series = structuredClone(output.series)
    series[0][1] += 1
    await assert.rejects(
      replayMatrix(source, { ...job, output: { ...output, series } }, labels, levels),
    )
  }
})
