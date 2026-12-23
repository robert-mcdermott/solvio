import test from 'node:test'
import assert from 'node:assert/strict'
import { linkedObjective, objectiveReview } from '../src/researchObjective.ts'
import { verifyMatch } from '../src/storedDiscovery.ts'
import { investigationSections } from '../src/storedInvestigation.ts'

const field = (name, kind = 'numeric') => ({ name, kind, missing: 0 })
const id = field('patient_id', 'identifier')
const left = {
  source: 0,
  rows: 80,
  sheet: null,
  columns: [id, field('admission', 'binary_numeric'), field('age_years')],
}
const right = {
  source: 1,
  rows: 80,
  sheet: 'Enrollment',
  columns: [id, field('smoking_status', 'binary_numeric'), field('baseline_bmi')],
}
const link = { left: 0, right: 1, key: id.name, matched: 80 }
const data = { tables: [left, right], links: [link] }
const goal =
  'Using this table and this table, does smoking predict admission after adjusting for age? Include a report.'
const plan = (q = goal) => linkedObjective(q, ['csv', 'xlsx'])

test('maps two files, chooses an outcome family and verifies the returned field origins', () => {
  const result = objectiveReview(data, plan())
  assert.equal(result.review, false)
  const choice = result.choice
  assert.deepEqual(choice.origins, [0, 1, 0])
  assert.equal(choice.plan.family, 'logistic')
  assert.equal(choice.plan.otherSheet, 'Enrollment')
  assert.equal(choice.plan.key, 'patient_id')
  const fit = {
    used: 71,
    missing: 9,
    left_only: 0,
    right_only: 0,
    linkage: choice.origins.map((source) => ({ source })),
  }
  verifyMatch(choice, fit)
  assert.throws(() => verifyMatch(choice, { ...fit, linkage: fit.linkage.slice(1) }))
  fit.linkage[0].source = 1
  assert.throws(() => verifyMatch(choice, fit))
})
test('does not invent joins, choose among competing keys, or hide unmatched rows', () => {
  assert.ok(!objectiveReview({ ...data, links: [] }, plan()).choice)
  const partial = objectiveReview({ ...data, links: [{ ...link, matched: 58 }] }, plan())
  assert.equal(partial.review, true)
  assert.deepEqual(partial.choice.unmatched, [22, 22])
  const multiple = { ...data, links: [link, { ...link, key: 'sample_id' }] }
  assert.ok(!objectiveReview(multiple, plan()).choice)
  assert.equal(objectiveReview(multiple, plan(), '', undefined, 0).review, true)
  const blocked = {
    ...data,
    tables: [
      left,
      { ...right, columns: [...right.columns, field('participant_id', 'blocked_id')] },
    ],
  }
  assert.ok(!objectiveReview(blocked, plan()).choice)
  assert.ok(
    !objectiveReview(data, plan('Does age predict admission using this table and this table?'))
      .choice,
  )
  assert.ok(
    !objectiveReview(
      { ...data, tables: [left, { ...right, columns: [...right.columns, field('age_years')] }] },
      plan(),
    ).choice,
  )
})
test('asks for the scientific choice and preserves both sources through clarification', () => {
  const broad = plan('What factors predict admission in this table and this table?')
  assert.ok(objectiveReview(data, broad).choices.includes('smoking_status'))
  const next = objectiveReview(data, broad, 'Start with smoking, adjusting for age')
  assert.deepEqual(next.choice.plan.predictors, ['smoking_status', 'age_years'])
  assert.equal(next.choice.plan.key, 'patient_id')
  for (const q of [
    'Validate across independent cohorts',
    'Compare these separately',
    'Only among men',
    'use python',
    'filter on age',
  ])
    assert.equal(plan(goal + ' ' + q), undefined)
  assert.equal(linkedObjective(goal, ['csv', 'hdf5']), undefined)
  assert.equal(linkedObjective(goal, ['csv', 'csv', 'csv']), undefined)
})
test('reports sparse unmatched groups and interprets ratio reversals relative to one', () => {
  const term = (label, value) => ({ label, value, low: value - 0.3, high: value + 0.3 })
  const fit = {
    used: 80,
    missing: 0,
    left_only: 4,
    right_only: 0,
    terms: [term('x', 1.5), term('age', 1), term('weight', 1)],
    linkage: [
      {
        field: 'x',
        source: 0,
        matched: { n: 80, mean: 35, sd: 6 },
        unmatched: { n: 4, mean: null, sd: null },
      },
    ],
    investigation: {
      diagnostics: { family: 'logistic', events: 35, brier: 0.2 },
      individual: [term('age', 1.1), null],
      available: 80,
      common: term('x', 0.6),
      pair: term('x', 0.6),
      omitted: [term('weight', 1.1), term('age', 0.6)],
      scenarios: [],
      coding: [],
      missing: [0, 0, 0, 0],
    },
  }
  const report = investigationSections(fit)
    .flatMap((s) => s.lines)
    .join(' ')
  assert.match(report, /No mean comparison/)
  assert.match(report, /also reverses.*interval includes 1/)
  assert.match(report, /weight alone produced no stable estimate/)
})

test('relationship discovery answers first without fitting an unsolicited model', () => {
  const request = plan('Can you link this table and this table?')
  const review = objectiveReview(data, request)
  assert.ok(!review.choice)
  assert.match(review.guidance, /File 1 has admission/)
  assert.match(review.guidance, /File 2 has smoking_status/)
  assert.ok(objectiveReview(data, request, 'Does smoking predict admission?').choice)
  assert.ok(
    !plan('Join this table and this table on some_key and see if smoking predicts admission'),
  )
})

const visits = {
  tables: [
    left,
    {
      source: 1,
      sheet: null,
      rows: 240,
      columns: [
        field('patient_id', 'blocked_id'),
        field('week'),
        field('score'),
        field('positive', 'binary_numeric'),
      ],
    },
  ],
  links: [],
  panel: {
    key: 'patient_id',
    visit: 'week',
    many: [1],
    rows: [80, 240],
    people: [80, 80],
    common: 80,
    participants: 80,
    matched: 240,
    baseline: 80,
  },
}
const ask = (goal, reply = '', data = visits) =>
  objectiveReview(data, plan('Using this table and this table, ' + goal), reply)

test('uses the outcome unit, checks field origins and keeps visit counts distinct from people', () => {
  const { choice, review } = ask('Does age predict score across visits?')
  assert.equal(review, false)
  assert.equal(choice.rows, 240)
  assert.deepEqual(choice.origins, [1, 0])
  assert.equal(choice.plan.participant, choice.plan.key)
  assert.equal(choice.plan.family, 'repeated')
  assert.equal(choice.plan.unit, 'visit')
  const fit = {
    used: 231,
    missing: 9,
    left_only: 0,
    right_only: 0,
    panel: { ...visits.panel, origins: choice.origins },
  }
  verifyMatch(choice, fit)
  assert.throws(() => verifyMatch(choice, { ...fit, panel: { ...fit.panel, participants: 77 } }))
  assert.throws(() => verifyMatch(choice, { ...fit, panel: { ...fit.panel, origins: [0, 1] } }))
  assert.match(ask('Does age predict positive?').guidance, /Repeated binary/)
  assert.ok(!ask('Does baseline score predict positive?').choice)
  assert.equal(
    ask('Does age predict score?', '', { ...visits, panel: { ...visits.panel, matched: 199 } })
      .review,
    true,
  )
})
test('uses elapsed time for trends, never a visit identifier', () => {
  const question = 'How does score change over time after adjusting for age?'
  assert.deepEqual(ask(question).choice.plan.predictors, ['week', 'age_years'])
  const opaque = { ...visits, panel: { ...visits.panel, visit: 'visit_id' } }
  assert.match(ask(question, '', opaque).guidance, /elapsed time/)
})
test('a single endpoint needs baseline evidence and a timing choice before fitting', () => {
  const question = 'Does score predict admission after adjusting for age?'
  assert.deepEqual(ask(question).choices, ['Use week 0'])
  const { choice } = ask(question, 'Use baseline')
  assert.equal(choice.rows, 80)
  assert.equal(choice.plan.family, 'logistic')
  assert.equal(choice.plan.unit, 'baseline')
  assert.ok(!choice.plan.participant)
  assert.deepEqual(
    ask('Does baseline score predict admission after adjusting for age?').choice.plan,
    choice.plan,
  )
  assert.ok(
    !ask(question, 'Use week 0', { ...visits, panel: { ...visits.panel, baseline: 0 } }).choice,
  )
  const first = ask('What predicts admission?', 'score adjusting for age')
  assert.deepEqual(
    objectiveReview(visits, { format: 'csv', objective: first.continuation }, 'Use week 0').choice
      .plan,
    choice.plan,
  )
})

test('keeps ordinary two-file worksheet investigations on their established path', () => {
  assert.equal(
    plan(
      'Investigate whether ozone is associated with temp adjusting for wind in this table and this table. Include a report.',
    ),
    undefined,
  )
})
