import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import {
  calculateForChat,
  chatCalculationGoal,
  needsValidationFile,
} from '../src/chatCalculation.ts'
import { replayCalculation } from '../src/chatReplay.ts'
import { parseTable } from '../src/dataset.ts'

function table(data) {
  return {
    ...parseTable(data, ','),
    delimiter: ',',
    name: 'never-send.csv',
    sha256: 'f'.repeat(64),
  }
}
const example = (key) =>
  table(
    readFileSync(new URL('../../docs/examples/synthetic-' + key + '.csv', import.meta.url), 'utf8'),
  )
const crp = example('crp')
const comparison = 'Does CRP differ by treatment arm? Include a plot and a reproducible report.'

test('chat calculates the documented examples with the same settings used in replay', async () => {
  const air = example('air-quality')
  for (const q of [
    'Is ozone concentration associated with temperature?',
    'Analyze my dataset and prepare a report.',
  ]) {
    const item = await calculateForChat(air, q)
    assert.equal(item.figure.kind, 'scatter')
    assert.equal(item.figure.pairs.length, 14)
    assert.equal(item.chart.rows[0].value.toFixed(3), '0.909')
    await replayCalculation(air, item)
  }
  const adjusted = await calculateForChat(
    crp,
    'Regress CRP on treatment arm, adjusting for age and BMI.',
  )
  assert.equal(adjusted.figure.n, 21)
  assert.deepEqual(adjusted.run.settings.plan.adjust, ['c4', 'c5'])
  await replayCalculation(crp, adjusted)
})

test('automatic Welch comparisons report assumptions and still replay earlier reviewed results', async () => {
  const saved = await calculateForChat(crp, comparison)
  assert.equal(saved.run.settings.method, 'welch')
  assert.match(saved.text, /assumes independent observations/)
  assert.doesNotMatch(JSON.stringify(saved), /never-send|P01|confirmed by the researcher/)
  const old = {
    ...saved,
    text: saved.text.replace(
      'This test assumes independent observations. Check the sampling unit.',
      'Independent observations confirmed by the researcher.',
    ),
  }
  await replayCalculation(crp, old)
  await assert.rejects(replayCalculation(crp, { ...old, text: old.text + ' edited' }), /differs/)
})

test('protect scope, explicit review, unresolved roles, and incomplete adjustments', async () => {
  for (const goal of [
    'Compare CRP by treatment arm for women',
    'Plot CRP by treatment arm where age > 50',
    'Plot CRP vs age. Keep this local.',
    'Plot CRP vs age in Docker',
    'Plot CRP vs age and search PubMed for evidence',
    'Plot participant ID vs CRP',
    'Compare CRP by treatment arm and age',
    'Analyze my dataset and prepare a report.',
    'Regress CRP on treatment arm adjusting for BMI and smoking',
    'Plot CRP vs age, review first',
    'Does CRP differ by treatment arm? Use a paired test.',
  ])
    assert.equal(await calculateForChat(crp, goal), undefined, goal)
  const repeated = table('participant_id,arm,score\n1,A,8\n1,A,7\n2,B,9\n3,B,12\n')
  await assert.rejects(
    calculateForChat(repeated, 'Does score differ by arm?'),
    /repeated identifiers/,
  )
})

test('a validation request cannot silently become a training result', async () => {
  const ask = 'Compare longitudinal models for score by week across hospitals in my CSV.'
  assert.ok(chatCalculationGoal(ask) && needsValidationFile(ask))
  const train = table('participant_id,week,score,site\n1,1,1,A\n1,2,2,A\n2,1,2,A\n2,2,3,A\n')
  assert.equal(await calculateForChat(train, ask), undefined)
  await assert.rejects(calculateForChat(train, ask, train), /distinct validation cohort/)
  assert.equal(await calculateForChat(crp, comparison, train), undefined)
})

test('direct plots preserve axis order, missing values and exact input identity', async () => {
  const chart = await calculateForChat(crp, 'Plot CRP versus age')
  assert.equal(chart.figure.kind, 'scatter')
  assert.equal(chart.run.settings.plan.x, 'c4')
  assert.equal(chart.run.settings.plan.y, 'c3')
  assert.equal(chart.run.input, crp.sha256)
  await replayCalculation(crp, chart)
})

test('saying that the data is confidential does not change the calculation', async () => {
  const plain = await calculateForChat(crp, 'Does CRP differ by treatment arm?')
  assert.ok(plain)
  for (const q of [
    'Does CRP differ by treatment arm in our confidential data?',
    'Does CRP differ by treatment arm in this sensitive dataset?',
    'Does CRP differ by treatment arm in our private data?',
  ]) {
    const item = await calculateForChat(crp, q)
    assert.ok(item, q)
    assert.deepEqual(item.run.settings, plain.run.settings, q)
  }
})
