import test from 'node:test'
import assert from 'node:assert/strict'
import { modelPlan } from '../src/storedQuestions.ts'
import { suggestions } from '../src/storedDiscovery.ts'
import { comparisons, investigationSections } from '../src/storedInvestigation.ts'

const col = (name, kind = 'numeric') => ({ name, kind, missing: 0 })
const key = col('record_id', 'identifier')
const first = { source: 0, sheet: null, rows: 40, columns: [key, col('Score'), col('Dose')] }
const second = {
  source: 1,
  sheet: 'Study data',
  rows: 40,
  columns: [key, col('Age'), col('Arm', 'binary')],
}
const data = { tables: [first, second], links: [{ left: 0, right: 1, key: key.name, matched: 40 }] }
const select = (q) => suggestions(data, modelPlan(['lab.csv', 'visits.xlsx'], q))

test('a named multistep request resolves both tables and keeps adjustment and interaction separate', () => {
  for (const q of [
    'Investigate whether score is associated with dose adjusting for age and check subgroup differences by arm in this table and this table. Include a report.',
    'Using this table and this table, investigate the association between Score and Dose, adjusting for Age, with subgroup differences by Arm.',
    'Does score differ by dose in this table and this table? Adjust for age and test for interaction with arm.',
  ]) {
    const { automatic } = select(q)
    assert.equal(automatic.plan.method, 'investigation')
    assert.equal(automatic.plan.field, 'Score')
    assert.deepEqual(automatic.plan.predictors, ['Dose', 'Age', 'Arm'])
    assert.deepEqual(automatic.plan.categorical, ['Arm'])
    assert.equal(automatic.plan.subgroup, 'Arm')
    assert.equal(automatic.plan.key, 'record_id')
    assert.equal(automatic.plan.otherSheet, 'Study data')
  }
})
test('an unstated adjustment or stratum needs a human choice and identifiers are never offered', () => {
  for (const q of [
    'Investigate whether Score is associated with Dose across this table and this table',
    'Is Score associated with Dose in this table and this table? Investigate confounding, missing-data sensitivity, subgroup differences and alternative explanations.',
    'Is Score associated with Dose in this table and this table? Check confounding and subgroup differences by Arm.',
  ]) {
    const result = select(q)
    assert.equal(result.automatic, undefined)
    assert.ok(result.options.length)
    assert.ok(
      result.options.every(
        (o) => o.plan.predictors.includes('Age') && !o.plan.predictors.includes('record_id'),
      ),
    )
  }
  assert.equal(
    select(
      'Investigate whether Score is associated with Dose adjusting for unknown in this table and this table',
    ).options.length,
    0,
  )
  assert.equal(
    select(
      'Investigate whether Score is associated with Dose with subgroup differences by Age in this table and this table',
    ).options.length,
    0,
  )
})
test('sensitivity point estimates never appear as confidence intervals and non-replication is explicit', () => {
  const term = (label, value) => ({ label, value, low: value - 1, high: value + 1 })
  const fit = {
    terms: [term('dose', -2), term('age', 1)],
    used: 20,
    missing: 4,
    investigation: {
      pair: term('dose', 1),
      common: term('dose', 2),
      omitted: [term('age', 2)],
      available: 22,
      coding: [],
      missing: [2, 0, 2],
      scenarios: [
        { kind: 'low_outcome', rows: 22, slope: 0.2 },
        { kind: 'influence', rows: 19, slope: null },
      ],
      withheld: 'sparse',
    },
  }
  const text = investigationSections(fit)
    .flatMap((s) => s.lines)
    .join(' ')
  assert.match(text, /sign reverses/)
  assert.match(text, /sign reversed/)
  assert.match(text, /estimate unavailable/)
  assert.match(text, /Interaction withheld/)
  assert.equal(comparisons(fit).length, 4)
})

function oneTable(question, columns) {
  const plan = modelPlan(['outcomes.csv'], question)
  assert.ok(plan)
  const table = { ...first, columns: [...columns, col('age'), col('treatment', 'binary')] }
  return suggestions({ tables: [table], links: [] }, plan)
}

test('infer logistic, survival and participant-clustered designs without model names', () => {
  const binary = oneTable(
    'Is relapse associated with treatment adjusting for age in this table? Check model diagnostics.',
    [col('relapse', 'binary')],
  )
  assert.equal(binary.automatic.plan.family, 'logistic')
  assert.deepEqual(binary.automatic.plan.categorical, ['treatment'])
  const survival = oneTable(
    'Investigate whether follow up days is associated with treatment adjusting for age in this table.',
    [col('follow_up_days'), col('event', 'binary_numeric')],
  )
  assert.equal(survival.automatic.plan.family, 'cox')
  assert.equal(survival.automatic.plan.event, 'event')
  const repeated = oneTable(
    'How does score change over week adjusting for age with repeated measurements per patient_id in this table?',
    [col('week'), col('score'), col('patient_id', 'identifier')],
  )
  assert.equal(repeated.automatic.plan.family, 'repeated')
  assert.equal(repeated.automatic.plan.participant, 'patient_id')
})

test('incompatible outcomes or ambiguous clustering cannot silently produce independent estimates', () => {
  const clustered = { ...col('patient_id', 'identifier'), repeated: true }
  const q = 'Investigate whether score is associated with treatment adjusting for age in this table'
  for (const columns of [
    [clustered, col('score', 'binary')],
    [clustered, { ...clustered, name: 'participant_id' }, col('score')],
  ]) {
    assert.equal(oneTable(q, columns).options.length, 0)
  }
  const noEvent = oneTable(
    'Investigate whether survival time is associated with treatment adjusting for age in this table.',
    [col('survival_time')],
  )
  assert.match(noEvent.guidance, /binary event/)
  assert.equal(noEvent.automatic, undefined)
  assert.equal(
    oneTable('Fit logistic regression of score on treatment adjusting for age in this table', [
      col('score'),
    ]).options.length,
    0,
  )
  assert.throws(
    () =>
      modelPlan(
        ['outcomes.csv'],
        'Investigate survival by arm with repeated measurements per patient_id in this table',
      ),
    /unsupported/,
  )
})

test('hazard ratio interpretation checks the null of one and flags a time trend', () => {
  const term = { label: 'dose', low: 0.4, value: 0.7, high: 1.1 }
  const fit = {
    terms: [term, { ...term, label: 'age' }],
    used: 80,
    missing: 0,
    investigation: {
      pair: term,
      common: term,
      omitted: [term],
      available: 80,
      coding: [],
      missing: [0, 0, 0, 0],
      scenarios: [],
      diagnostics: { family: 'cox', events: 37, ph: 0.0002, field: 'status' },
      interaction: { first: term, second: term, difference: term, counts: [40, 40] },
    },
  }
  fit.investigation.coding = [{ field: 'arm', comparison: 'B', reference: 'A' }]
  const result = investigationSections(fit)
    .flatMap((s) => s.lines)
    .join(' ')
  assert.match(result, /includes one/)
  assert.match(result, /may vary over time/)
  assert.match(result, /Ratio of hazard ratios/)
  assert.doesNotMatch(result, /includes zero|Cook’s/)
})

test('natural adjusted questions preserve variable roles and investigation follow-ups', () => {
  const request = modelPlan(
    ['births.csv'],
    'this table Does smoking increase the odds of low birth weight after accounting for maternal age?',
  )
  const columns = [
    col('low_birth_weight', 'binary_numeric'),
    col('smoking', 'binary_numeric'),
    col('maternal_age'),
  ]
  const { plan } = suggestions({ tables: [{ ...first, columns }], links: [] }, request).automatic
  assert.equal(plan.family, 'logistic')
  assert.equal(plan.field, 'low_birth_weight')
  assert.deepEqual(plan.predictors, ['smoking', 'maternal_age'])
  const trend = oneTable(
    'How much does score change with dose after adjusting for age in this table?',
    [col('score'), col('dose')],
  )
  assert.equal(trend.automatic.plan.method, 'investigation')
  assert.equal(trend.automatic.plan.field, 'score')
  assert.deepEqual(trend.automatic.plan.predictors, ['dose', 'age'])
})

test('time to an event resolves only with an unambiguous duration and binary event', () => {
  for (const q of [
    'Does treatment predict time to serious infection after adjusting for age in this table?',
    'Is time to serious infection associated with treatment controlling for age in this table?',
  ]) {
    const event = col('serious_infection', 'binary_numeric')
    const days = col('follow_up_days')
    const { plan } = oneTable(q, [days, event]).automatic
    assert.equal(plan.field, days.name)
    assert.equal(plan.event, event.name)
    assert.equal(plan.family, 'cox')
    assert.deepEqual(plan.predictors, ['treatment', 'age'])
    for (const columns of [
      [event],
      [days],
      [days, event, col('survival_time')],
      [days, col(event.name)],
    ])
      assert.equal(oneTable(q, columns).automatic, undefined)
  }
})
