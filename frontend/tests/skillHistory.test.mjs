import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readDataset } from '../src/dataset.ts'
import {
  analyzeExpression,
  expressionExample,
  initialExpression,
  planProblem,
} from '../src/expression.ts'
import { initialSurvival, survivalExample, survivalReport } from '../src/survival.ts'
import {
  expressionRecord,
  remapSkill,
  skillMeasures,
  survivalRecord,
  verifySkill,
} from '../src/skillHistory.ts'
import { matchHeaders } from '../src/workflowHistory.ts'

const read = (text) => readDataset(new File([text], 'private.csv'), true)
const saved = (snapshot) => ({ snapshot, project: 'demo', item: { version: 1 } })
const filters = { alpha: 0.05, minimum: 1 }

test('expression saves conceal sample headers and require new biological assignments on a changed matrix', async () => {
  const table = await read(expressionExample)
  const plan = initialExpression(table)
  const result = await expressionRecord(table, analyzeExpression(table, plan), filters)
  assert.deepEqual([result.tested, result.higher, result.lower, result.skipped], [600, 38, 39, 0])
  assert.deepEqual(result.labels, { c1: table.columns[0] })
  const raw = JSON.stringify(result)
  assert.doesNotMatch(raw, /GATA3|private.csv|means|genes/)
  assert.ok(!raw.includes(table.columns[1]))
  const loaded = JSON.parse(raw)
  const original = remapSkill(saved(loaded), table, matchHeaders(loaded, table))
  const replay = await expressionRecord(table, analyzeExpression(table, original.plan), filters)
  assert.equal(await verifySkill(loaded, replay), true)
  await assert.rejects(verifySkill(loaded, { ...replay, higher: 0 }), /different results/)
  const other = await read(expressionExample.replace(table.columns[1], 'replicate 1'))
  const next = remapSkill(saved(loaded), other, matchHeaders(loaded, other))
  assert.deepEqual(next.plan.reference, [])
  assert.deepEqual(next.plan.comparison, [])
  assert.match(planProblem(other, next.plan), /independent/)
})

test('imported results keep contrast direction and raw p-value protection after remapping', async () => {
  const input = await read('Gene,log2FC,p\na,2,0.001\nb,-1,0.01\nc,0,NA\n')
  const plan = {
    ...initialExpression(input),
    baseline: 'A',
    contrast: 'B',
    correction: 'Bonferroni',
  }
  const first = await expressionRecord(input, analyzeExpression(input, plan), filters)
  assert.deepEqual([first.tested, first.skipped, first.higher, first.lower], [2, 1, 1, 1])
  const other = await read('adjusted p,Symbol,Effect,raw p\n0.03,a,1,0.02\n0.05,b,3,0.04\n')
  const mapping = { c1: 'c2', c2: 'c3', c3: 'c1' }
  const mapped = remapSkill(saved(first), other, mapping)
  assert.match(planProblem(other, mapped.plan), /unadjusted/)
  const next = remapSkill(saved(first), other, { ...mapping, c3: 'c4' })
  const second = await expressionRecord(other, analyzeExpression(other, next.plan), filters)
  assert.equal(await verifySkill(first, second), false)
  assert.equal(second.plan.correction, 'Bonferroni')
  assert.equal(second.plan.contrast, 'B')
  assert.equal(skillMeasures(second).get('Higher'), 1)
})

test('cohort aggregates omit identifiers and event times, retain global tests and remap predictors', async () => {
  const table = await read(survivalExample)
  const plan = {
    ...initialSurvival(table),
    comparison: { logRank: true, cox: true, reference: 'Cohort A', covariates: [4] },
  }
  const first = await survivalRecord(table, survivalReport(table, plan))
  assert.deepEqual(
    first.cohorts.map((c) => c.median),
    [14, 22],
  )
  assert.doesNotMatch(JSON.stringify(first), /S36|private.csv|steps|observations|coefficients/)
  assert.ok(first.coxP > 0 && first.logRankP > 0)
  assert.equal(first.ratios.length, 2)
  assert.match(skillMeasures(first).get('HR (95% CI) · "Cohort B" vs "Cohort A"'), /^0.525/)
  assert.match(skillMeasures(first).get('HR (95% CI) · "Age (years)" per unit'), /^1.064/)
  const other = await read(
    survivalExample
      .trim()
      .split('\n')
      .map((line) => line.split(',').reverse().join(','))
      .join('\n'),
  )
  const next = remapSkill(saved(first), other, matchHeaders(first, other))
  assert.deepEqual(next.plan.comparison.covariates, [0])
  assert.equal(next.plan.columns.id, 4)
  const second = await survivalRecord(other, survivalReport(other, next.plan))
  assert.deepEqual(skillMeasures(first), skillMeasures(second))
  assert.equal(await verifySkill(first, second), false)
  const renamed = await read(survivalExample.replaceAll('Cohort B', 'Cohort C'))
  await assert.rejects(
    verifySkill(first, await survivalRecord(renamed, survivalReport(renamed, plan))),
    /Cohorts changed/,
  )
})

test('plain survival verifies after JSON null normalization and distinguishes an unreached median', async () => {
  const table = await read('Participant,Months,Death\nabc,4,0\ndef,6,0\n')
  const plan = {
    ...initialSurvival(table),
    event: '',
    censored: '0',
    origin: 'Enrollment',
    endpoint: 'Death',
    unit: 'months',
  }
  const first = await survivalRecord(table, survivalReport(table, plan))
  const stored = { ...first, plan: { ...first.plan, comparison: null } }
  const mapped = remapSkill(saved(stored), table, matchHeaders(first, table))
  assert.equal(
    await verifySkill(stored, await survivalRecord(table, survivalReport(table, mapped.plan))),
    true,
  )
  assert.ok([...skillMeasures(first).values()].includes('Not reached'))
  await assert.rejects(
    verifySkill(first, { ...first, output: 'a'.repeat(64) }),
    /different results/,
  )
})
