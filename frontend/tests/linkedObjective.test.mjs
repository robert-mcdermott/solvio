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

test('keeps an explicit prior lab window on the outcome clock even with labs first', () => {
  const timing = { days: 7, prior: 100, distinct: 192, lab: 0, anchor: 1, oldest: 6 }
  const panel = { ...visits.panel, visit: 'day', many: [0, 1], rows: [216, 240], timing }
  const tables = ['albumin', 'bilirubin'].map((name, source) => ({
    source,
    rows: panel.rows[source],
    sheet: null,
    columns: [field('patient_id', 'blocked_id'), field('day'), field(name)],
  }))
  const goal =
    'Using this table and this table, fit a mixed-effects model to test whether time-varying albumin predicts bilirubin adjusting for day. Use the latest lab within 7 days. Check whether missing visits change the conclusion. Include a report.'
  const request = plan(goal)
  assert.deepEqual(request.window, { days: 7, exposure: 'albumin' })
  const review = objectiveReview({ tables, links: [], panel }, request)
  assert.deepEqual(review.choice?.origins, [1, 0, 1], review.guidance)
  assert.deepEqual(review.choice.plan.window, request.window)
  assert.equal(review.review, false)
  assert.match(review.choice.reason, /24 unmatched/)
  assert.ok(
    !objectiveReview({ tables, links: [], panel: { ...panel, timing: null } }, request).choice,
  )
  for (const bad of ['0 days', '366 days', '7 days after each visit'])
    assert.ok(!plan(goal.replace('7 days', bad)))
  assert.ok(!plan(goal.replace('predicts', 'is associated with')))
  assert.ok(!plan(goal.replace('mixed-effects model', 'splines')))
  assert.deepEqual(
    plan(goal.replace('mixed-effects model', 'random slope model')).window,
    request.window,
  )
  assert.ok(!plan(goal.replace('Use the latest', 'Do not use the latest')))
})

test('distinguishes changes in direction and uncertainty from inability to check missingness', () => {
  const t = { value: 1, low: 0.6, high: 1.4, label: 'marker' }
  const m = {
    time: 'week',
    minGap: 1,
    maxGap: 6,
    intact: 45,
    sameDay: 50,
    gaps: 3,
    trailing: 2,
    changing: 15,
    effect: t,
    icc: 0.3,
    residual: 2,
    within: t,
    between: { value: -2, low: -3, high: -1 },
    complete: { value: 0.1, low: -0.3, high: 0.5 },
    lower: -0.8,
    higher: 1.2,
  }
  const fit = {
    used: 50,
    missing: 3,
    terms: [t],
    investigation: {
      longitudinal: m,
      diagnostics: {
        family: 'repeated',
        field: 'patient_id',
        participants: 20,
        largest: 4,
        singletons: 2,
      },
      pair: t,
      common: t,
      available: 50,
      omitted: [],
      scenarios: [],
      coding: [],
      missing: [3, 0],
    },
  }
  const headline = () => investigationSections(fit)[0].lines.join(' ')
  assert.match(headline(), /opposite directions/)
  assert.match(headline(), /changes whether the interval includes zero/)
  assert.match(headline(), /scenario reverses/)
  m.lower = null
  m.complete = null
  assert.match(headline(), /inconclusive/)
  assert.match(headline(), /refit failed/)
  m.effect = null
  assert.match(headline(), /marginal estimates only/)
})

test('routes changing exposures by event timing and protects baseline questions', () => {
  const events = {
    ...visits,
    tables: [{ ...left, columns: [...left.columns, field('follow_up_weeks')] }, visits.tables[1]],
  }
  const q = 'Does time-varying score predict time to admission after adjusting for age?'
  const run = ask(q, '', events)
  assert.equal(run.choice?.plan.unit, 'updated', run.guidance)
  assert.equal(run.review, false)
  const plain = q.replace('time-varying ', '')
  assert.deepEqual(ask(plain, '', events).choices, ['Use week 0', 'Use time-varying exposure'])
  assert.equal(ask(plain, 'Use time-varying exposure', events).choice?.plan.unit, 'updated')
  assert.equal(ask(plain, 'Use week 0', events).choice?.plan.unit, 'baseline')
  assert.match(
    ask(q, '', {
      ...events,
      tables: [{ ...left, columns: [...left.columns, field('follow_up_days')] }, visits.tables[1]],
    }).guidance,
    /matching units/,
  )
  assert.ok(!plan('Using this table and this table, ' + q + ' Use multiple imputation.'))
})
test('recognizes trajectory selection and imputation within one chat request', () => {
  const result = ask(
    'How does score change over time adjusting for age? Compare random slopes and nonlinear trajectories. Use multiple imputation for missing outcomes. Include a report.',
  )
  assert.deepEqual(result.choice?.plan.predictors, ['week', 'age_years'], result.guidance)
})

test('checks source files before fitting and keeps ambiguous coding out of the model', () => {
  const audit = plan('Check data quality across this table and this table.')
  assert.equal(audit.relationshipOnly, true)
  const dirty = {
    ...data,
    tables: [
      {
        ...left,
        columns: [id, { ...left.columns[1], kind: 'other', issue: 'mixed_codes' }, left.columns[2]],
      },
      { ...right, columns: [...right.columns, { ...field('weight'), extreme: 1, missing: 3 }] },
    ],
  }
  const review = objectiveReview(dirty, audit)
  assert.equal(review.choice, undefined)
  assert.match(review.guidance, /admission \(mixed codes\)/)
  assert.match(review.guidance, /weight \(3 missing, 1 extreme\)/)
  const stopped = objectiveReview(dirty, plan())
  assert.equal(stopped.choice, undefined)
  assert.match(stopped.guidance, /multiple binary coding schemes/)
  assert.equal(
    objectiveReview(data, audit, 'Does smoking predict admission adjusting for age?').choice.plan
      .family,
    'logistic',
  )
})

test('accepts automatic timing sensitivity with an explicit primary lab window', () => {
  const q =
    'Using this table and this table, does albumin predict bilirubin after adjusting for day? Use the latest lab within 9 days.'
  assert.deepEqual(
    plan(q + ' Check data quality and compare alternative measurement windows.').window,
    { exposure: 'albumin', days: 9 },
  )
  assert.equal(plan(q + ' Compare independent cohorts.'), undefined)
})
