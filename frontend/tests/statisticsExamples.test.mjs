import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import { runRegression } from '../src/regression.ts'
import { regressionDraft, unmatchedAdjustments } from '../src/regressionPlan.ts'
import { prepareStudy, runStudy, studyColumns } from '../src/studyAnalysis.ts'

const example = (key) => {
  const name = 'synthetic-' + key + '.csv'
  const csv = readFileSync(new URL('../../docs/examples/' + name, import.meta.url), 'utf8')
  return { name, ...parseTable(csv, ','), delimiter: ',', sha256: null }
}

function analyze(data, question) {
  const { plan } = studyColumns(profile(data, 'common'), question)
  const { method } = prepareStudy(data, plan)
  return runStudy(data, plan, method).report
}

test('the guide’s specific and open-ended air quality questions give the same complete pairs', () => {
  const air = example('air-quality')
  for (const question of [
    'Is ozone concentration associated with temperature?',
    'Analyze my dataset and prepare a report.',
  ]) {
    const r = analyze(air, question)
    assert.equal(r.observed, 14)
    assert.equal(r.pearson.toFixed(3), '0.909')
    assert.equal(r.spearman.toFixed(3), '0.921')
  }
})

test('documented CRP comparison, sensitivity plot and refit use their respective samples', () => {
  const crp = example('crp')
  const group = analyze(crp, 'Does CRP differ by treatment arm? Include a plot and a reproducible report.')
  assert.deepEqual(group.groups.map((g) => g.observed), [11, 12])
  assert.equal(group.effect.difference.toFixed(1), '0.6')
  const cols = profile(crp, 'common')
  const question = 'Regress CRP on treatment arm, adjusting for age and BMI.'
  const plan = regressionDraft(question, cols)
  assert.equal(unmatchedAdjustments(question, cols, plan), '')
  const { figure } = runRegression(crp, plan)
  assert.equal(figure.n, 21)
  const [adjusted, crude, , omitAge] = figure.intervals
  assert.equal(crude.estimate.toFixed(3), '0.593')
  assert.deepEqual(
    [adjusted.estimate, adjusted.lower, adjusted.upper].map((v) => v.toFixed(3)),
    ['0.319', '-0.206', '0.844'],
  )
  assert.equal(omitAge.label, 'Omit Age')
  const refit = runRegression(crp, { ...plan, adjust: plan.adjust.slice(1) })
  assert.equal(refit.figure.n, 22)
})
