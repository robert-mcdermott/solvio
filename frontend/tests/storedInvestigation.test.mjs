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
