import test from 'node:test'
import assert from 'node:assert/strict'
import { chooseMissingMethod, poolTerm } from '../src/pooledRegression.ts'
import { runRegression } from '../src/regression.ts'
import {
  outcomeFollowup,
  predictionFollowup,
  regressionInput,
  autoMissingGoal,
  poolingGoal,
  unmatchedTerms,
  strategyGoal,
  intervalFollowup,
  unsupportedRegression,
} from '../src/regressionPlan.ts'
import { makeRecord, replayCalculation } from '../src/chatReplay.ts'
import { proposeRevision } from '../src/chatRevisions.ts'
import { suggestTool } from '../src/toolSuggestions.ts'

const plan = { outcome: 'c1', exposure: 'c2', adjust: ['c3'], pool: true }
function table() {
  return {
    sha256: 'f'.repeat(64),
    name: 'local.csv',
    delimiter: ',',
    columns: ['response', 'dose', 'baseline'],
    rows: Array.from({ length: 80 }, (_, i) => [
      i === 79 ? 'NA' : ((i % 9) + Math.sin(i)).toFixed(5),
      i % 5 === 0 ? '' : ((i % 11) + Math.sin(i)).toFixed(5),
      String(i % 13),
    ]),
  }
}

test('pooled variance includes simulation uncertainty and small sample correction', () => {
  const fit = poolTerm([1, 2, 3], [1, 2, 3], 30, false)
  assert.equal(fit.estimate, 2)
  assert.equal(fit.between, 1)
  assert.equal(fit.within, 2)
  const fraction = 0.4
  assert.ok(Math.abs(1 / fit.df - (fraction ** 2 / 2 + 33 / (30 * 31 * 0.6))) < 1e-10)
  assert.throws(() => poolTerm([0, Math.log(4)], [0.05, 0.02], 100, true), /Too little/)
  const odds = poolTerm([0, Math.log(4), Math.log(2)], [1, 1, 1], 100, true)
  assert.ok(Math.abs(odds.estimate - 2) < 1e-12)
  assert.ok(Math.abs(odds.lower * odds.upper - 4) < 1e-10)
})

test('replay keeps pooled inference deterministic and private', async () => {
  const t = table()
  const { report, snapshot, figure, pairs } = runRegression(t, plan)
  assert.deepEqual(pairs, [])
  assert.equal(figure.n, 79)
  assert.equal(figure.pool.complete, 63)
  assert.equal(figure.pool.terms[0].missing, 16)
  assert.ok(figure.pool.terms[0].between > 0)
  assert.doesNotMatch(JSON.stringify(report), /local.csv|residuals|fittedValues/)
  const run = await makeRecord({ settings: { kind: 'regression', plan }, input: t.sha256, report })
  await replayCalculation(t, { ...snapshot, figure, run })
  const changed = table()
  changed.rows[79][1] = '100000'
  assert.deepEqual(runRegression(changed, plan).figure, figure)
  figure.pool.terms[0].between = 0
  await assert.rejects(replayCalculation(t, { ...snapshot, figure, run }), /differs/)
})

test('pooling refuses unsupported designs and crossed gaps before reporting an estimate', () => {
  const t = table()
  t.rows[1][2] = 'NA'
  assert.throws(() => runRegression(t, plan), /nested/)
  const b = table()
  b.rows.forEach((row, i) => {
    row[1] = i % 5 === 0 ? 'NA' : String(i % 2)
  })
  assert.throws(() => runRegression(b, plan), /binary predictors/)
  const full = table()
  full.rows = full.rows.filter((row) => row[1])
  assert.throws(() => runRegression(full, plan), /No missing/)
  assert.throws(() => runRegression(t, { ...plan, external: t.sha256 }, t), /separate/)
})

test('one-table inference, held-out predictions and explanation questions route separately', () => {
  const request = 'Regress response on dose adjusting for baseline. Use multiple imputation.'
  assert.ok(poolingGoal(request))
  assert.match(suggestTool(request, []).name, /pool regression/)
  assert.equal(strategyGoal(request), false)
  assert.equal(poolingGoal('Explain how to use multiple imputation'), false)
  assert.equal(poolingGoal('Compare multiple imputation on an independent cohort'), false)
  assert.ok(poolingGoal('Fit logistic regression with multiple imputations'))
  for (const target of ['held-out rows', 'a separate dataset', 'another cohort']) {
    const predict = 'Use multiple imputation and test on ' + target
    assert.equal(poolingGoal(predict), false)
    assert.equal(strategyGoal(predict), true)
  }
  assert.ok(unsupportedRegression(request + ' Use chained equations.'))
  assert.ok(intervalFollowup('Interpret the pooled results.'))
  assert.equal(intervalFollowup('Search papers with similar odds ratios'), false)
})

test('a conversational refit preserves variable roles without touching held-out cohorts', () => {
  const settings = {
    kind: 'regression',
    plan: { outcome: 'c1', exposure: 'c2', adjust: ['c3'], event: 0 },
  }
  assert.deepEqual(proposeRevision('Refit it with multiple imputation.', settings).settings.plan, {
    ...settings.plan,
    pool: true,
  })
  assert.match(
    proposeRevision('Use multiple imputation', {
      ...settings,
      plan: { ...settings.plan, external: 'abc' },
    }).error,
    /single additive/,
  )
  assert.equal(unmatchedTerms('Adjust for age with multiple imputation', ['age']), '')
  assert.match(
    unmatchedTerms('Adjust for age and weight with multiple imputation', ['age']),
    /weight/,
  )
})

test('automatic selection depends on actual missingness and keeps external tests separate', () => {
  const q = 'Regress response on dose adjusting for baseline. Handle missing data.'
  assert.ok(autoMissingGoal(q) && poolingGoal(q))
  assert.match(suggestTool(q, []).name, /missing-data strategy/)
  const t = table()
  const choose = () => chooseMissingMethod(t, regressionInput(t, plan))
  assert.ok(choose().pool)
  t.rows[1][2] = 'NA'
  assert.equal(choose().pool, undefined)
  assert.match(choose().reason, /nested/)
  assert.ok(!poolingGoal(q + ' Test on a separate dataset.'))
  assert.ok(predictionFollowup('Which missing-data strategy was selected?'))
  assert.ok(outcomeFollowup('What was the cumulative incidence at 12 months?', true))
  assert.ok(outcomeFollowup('How many returned after missing a visit?', false))
  assert.ok(outcomeFollowup('How did survival differ on day 2?', true))
  assert.ok(!outcomeFollowup('Which studies support this?', true))
  assert.ok(!outcomeFollowup('Search papers on survival', true))
})
