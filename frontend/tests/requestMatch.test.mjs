import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { calculateForChat } from '../src/chatCalculation.ts'
import { replayCalculation } from '../src/chatReplay.ts'
import { planCohorts } from '../src/cohortPlanning.ts'
import { planComputation, planningFields } from '../src/computationalPlan.ts'
import { parseTable } from '../src/dataset.ts'
import {
  cohortScope,
  uncovered,
  UncoveredRequest,
  uncoveredForPlanner,
} from '../src/requestMatch.ts'

const load = (text, mark = 'f') => ({
  ...parseTable(text, ','),
  delimiter: ',',
  name: 'private.csv',
  sha256: mark.repeat(64),
})
const example = (key) =>
  load(
    readFileSync(new URL('../../docs/examples/synthetic-' + key + '.csv', import.meta.url), 'utf8'),
  )
const rows = (n, fn) => Array.from({ length: n }, (_, i) => fn(i).join(',')).join('\n')
const trial = load(
  'participant,arm,age,sex,crp,dose\n' +
    rows(60, (i) => [
      'P' + i,
      i % 2 ? 'treatment' : 'placebo',
      25 + ((i * 7) % 41),
      i % 3 ? 'female' : 'male',
      (6 - (i % 2) + Math.sin(i * 1.7) + 0.02 * ((i * 7) % 41)).toFixed(3),
      ['low', 'mid', 'high'][(i * 5) % 3],
    ]),
)
const visits = load(
  'participant,week,score,arm\n' +
    Array.from({ length: 40 }, (_, i) =>
      [0, 4, 8]
        .map((w) =>
          ['P' + i, w, (50 + (i % 7) + w * (i % 2 ? 0.8 : 0.2) + Math.sin(i * w)).toFixed(2), i % 2 ? 'A' : 'B'].join(','),
        )
        .join('\n'),
    ).join('\n'),
)
const stopped = async (promise, ...parts) => {
  const error = await promise.then(
    (result) => assert.fail('Calculated ' + result?.chart.title),
    (e) => e,
  )
  assert.ok(error instanceof UncoveredRequest, String(error))
  assert.deepEqual(error.parts, parts)
  return error
}

test('an unsupported method, subset or transformation stops before a substitute runs', async () => {
  for (const [question, ...parts] of [
    ['Compare crp by arm using a Bayesian model', 'Bayesian'],
    ['Compare log crp by arm', 'log'],
    ['Compare crp by arm in smokers', 'smokers'],
    [
      'How many participants per arm do I need to detect a crp difference between arms with 90% power?',
      'many',
      'detect',
      '90% power',
    ],
    ['Is crp associated with age in the treatment arm?', 'treatment arm'],
    ['In smokers, does crp differ by arm after adjusting for age and sex?', 'smokers'],
    ['Does crp differ by arm assuming equal variances?', 'equal variances'],
    ["Compare crp by arm with Student's t-test", 'Student'],
    ['Is crp significantly associated with age?', 'significantly'],
    ['Is crp related to age in a linear model?', 'linear'],
    ['Does crp differ by arm? Give the 99% confidence interval.', '99%'],
  ]) {
    const error = await stopped(calculateForChat(trial, question), ...parts)
    assert.match(error.message, /Nothing was calculated/)
    assert.doesNotMatch(error.message, /private|P0\b/)
  }
  const { message } = await stopped(
    calculateForChat(trial, 'Compare crp by arm using a Bayesian model'),
    'Bayesian',
  )
  assert.match(message, /“Bayesian”.*Welch two-sample t-test of crp by arm/)
})

// Every route is checked in both word orders. A route may decline or stop, never answer.
test('no direct route answers a question with an unmatched qualifier', async () => {
  const extras = [
    'using a Bayesian model',
    'in smokers',
    'on the log scale',
    'for patients with diabetes',
    'with a Mann-Whitney test',
    'with a permutation test',
    'with 90% power',
    'using ranks',
    'using a quantile regression',
    'assuming equal variances',
    'with Bonferroni correction',
    'at week 12',
    'weighted by age',
    'using a random forest',
    'with an M-estimator',
    'as a noninferiority test',
    'using a GEE',
    'normalized to baseline',
    'per 1000 person-years',
  ]
  const lower = (s) => s[0].toLowerCase() + s.slice(1)
  for (const [table, base] of [
    [trial, 'Compare crp by arm'],
    [trial, 'Compare crp across low, mid and high dose'],
    [trial, 'Plot crp versus age'],
    [trial, 'Summarize crp'],
    [trial, 'Count sex'],
    [trial, 'Is crp associated with age'],
    [trial, 'Does crp differ by arm after adjusting for age and sex'],
    [trial, 'Regress crp on arm, adjusting for age and sex'],
    [trial, 'Investigate whether crp differs by arm and check outliers'],
    [visits, 'Fit a mixed model for score by week and arm'],
  ]) {
    assert.ok((await calculateForChat(table, base + '.'))?.run, base)
    for (const extra of extras)
      for (const question of [
        base + ' ' + extra + '.',
        extra[0].toUpperCase() + extra.slice(1) + ', ' + lower(base) + '.',
        base + '. Do this ' + extra + '.',
      ]) {
        const result = await calculateForChat(table, question).catch((e) => {
          if (!(e instanceof UncoveredRequest)) assert.doesNotMatch(String(e), /TypeError/)
        })
        assert.equal(result, undefined, question)
      }
  }
})

test('documented questions still run without another step', async () => {
  const crp = example('crp')
  const air = example('air-quality')
  for (const [table, question] of [
    [crp, 'Does CRP differ by treatment arm?'],
    [crp, 'Does CRP differ by treatment arm? Include a plot and a reproducible report.'],
    [crp, 'Is CRP associated with age?'],
    [crp, 'Regress CRP on treatment arm, adjusting for age and BMI.'],
    [crp, 'Using the same table, is age associated with BMI?'],
    [crp, 'Plot CRP versus age'],
    [air, 'Is ozone concentration associated with temperature?'],
    [air, 'Analyze my dataset and prepare a report.'],
    [trial, 'Is CRP lower in the treatment arm?'],
    [trial, 'Compare crp by arm'],
    [trial, 'Does crp differ by arm in my CSV? Include a plot and a reproducible report.'],
    [trial, 'Investigate whether crp differs by arm in my CSV. Check sensitivity and prepare a report.'],
    [trial, 'Explore crp by arm in my CSV. Are there any unexpected findings?'],
    [trial, 'How strongly is age associated with crp in our data?'],
    [trial, 'Does mean crp differ between the placebo and treatment arm? Give the p-value and 95% CI.'],
    [trial, 'Is there a statistically significant difference in crp by arm? Include the 95% confidence interval.'],
    [trial, "Please run a Welch's t-test of crp by arm and show me a box plot."],
    [trial, 'Does crp differ by arm after adjusting for age and sex? Report the coefficients with 95% CIs.'],
    [trial, 'Make a scatter plot of crp and age'],
    [trial, 'Compare crp across low, mid and high dose'],
    [visits, 'Fit a mixed model for score by week and arm.'],
    [visits, 'How did score change over time by week and arm? Check dropout and plot the trajectories.'],
  ]) {
    const result = await calculateForChat(table, question)
    assert.ok(result?.run, question)
    assert.equal(result.run.uncovered, undefined, question)
  }
})

test('an odds ratio cannot stand in for a requested risk difference', async () => {
  const table = load(
    'age,sex,relapse\n' +
      rows(90, (i) => [30 + ((i * 11) % 37), i % 2, (i * 7 + (i % 2) * 3) % 10 > 5 ? 1 : 0]),
  )
  const question = 'Estimate the odds of relapse by sex after adjusting for age.'
  assert.equal((await calculateForChat(table, question)).run.settings.plan.event, 1)
  await stopped(
    calculateForChat(table, 'Estimate the risk difference in relapse by sex after adjusting for age.'),
    'risk',
  )
})

test('naming some levels of a larger group cannot silently use every level', async () => {
  const error = await stopped(
    calculateForChat(trial, 'Compare crp between low and high dose'),
    'low',
    'high',
  )
  assert.match(error.message, /group summaries of crp by dose/)
})

test('a researcher can accept the closest analysis, which stays labelled and reproducible', async () => {
  const question = 'Compare crp by arm using a Bayesian model'
  const result = await calculateForChat(trial, question, undefined, undefined, [], ['Bayesian'])
  assert.equal(result.run.settings.method, 'welch')
  assert.deepEqual(result.run.uncovered, ['Bayesian'])
  assert.match(result.text, /^Not covered by this result · “Bayesian”\n/)
  await replayCalculation(trial, result)
  for (const change of [{ uncovered: undefined }, { uncovered: ['smokers'] }])
    await assert.rejects(
      replayCalculation(trial, { ...result, run: { ...result.run, ...change } }),
      /differs/,
    )
  // Approval covers the exact words shown, not a later edit of the question.
  await stopped(
    calculateForChat(trial, question + ' in smokers', undefined, undefined, [], ['Bayesian']),
    'Bayesian',
    'smokers',
  )
})

test('model planning names unmatched methods first and never replaces them unannounced', async () => {
  const question = 'Run a Mann-Whitney test of whether crp differs between arms'
  const groups = { method: 'groups', outcome: 'c5', exposure: 'c2', adjust: [] }
  assert.deepEqual(uncoveredForPlanner(question, trial, planningFields(trial)), ['Mann-Whitney'])
  let calls = 0
  const ask = async () => (calls++, groups)
  const error = await stopped(planComputation(trial, question, ask, () => {}), 'Mann-Whitney')
  assert.equal(calls, 1)
  const result = await planComputation(trial, question, ask, () => {}, {
    parts: error.parts,
    selection: error.selection,
  })
  // The reviewed selection is reused. A second call could choose something else.
  assert.equal(calls, 1)
  assert.deepEqual(result.run.uncovered, ['Mann-Whitney'])
  await replayCalculation(trial, result)
  for (const [q, part] of [
    ['Does crp differ between arms using a permutation test?', 'permutation'],
    ['Does crp differ between arms for patients with diabetes?', 'diabetes'],
    ['Choose the best test of whether crp differs between arms with Bonferroni correction', 'Bonferroni correction'],
  ])
    await stopped(planComputation(trial, q, async () => groups, () => {}), part)
  await stopped(
    planComputation(
      trial,
      'Does crp differ by arm after adjusting for age? Use robust regression.',
      async () => ({ method: 'linear', outcome: 'c5', exposure: 'c2', adjust: ['c3'] }),
      () => {},
    ),
    'robust',
  )
  const plain = await planComputation(
    trial,
    'Choose an appropriate analysis to see whether crp differs between arms.',
    async () => groups,
    () => {},
  )
  assert.equal(plain.run.uncovered, undefined)
})

test('two-cohort plans apply the same check before comparing files', async () => {
  const cohort = (mark, shift) =>
    load(
      'participant_id,score,dose\n' +
        rows(40, (i) => [mark + i, 3 * i + ((i * 5) % 9) + shift, i]),
      mark,
    )
  const [a, b] = [cohort('a', 0), cohort('b', 4)]
  const pins = ['a', 'b'].map((id) => ({ id, number: 1, format: 'csv' }))
  const ask = async () => ({ method: 'curve', outcome: 'c2', exposure: 'c3', adjust: [] })
  const question = 'Investigate whether score tracks dose across this table and this table.'
  assert.equal((await planCohorts(a, b, pins, question, false, ask)).result.run.uncovered, undefined)
  const wanted = question + ' Use a Bayesian model.'
  const error = await stopped(planCohorts(a, b, pins, wanted, false, ask), 'Bayesian')
  const { result } = await planCohorts(a, b, pins, wanted, false, ask, false, {
    parts: error.parts,
    selection: error.selection,
  })
  assert.deepEqual(result.run.uncovered, ['Bayesian'])
  await replayCalculation(a, result, b)
})

test('documented two-cohort wording is recognized', () => {
  const table = load(
    'walking distance,group,score,dose,ozone,temperature,sunlight,loss,rating,diabetes,BMI,age\n' +
      rows(4, (i) => [i, i % 2 ? 'x' : 'y', i, i, i, i, i, i % 2, i, i % 2, i, i]),
  )
  const ids = (...names) => names.map((n) => 'c' + (table.columns.indexOf(n) + 1))
  for (const [question, columns] of [
    ['Investigate whether walking distance differs by group across this table and this table. Write one report.', ids('walking distance', 'group')],
    ['Does score track dose consistently across this table and this table?', ids('score', 'dose')],
    ['Across this table and this table, does ozone track temperature after adjusting for sunlight? Check missing data and explain differences.', ids('ozone', 'temperature', 'sunlight')],
    ['Across this table and this table, are the odds of loss associated with rating? Investigate potential confounders.', ids('loss', 'rating')],
    ['Across this table and this table, do the odds of diabetes vary with BMI after adjusting for age? Check for curvature and interactions. Verify with R.', ids('diabetes', 'BMI', 'age')],
  ]) {
    assert.deepEqual(uncovered(question, table, cohortScope(table, columns, '')), [], question)
    assert.deepEqual(
      uncovered(question + ' Only in smokers.', table, cohortScope(table, columns, '')),
      ['Only', 'smokers'],
    )
  }
})

test('how the data may be handled is not an unmet part of the question', () => {
  const crp = example('crp')
  const scope = { label: '', words: 'differs?', columns: [], groups: [] }
  const left = (q) => uncovered(q, crp, scope)
  for (const q of [
    'Does it differ in our confidential data?',
    'Does it differ in this unpublished dataset?',
    'This is confidential. Does it differ?',
    'Our data is de-identified. Does it differ?',
  ])
    assert.deepEqual(left(q), [], q)
  // Here the word is part of the science, so it still has to be covered.
  assert.deepEqual(left('Does it differ in sensitive lines?'), ['sensitive lines'])
})
