import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset, sampleTable } from '../src/dataset.ts'
import { calculate } from '../src/dataPlans.ts'
import { initialExpression, analyzeExpression, expressionExample } from '../src/expression.ts'
import { initialSurvival, survivalExample, survivalReport } from '../src/survival.ts'
import { initialPlan, reviewStudies, exampleStudies, reportFor } from '../src/forest.ts'
import {
  expressionSummary,
  tableSummary,
  forestSummary,
  survivalSummary,
} from '../src/resultSummary.ts'
import {
  volcanoData,
  forestData,
  survivalData,
  scatterData,
  modelSummary,
} from '../src/chatFigures.ts'
import { makeRecord, matchInput, reproduce, changes } from '../src/chatReplay.ts'

const file = (text) => new File([text], 'original.csv')
const read = (text) => readDataset(file(text), text === expressionExample)
async function save(table, report, settings, snapshot, figure) {
  const run = await makeRecord({ input: table.sha256, report, settings })
  assert.deepEqual(Object.keys(run).sort(), ['input', 'output', 'settings', 'version'])
  assert.match(run.output, /^[a-f0-9]{64}$/)
  const saved = JSON.parse(JSON.stringify({ ...snapshot, figure, run }))
  assert.deepEqual(JSON.parse(JSON.stringify(modelSummary(saved))), snapshot)
  return saved
}

test('expression replay checks the input, settings, calculation, summary and optional plot separately', async () => {
  const t = await read(expressionExample)
  const plan = initialExpression(t)
  const r = analyzeExpression(t, plan)
  const filters = { alpha: 0.05, minimum: 1 }
  const settings = { kind: 'expression', plan, filters, selected: 12 }
  const gene = r.genes[12]
  const saved = await save(
    t,
    r,
    settings,
    expressionSummary(r, filters, gene),
    volcanoData(r, filters, gene),
  )
  const { run } = saved
  const input = await matchInput(file(expressionExample), run)
  await assert.rejects(
    matchInput(file(expressionExample.replace('ESR1', 'marker_1')), run),
    /fingerprint differs/,
  )
  await assert.rejects(matchInput(file(expressionExample), { ...run, version: 'v2' }), /version/)
  const reordered = { ...settings, plan: Object.fromEntries(Object.entries(plan).reverse()) }
  const calc = await reproduce(input, { ...saved, run: { ...run, settings: reordered } })
  assert.equal(calc.selected, 12)
  assert.deepEqual(calc.report, r)
  assert.deepEqual(changes(settings, reordered), [])
  const revised = { ...settings, filters: { ...filters, minimum: 4 } }
  assert.deepEqual(changes(settings, revised), ['|log₂ FC| cutoff 1 → 4'])
  for (const patch of [
    { run: { ...run, settings: revised } },
    { run: { ...run, output: '0'.repeat(64) } },
    { text: 'A different summary' },
    { chart: { ...saved.chart, rows: [] } },
    { figure: { ...saved.figure, genes: saved.figure.genes.slice(1) } },
  ])
    await assert.rejects(reproduce(input, { ...saved, ...patch }), /differs/)
})

test('survival replay handles a selected time and an inference-only result', async () => {
  const t = await read(survivalExample)
  const plan = {
    ...initialSurvival(t),
    comparison: { logRank: true, cox: true, reference: 'Cohort A', covariates: [4] },
  }
  const r = survivalReport(t, plan)
  for (const time of [12, null]) {
    const saved = await save(
      t,
      r,
      { kind: 'survival', plan, time },
      survivalSummary(r, time ?? undefined),
      time === null ? undefined : survivalData(r, time),
    )
    const calc = await reproduce(t, saved)
    assert.equal(calc.time, time ?? undefined)
    assert.deepEqual(calc.report.inference, r.inference)
  }
})

test('forest replay applies reviewer exclusions before restoring estimates', async () => {
  const t = await read(exampleStudies)
  const plan = initialPlan(t, true)
  const omitted = [2]
  const r = reportFor(reviewStudies(t, plan, true), omitted)
  const saved = await save(t, r, { kind: 'forest', plan, omitted }, forestSummary(r), forestData(r))
  assert.deepEqual((await reproduce(t, saved)).report, r)
})

for (const [operation, x, y] of [
  ['summary', 'c2', null],
  ['counts', 'c4', null],
  ['groups', 'c2', 'c4'],
  ['scatter', 'c2', 'c3'],
]) {
  test('table replay preserves ' + operation + ' without saving the original table', async () => {
    const t = await read(sampleTable)
    const plan = { operation, x, y, unit: '', yUnit: '', missing: 'common' }
    const result = calculate(t, plan)
    const saved = await save(
      t,
      result.report,
      { kind: 'table', plan },
      tableSummary(result, true),
      operation === 'scatter' ? scatterData(result) : undefined,
    )
    assert.doesNotMatch(JSON.stringify(saved.run), /original.csv|North|South|fatigue|points/i)
    assert.deepEqual((await reproduce(t, saved)).result, result)
  })
}
