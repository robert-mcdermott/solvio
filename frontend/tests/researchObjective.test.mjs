import assert from 'node:assert/strict'
import test from 'node:test'
import { objectiveRequest, objectiveReview } from '../src/researchObjective.ts'

const col = (name, kind = 'numeric') => ({ name, kind, missing: 0 })
const columns = [
  col('participant_id', 'identifier'),
  col('readmission', 'binary_numeric'),
  col('age_years'),
  col('smoking_status', 'binary'),
  col('baseline_bmi'),
  col('discharge_score'),
  col('follow_up_days'),
]
const profile = (fields = columns) => ({
  tables: [{ source: 0, sheet: null, rows: 120, columns: fields }],
  links: [],
})
function investigate(question, reply = '', fields = columns, proposal) {
  const r = objectiveRequest(question, 'csv')
  assert.ok(r, question)
  return objectiveReview(profile(fields), r, reply, proposal)
}
test('one focused clarification keeps the original endpoint and resolves actual column names', () => {
  const q = 'What factors are associated with readmission in this table?'
  const request = investigate(q)
  assert.deepEqual(request.choices, ['age_years', 'smoking_status', 'baseline_bmi'])
  assert.ok(!request.choice)
  const result = investigate(q, 'Start with smoking, adjusting for age')
  assert.equal(result.choice.plan.family, 'logistic')
  assert.deepEqual(result.choice.plan.predictors, ['smoking_status', 'age_years'])
  assert.equal(result.review, false)
  assert.deepEqual(investigate(q, 'age').choice.plan.predictors, ['age_years'])
  assert.equal(investigate(q, 'only among men').choice, undefined)
})
test('selects a design without substituting a different endpoint', () => {
  const auto = investigate(
    'I want to understand whether smoking increases the risk of readmission in this table. Check if the result holds up.',
  )
  assert.equal(auto.choice.plan.field, 'readmission')
  assert.equal(auto.choice.plan.family, 'logistic')
  const cox = investigate(
    'My goal is to determine whether smoking predicts time to readmission in this table.',
  )
  assert.equal(cox.choice.plan.field, 'follow_up_days')
  assert.equal(cox.choice.plan.event, 'readmission')
  assert.equal(cox.choice.plan.family, 'cox')
  const clustered = [{ ...columns[0], repeated: true }, ...columns.slice(1)]
  assert.equal(
    investigate('Does smoking predict discharge score?', '', clustered).choice.plan.family,
    'repeated',
  )
  assert.ok(!investigate('Does smoking predict readmission?', '', clustered).choice)
})
test('baseline proposals require review and use neither outcomes nor post-exposure fields', () => {
  const result = investigate(
    'Help me understand whether smoking predicts readmission in this table, accounting for baseline differences.',
  )
  assert.equal(result.review, true)
  assert.deepEqual(result.choice.plan.predictors, ['smoking_status', 'age_years', 'baseline_bmi'])
  assert.ok(
    !investigate('Does smoking predict readmission?', '', [...columns, col('smoking level')])
      .choice,
  )
  assert.ok(!investigate('Does participant id predict readmission?').choice)
})
test('proposed roles are reviewed locally and never give access to arbitrary inputs', () => {
  const q =
    'Our research objective is to investigate smoking in relation to readmission using this table.'
  const example = {
    exposure: 'smoking',
    outcome: 'readmission',
    adjustments: [],
    time_to_event: false,
  }
  assert.equal(investigate(q, '', columns, example).review, true)
  assert.ok(!investigate(q, '', columns, { ...example, outcome: 'not in file' }).choice)
  for (const text of [
    'Use Python',
    'Use the browser',
    'Exclude women',
    'among participants under 40',
    'search PubMed',
    'test an interaction',
    'only adults',
    'from storage',
  ])
    assert.equal(objectiveRequest(q + ' ' + text, 'csv'), undefined)
})
test('symmetric questions ask for direction before fitting and retain adjustment fields', () => {
  const question = 'Is smoking associated with readmission adjusting for age in this table?'
  assert.deepEqual(investigate(question).choices, ['smoking_status', 'readmission'])
  for (const reply of ['readmission', 'Use readmission as the outcome']) {
    const answer = investigate(question, reply)
    assert.equal(answer.review, false)
    assert.equal(answer.choice.plan.field, 'readmission')
    assert.deepEqual(answer.choice.plan.predictors, ['smoking_status', 'age_years'])
  }
  assert.equal(investigate(question, 'smoking').choice.plan.field, 'smoking_status')
  assert.ok(!investigate(question, 'age').choice)
  const broad = 'What predicts readmission after adjusting for age in this table?'
  assert.ok(!investigate(broad).choices.includes('age_years'))
  assert.deepEqual(investigate(broad, 'smoking').choice.plan.predictors, [
    'smoking_status',
    'age_years',
  ])
})

test('leaves simple comparisons and explicit statistical methods to existing tools', () => {
  assert.equal(objectiveRequest('Is age related to score in this table?', 'xlsx'), undefined)
  assert.equal(
    objectiveRequest('I want to fit a linear regression in this table', 'csv'),
    undefined,
  )
})
