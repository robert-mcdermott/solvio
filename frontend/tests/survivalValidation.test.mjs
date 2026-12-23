import { checkCohortOrder } from '../src/survivalValidation.ts'
import assert from 'node:assert/strict'
import test from 'node:test'
import {
  calculateForChat,
  chatCalculationGoal,
  needsValidationFile,
} from '../src/chatCalculation.ts'
import { replayCalculation } from '../src/chatReplay.ts'
import { concordance, validateSurvival, validationPlan } from '../src/survivalValidation.ts'
import { survivalValidationScript } from '../src/survivalValidationScript.ts'

const q =
  'Train a survival model using marker and age on this table and validate it in this table at 100 days. Compare models and plot the results.'
function study(id, reverse = false) {
  const rows = Array.from({ length: 150 }, (_, i) => {
    const marker = (i * 17) % 31
    const time = 80 + 2 * (reverse ? marker : 30 - marker) + ((i * 19) % 43)
    return [id + '-' + i, String(time), i % 4 ? '1' : '0', String(marker), String(30 + (i % 29))]
  })
  return {
    columns: ['participant_id', 'time_days', 'event', 'marker', 'age'],
    rows,
    sha256: id.repeat(64),
    delimiter: ',',
    name: 'hidden.csv',
  }
}

test('paired concordance gives half credit to risk ties and compares events with same-day censoring', () => {
  const r = [
    { time: 3, event: true },
    { time: 2, event: false },
    { time: 2, event: true },
    { time: 2, event: true },
  ]
  const result = concordance(r, [1, 2, 2, 3])
  assert.equal(result.c, 3.5 / 4)
  assert.ok(Math.abs(result.influence.reduce((a, b) => a + b, 0)) < 1e-12)
  assert.throws(() => concordance(r.slice(-2), [3, 2]), /No comparable/)
})

test('cohort reversal triggers a warning without validation leakage or participant records in chat', async () => {
  assert.ok(chatCalculationGoal(q) && needsValidationFile(q))
  const a = study('a'),
    b = study('b', true)
  const item = await calculateForChat(a, q, b)
  assert.match(item.text, /Higher scores tracked lower hazards/)
  assert.doesNotMatch(JSON.stringify(item), /hidden\.csv|a-123|b-123/)
  const { rebuilt } = await replayCalculation(a, item, b)
  const original = rebuilt.report.models[0]
  assert.ok(original.c < 0.3 && original.apparent > 0.7)
  const normal = validateSurvival(a, item.run.settings.plan, study('b')).report.models[0]
  assert.deepEqual(normal.beta, original.beta)
  assert.ok(Math.abs(normal.predicted - original.predicted) < 1e-12)
  assert.ok(normal.c > 0.7)
  await assert.rejects(replayCalculation(a, item, study('c')), /original independent/)
  await assert.rejects(replayCalculation(a, item, study('b')), /differs/)
})

test('blocked inputs and ambiguous requests do not silently become simpler analyses', async () => {
  const a = study('a'),
    b = study('b')
  for (const [text, why] of [
    ['100 months', /units/],
    ['200 days', /horizon/],
    ['-100 days', /horizon/],
    ['100 days with competing risks', /baseline/],
  ]) {
    await assert.rejects(calculateForChat(a, q.replace('100 days', text), b), why)
  }
  for (const text of [' local only', ' do not save', ' search PubMed', ' in Docker', ' weighted'])
    assert.equal(chatCalculationGoal(q + text), false)
  await assert.rejects(calculateForChat(a, q, a), /distinct cohorts/)
  await assert.rejects(calculateForChat(a, q.replace('age', 'other'), b), /predictor/)
  for (const [j, value, why] of [
    [0, 'A-1', /disjoint/],
    [0, 'b-1', /disjoint/],
    [1, 'NA', /positive/],
    [2, '2', /event/],
    [3, 'bad', /numeric/],
  ]) {
    const bad = study('b')
    bad.rows[0][j] = value
    await assert.rejects(calculateForChat(a, q, bad), why)
  }
  assert.throws(
    () => survivalValidationScript({ ...validationPlan(a, q, b), time: '1); bad()' }),
    /Invalid/,
  )
})

test('comparison uses matched complete cases, follows headers and repeats checks within training ranges', () => {
  const a = study('a'),
    b = study('b')
  b.rows[1][4] = 'NA'
  b.rows[2][4] = '90'
  const plan = validationPlan(a, q, b)
  const expected = validateSurvival(a, plan, b).report
  assert.equal(expected.validation.n, 149)
  assert.equal(expected.models[0].within.n, 148)
  assert.equal(expected.models.length, 2)
  assert.deepEqual(
    validateSurvival(a, plan, {
      ...b,
      columns: b.columns.reverse(),
      rows: b.rows.map((r) => r.reverse()),
    }).report,
    expected,
  )
})

test('constant risk in the second cohort cannot be interpreted as successful transfer', async () => {
  const a = study('a'),
    b = study('b')
  b.rows.forEach((row) => {
    row[3] = '10'
    row[4] = '36'
  })
  const result = await calculateForChat(a, q, b)
  assert.match(result.text, /could not be calibrated/)
  assert.match(result.text, /uncertainty unavailable/)
  assert.equal(result.chart.rows[1].value, 0.5)
})

test('conversational validation preserves predictor order and stops reversed cohort roles', async () => {
  const a = study('a'),
    b = study('b')
  for (const wording of [
    'Will a Cox model trained on this table using marker and age generalize to this table at 100 days?',
    'Train a survival model on this table using marker and age, then validate it on this table at 100 days.',
    'Using this table and this table, does a survival model with marker and age hold up at 100 days?',
  ]) {
    checkCohortOrder(wording)
    const item = await calculateForChat(a, wording, b)
    assert.deepEqual(item.run.settings.plan.predictors, [3, 4])
  }
  for (const reversed of [
    'Validate on this table after fitting a Cox model on this table.',
    'This study uses this table as the test cohort and this table as the training cohort.',
    'Does risk at this table generalize if I train the model on this table?',
  ])
    assert.throws(() => checkCohortOrder(reversed), /training table first/)
  assert.equal(chatCalculationGoal(q + ' Then send results.'), false)
})
