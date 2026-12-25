import assert from 'node:assert/strict'
import test from 'node:test'
import { curveChecks, groupChecks } from '../src/robustFindings.ts'
import { revision } from '../src/followupFindings.ts'
import { runnerAlternativeRequest } from '../src/workflowPipeline.ts'

test('shared runner follow-ups separate original data from new data and discussion', () => {
  for (const question of [
    'Run alternative analyses through the shared runner.',
    'Generate and execute alternative R or Python analyses.',
    'Check which conclusions hold up',
    'Follow up on surprising results and revise the report.',
    'Investigate unexpected findings and update the report.',
    'Can you try other methods and revise the report?',
  ])
    assert.ok(runnerAlternativeRequest(question), question)
  for (const question of [
    'Compare alternative treatments',
    'Explain alternative analyses.',
    'Run alternative models in @me/second.csv',
    'Try other methods without sharing',
    'Do not run sensitivity checks.',
    'Explain unexpected findings without running more analyses.',
    'Run alternative analyses using a new cohort',
  ])
    assert.ok(!runnerAlternativeRequest(question), question)
})

test('revised group interpretation checks reversals, uncertainty and insufficient coverage', () => {
  const output = { series: [[50], [50]], metrics: [[2]], checks: [4, 1, 3, 6, 4, 2, 1, 1, 2, 2] }
  const [v] = groupChecks(output)
  assert.equal(v.trimmed, 2)
  assert.deepEqual(v.bounds, [1, 5])
  assert.match(v.verdict, /holds/)
  assert.match(groupChecks(output, { metrics: [[-2]] })[0].verdict, /reverses/)
  output.checks[2] = 2
  assert.match(groupChecks(output)[0].verdict, /uncertain/)
  output.series[0][0] = 3
  output.checks[1] = 0
  assert.equal(groupChecks(output)[0].trimmed, undefined)
  assert.equal(groupChecks(output)[0].bounds, undefined)
})

test('rank results challenge a single trend and flag unsupported local checks', () => {
  const row = { metrics: [[0, 0, 0, 2]], checks: [13, 1, 0, 0, 7, 1, -1, 6, 1, 1] }
  assert.match(curveChecks(row).verdict, /reverse/)
  row.checks = [13, 1, 0.3, 0, 8, 1, 0.1, 5, 0, 0]
  assert.match(curveChecks(row).verdict, /unresolved/)
  row.checks = [13, 1, -0.3]
  assert.match(curveChecks(row).verdict, /depends/)
})

test('the report waits for both ranges, flags local contradictions and preserves the global slope', () => {
  const result = (slope, rho) => ({
    output: { n: 20, metrics: [[0, 0, 0, slope]], checks: [20, 1, rho] },
  })
  const finding = { status: 'planned', pivot: 10, reasons: ['omission'] }
  const run = {
    plan: {
      steps: [
        { labels: ['size', 'age'] },
        { parent: 0 },
        { parent: 0, follow: 'lower' },
        { parent: 0, follow: 'upper' },
      ],
    },
    results: [{ ...result(3, 0.2), finding }, result(-1, -0.3), result(2, 0.8)],
  }
  assert.ok(revision(run, 0).pending)
  assert.equal(revision(run, 0).verdict, undefined)
  run.results.push(result(1, -0.4))
  assert.match(revision(run, 0).reason, /Overall slope 3/)
  assert.match(revision(run, 0).verdict, /other way in the upper range/)
  run.results[3] = result(-2, -0.4)
  assert.match(revision(run, 0).verdict, /local slopes reverse/)
  assert.equal(revision(run, 2), undefined)
})

test('ordering is derived from the rank job, never the omitted observation fit', () => {
  const run = {
    plan: {
      steps: [
        { labels: ['score', 'arm'], levels: ['A', 'B'] },
        { parent: 0 },
        { parent: 0, follow: 'ranks' },
      ],
    },
    results: [
      {
        finding: { status: 'planned', reasons: ['median'], pair: [0, 1], contrast: 0 },
        output: { metrics: [[1]] },
      },
      { output: { n: 19, metrics: [[-2]] } },
      { output: { n: 20, metrics: [[-6]] } },
    ],
  }
  assert.match(revision(run, 0).verdict, /20%.*opposite directions/)
  run.results[0].finding.status = 'sparse'
  assert.match(revision(run, 0).verdict, /remains open/)
})

import { experimentGoal, experimentEffects, iterativeRequest, evidence, competingPredictions } from '../src/experiment.ts'
import { librarySteps } from '../src/libraryWorkflow.ts'

test('a model experiment requires an execution request in a supported workflow', () => {
  const q = 'Choose and run additional analyses in R and Python and revise the report.'
  assert.equal(experimentGoal(q), '')
  assert.ok(runnerAlternativeRequest(q))
  const direct = 'Investigate sepal length in this table. ' + q
  assert.equal(experimentGoal(direct), 'Investigate sepal length in this table')
  assert.ok(librarySteps(direct).investigate)
  assert.ok(librarySteps(direct.replace('table.', 'table')).investigate)
  for (const skipped of [
    'Explain how to choose and run additional analyses',
    'Do not choose and run further experiments',
    'Choose and run additional analyses without a model',
    'Run alternative analyses',
    'Propose additional analyses.',
  ])
    assert.equal(experimentGoal(skipped), undefined)
})

test('revised directions use primary estimates and withhold unfinished fits', () => {
  const run = {
    plan: {
      steps: [
        {},
        {},
        { parent: 0, experiment: true, selection: { method: 'groups' }, levels: ['A', 'B', 'C'] },
      ],
    },
    results: [
      { output: { metrics: [[0.67], [0.018], [-0.652]] } },
      { output: { metrics: [[-1]] } },
    ],
  }
  assert.deepEqual(experimentEffects(run, 2), [])
  run.results.push({ output: { metrics: [[-0.94], [0], [-0.7]] } })
  assert.deepEqual(
    experimentEffects(run, 2).map((v) => v.verdict),
    ['Direction reverses', 'At least one estimate is near zero', 'Direction retained'],
  )
})

test('researchers can request successive experiments directly or after exploration', () => {
  const follow = 'Test competing explanations and revise the report.'
  const q = 'Investigate volume in this table. ' + follow
  assert.equal(experimentGoal(q), 'Investigate volume in this table')
  assert.ok(librarySteps(q).alternatives)
  assert.ok(iterativeRequest(q))
  assert.ok(iterativeRequest(follow))
  assert.ok(runnerAlternativeRequest(follow))
  assert.ok(iterativeRequest('Formulate and test competing hypotheses for these results.'))
  for (const text of [
    'Never test competing explanations',
    'Do not test competing hypotheses',
    'Please test competing hypotheses without the cloud',
    'Explain how to test competing hypotheses',
    'Choose and run additional analyses',
  ]) assert.equal(iterativeRequest(text), false)
})

test('the same runner path can support different conclusions for individual contrasts', () => {
  const primary = { labels:['Response','Group'], selection: { method: 'groups' }, levels: ['A','B','C'] }
  const run = {
    plan: { steps: [primary,...['cap','lower_cap','upper_cap'].map((follow,k)=>({
      ...primary, parent:0, experiment:true, round:k+1, follow,
    }))] },
    results: [[1,2,-1],[-1,-2,-1],[1,2,-1],[-1,2,0]].map(row=>({ output:{ metrics:row.map(x=>[x]) } })),
  }
  run.results[0].finding = { pair:[0,1] }
  assert.match(competingPredictions(run,0), /Response.*A and B/)
  const [a,b,c] = evidence(run,0).findings
  assert.match(a.conclusion, /only the high outcomes reversed/)
  assert.match(b.conclusion, /both ends/)
  assert.match(c.conclusion, /unresolved/)
  run.results.pop()
  assert.match(evidence(run,0).findings[0].conclusion, /1 of 2.*Limit extreme outcomes/)
})
