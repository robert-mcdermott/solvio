import assert from 'node:assert/strict'
import test from 'node:test'
import { curveChecks, groupChecks } from '../src/robustFindings.ts'
import { runnerAlternativeRequest } from '../src/workflowPipeline.ts'

test('shared runner follow-ups separate original data from new data and discussion', () => {
  for (const question of [
    'Run alternative analyses through the shared runner.',
    'Generate and execute alternative R or Python analyses.',
    'Check which conclusions hold up',
    'Can you try other methods and revise the report?',
  ])
    assert.ok(runnerAlternativeRequest(question), question)
  for (const question of [
    'Compare alternative treatments',
    'Explain alternative analyses.',
    'Run alternative models in @me/second.csv',
    'Try other methods without sharing',
    'Do not run sensitivity checks.',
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
