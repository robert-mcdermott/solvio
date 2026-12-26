import test from 'node:test'
import assert from 'node:assert/strict'
import { modelEvidence, shapeSummary } from '../src/modelTrials.ts'
import { parseTable } from '../src/dataset.ts'
import {
  clinicalStream,
  projectRegression,
  projectRoles,
  regressionFollowup,
  streamingRoles,
} from '../src/projectRegression.ts'
import { singleReferences } from '../src/adjustedCohorts.ts'

test('project investigations preserve the direction, adjustments and runner preference', () => {
  const roles = ['score', 'dose', 'age', 'baseline']
  for (const text of [
    'Does dose predict score after adjusting for age and baseline in this table?',
    'Using this table, investigate whether dose predicts score adjusted for age, baseline.',
    'In this table, is score associated with dose after controlling for age and baseline?',
  ]) {
    assert.deepEqual(projectRegression(text + ' Check robustness on the local runner.'), {
      roles,
      execution: 'local',
    })
    assert.deepEqual(projectRegression(text + ' Verify in R and Python on a remote agent.'), {
      roles,
      execution: 'remote',
    })
    assert.deepEqual(projectRegression(text + ' Check robustness.'), { roles, execution: 'auto' })
    assert.equal(projectRegression(text), undefined)
  }
  assert.equal(regressionFollowup('Please check robustness on the local runner.'), 'local')
  assert.equal(regressionFollowup('Verify in R and Python on a remote agent.'), 'remote')
  assert.equal(regressionFollowup('Check robustness in men only.'), undefined)
  assert.equal(regressionFollowup("Don't run follow-up analyses."), undefined)
})

test('never drop a filter or silently choose a different adjustment', () => {
  for (const extra of [
    'among adults',
    'in the browser only',
    'without age',
    'with repeated measures',
    'where score > 3',
  ]) {
    assert.equal(
      projectRegression(
        'Does dose predict score adjusting for age ' + extra + '? Check robustness.',
      ),
      undefined,
    )
  }
  const table = parseTable('score,dose,age\n1,2,3\n4,5,6\n7,8,9', ',')
  assert.throws(() => projectRoles(table, ['score', 'dose', 'height']), /height/)
  assert.throws(() => projectRoles(table, ['score', 'dose', 'Dose']), /different columns/)
})

test('preflight compares identical records and treats a first-row yes as the event', () => {
  const rows = Array.from({ length: 200 }, (_, i) => {
    const age = 18 + ((i * 13) % 41)
    const dose = (i * 11) % 25
    return [(i * 97) % 199 < 65 + age ? 'yes' : 'no', dose, i % 10 ? age : 'NA'].join(',')
  })
  const table = parseTable(['outcome,dose,age', ...rows].join('\n'), ',')
  const plan = projectRoles(table, ['outcome', 'dose', 'age'])
  assert.equal(plan.event, 0)
  const { checks, alternatives } = singleReferences(table, plan)
  assert.equal(checks[0][1], 180)
  assert.equal(alternatives.crude[0][1], 180)
  assert.equal(alternatives.available[0][1], 200)
  assert.equal(checks.find((r) => r[0] === 6)[1], 200)
})

test('revises a logistic interaction signal only when the same contrast is verified with curvature', () => {
  const run = {
    plan: {
      steps: [
        { labels: ['outcome', 'dose', 'age', 'sex'], selection: { transforms: ['category'] } },
      ],
    },
  }
  const rows = [
    { key: 'curve', term: 1, values: [1, 90, 1.1, 0.9, 1.3] },
    { key: 'interaction', term: 2, values: [2, 90, 1.4, 1.1, 1.7] },
    { key: 'joint', term: 3, values: [3, 90, 1, 0.8, 1.2] },
    { key: 'joint', term: 2, values: [2, 80, 1, 0.8, 1.2] },
  ]
  assert.equal(shapeSummary(run, rows), undefined)
  rows[3].values[1] = 90
  assert.match(shapeSummary(run, rows), /includes the null for age/)
  rows[3].values = [2, 90, 1.4, 1.2, 1.5]
  assert.equal(shapeSummary(run, rows), undefined)
})

test('a large project table needs no runner keywords and a direct storage request preserves the target', () => {
  const roles = ['score', 'dose', 'age', 'baseline']
  const prompt = 'Does dose predict score after adjusting for age and baseline in this table'
  assert.deepEqual(projectRegression(prompt + '?', 30000), { roles, execution: 'auto' })
  assert.deepEqual(
    projectRegression(prompt + ' directly from storage? Check robustness on a remote agent.'),
    { roles, execution: 'remote', storage: true },
  )
  for (const restriction of [
    'in the browser only',
    'among adults',
    'without age',
    "don't run on a remote agent",
  ]) {
    assert.equal(projectRegression(prompt + ' ' + restriction, 1500000), undefined)
  }
})

test('a restricted exposure range can challenge the primary result without replacing it', () => {
  const steps = [
    { labels: ['outcome', 'dose', 'age'], selection: { transforms: ['raw'], included: 200 } },
    { parent: 0, test: 'central', range: [1, 50] },
  ]
  const results = [
    { output: { series: [[0, 200, 0.5, 0.4, 0.6]] } },
    { output: { series: [[0, 196, -0.2, -0.6, 0.3]] } },
  ]
  const { rows, observations } = modelEvidence({ plan: { steps }, results }, 0)
  assert.equal(rows[0].key, 'adjusted')
  assert.equal(rows[1].label, 'Central exposure range')
  assert.equal(rows[1].exposure, true)
  assert.match(observations.at(-1), /crossed the null.*includes the null.*cannot diagnose bias/)
})

test('streaming questions respect existing routes, cohort order and explicit restrictions', () => {
  const sizes = [2e7, 2e7]
  const goal =
    'Does dose predict score across this table and this table after adjusting for age and baseline?'
  assert.deepEqual(streamingRoles(goal, sizes), ['score', 'dose', 'age', 'baseline'])
  assert.deepEqual(streamingRoles('Is score associated with dose in this table?', [2e7]), [
    'score',
    'dose',
  ])
  assert.deepEqual(
    streamingRoles('What is the correlation between dose and score in this table?', [2e7]),
    ['score', 'dose'],
  )
  assert.deepEqual(
    streamingRoles(
      'Compare the correlations between dose and score in this table and this table.',
      sizes,
    ),
    ['score', 'dose'],
  )
  assert.deepEqual(streamingRoles('Does dose predict score in this table in batches?', [50000]), [
    'score',
    'dose',
  ])
  const single = 'Does dose predict score after adjusting for age in this table?'
  assert.equal(streamingRoles(single, [2e7]), undefined)
  assert.deepEqual(streamingRoles(single, [2e7], true), ['score', 'dose', 'age'])
  for (const qualifier of [
    'Verify in R.',
    'Use a remote worker.',
    'Weighted regression.',
    'Only among women.',
  ]) {
    assert.equal(streamingRoles(goal + ' ' + qualifier, sizes), undefined)
  }
})

test('streamed endpoints require unambiguous roles and preserve other execution requests', () => {
  const sizes = [21e6]
  for (const [goal, kind, roles] of [
    ['Compare response rates by arm in this table', 'binary', ['response', 'arm']],
    [
      'Does arm predict binary outcome response after adjusting for age and baseline in this table?',
      'binary',
      ['response', 'arm', 'age', 'baseline'],
    ],
    [
      'Compare survival by arm using days and event in this table?',
      'survival',
      ['days', 'event', 'arm'],
    ],
    [
      'Plot Kaplan-Meier survival using days and status in this table.',
      'survival',
      ['days', 'status'],
    ],
    [
      'How does score change over week for each participant id across this table and this table?',
      'longitudinal',
      ['score', 'week', 'id'],
    ],
  ])
    assert.deepEqual(clinicalStream(goal, sizes), { kind, roles })
  for (const goal of [
    'Compare survival by arm',
    'Compare survival by arm using days and status. Use Cox regression.',
    'Compare score by arm',
    'Never compare response rates by arm',
    'Compute odds for every group',
  ]) {
    assert.equal(clinicalStream(goal, sizes), undefined)
  }
  assert.deepEqual(
    clinicalStream('Compare response rates by arm in this table in batches?', [5e4])?.roles,
    ['response', 'arm'],
  )
})
test('project outcomes, Cox and random intercepts are available without size or mode switches', () => {
  for (const [goal, kind, roles] of [
    [
      'Investigate all outcomes by arm adjusting for age across this table and this table and write a unified report.',
      'outcomes',
      ['arm', 'age'],
    ],
    ['Compare clinical endpoints in this table.', 'outcomes', ['arm']],
    [
      'How do outcomes differ by treatment after adjusting for age in this table?',
      'outcomes',
      ['treatment', 'age'],
    ],
    [
      'How does pain change over week by arm within participant id in this table?',
      'mixed',
      ['pain', 'week', 'id', 'arm'],
    ],
    ['Do outcomes vary between treatment arms in this table?', 'outcomes', ['arm']],
    [
      'Fit a Cox model for survival by arm using days and event adjusted for age and sex in this table.',
      'cox',
      ['days', 'event', 'arm', 'age', 'sex'],
    ],
    [
      'Compare survival by treatment using days and death adjusting for age',
      'cox',
      ['days', 'death', 'treatment', 'age'],
    ],
    [
      'Fit a mixed-effects model for score over week by participant id by arm adjusted for age',
      'mixed',
      ['score', 'week', 'id', 'arm', 'age'],
    ],
    [
      'Model score over week by participant id with a random intercept',
      'mixed',
      ['score', 'week', 'id'],
    ],
  ])
    assert.deepEqual(clinicalStream(goal, [1234]), { kind, roles })
  for (const goal of [
    'Compare all outcomes by arm without adjustment',
    'Compare survival by arm using time and event adjusting for age in women only',
    'Fit a mixed model for score over week by id with random slopes for women only',
    'Investigate all outcomes by arm pooling cohorts',
  ])
    assert.equal(clinicalStream(goal, [1234]), undefined)
})
test('researchers can ask about rates, curvature, missing visits and separate populations', () => {
  for (const [q, kind, roles] of [
    [
      'Do score trajectories differ by arm across this table and this table? Check for nonlinear trends and missing visits.',
      'trajectoryAuto',
      ['score', 'arm'],
    ],
    [
      'How does CRP change over time by treatment in this table?',
      'trajectoryAuto',
      ['crp', 'treatment'],
    ],
    [
      'Compare pain trajectories by arm adjusting for age in this table and validate it in this table.',
      'trajectoryAuto',
      ['pain', 'arm', 'age'],
    ],
    [
      'Fit a mixed model for score over week by id with random slopes',
      'trajectory',
      ['score', 'week', 'id'],
    ],
    [
      'Model score over month within patient subject_id by treatment with random slopes adjusting for age',
      'trajectory',
      ['score', 'month', 'subject_id', 'treatment', 'age'],
    ],
    [
      'Do score trajectories differ by arm across this table and this table? Try natural cubic splines, multiple imputation and participant-level cross-validation. Investigate why findings fail to generalize across cohorts.',
      'trajectoryAuto',
      ['score', 'arm'],
    ],
    [
      'Fit a spline for pain over month within id by arm and cross-validate by participant',
      'trajectory',
      ['pain', 'month', 'id', 'arm'],
    ],
    ['Explore nonlinear trajectories of weight in this table', 'trajectoryAuto', ['weight']],
    ['How do the treatment arms differ in pain over time?', 'trajectoryAuto', ['pain', 'arm']],
    [
      'Please plot how pain changes over time by treatment.',
      'trajectoryAuto',
      ['pain', 'treatment'],
    ],
  ])
    assert.deepEqual(clinicalStream(q, [2300, 2200]), { kind, roles }, q)
  assert.deepEqual(
    clinicalStream(
      'How does pain change over time? Impute missing outcomes and cross-validate by participant.',
      [1250],
    ),
    { kind: 'trajectoryAuto', roles: ['pain'] },
  )
  for (const q of [
    'How does CRP change over time with smoothing splines?',
    'Model pain over time with splines and explain why findings fail to generalize across cohorts',
    'Do score trajectories differ by arm in women only?',
    'Do score trajectories differ by arm? Validate in the second cohort.',
    'How does pain change over time by arm except after week 3?',
  ])
    assert.equal(clinicalStream(q, [2300]), undefined)
})

test('longitudinal correction uses a third file only for an independent check', () => {
  const files = [10, 20, 30]
  for (const q of [
    'Do score trajectories differ by arm across this table, this table and this table? Test the correction in the third cohort.',
    'How does score change over time by arm in this table and this table? Validate the corrected model on this table.',
    'Compare score trajectories by arm across this table, this table, and this table.',
  ])
    assert.deepEqual(
      clinicalStream(q, files),
      { kind: 'trajectoryAuto', roles: ['score', 'arm'] },
      q,
    )
  for (const q of [
    'Compare binary response by arm',
    'Compare score trajectories by arm with subgroup analysis',
    'Model score over time by arm and train on the last file',
  ])
    assert.equal(clinicalStream(q, files), undefined)
})
