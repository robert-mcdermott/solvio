import { mixEffect } from '../src/generalization.ts'
import test from 'node:test'
import assert from 'node:assert/strict'
import { runRegression } from '../src/regression.ts'
import { chooseCorrection } from '../src/transport.ts'
import { makeRecord, reproduce } from '../src/chatReplay.ts'
import { previewRevision, proposeRevision } from '../src/chatRevisions.ts'
import { suggestTool } from '../src/toolSuggestions.ts'

const plan = {
  outcome: 'c1',
  exposure: 'c2',
  adjust: ['c3'],
  investigation: true,
  patterns: 'both',
  refine: true,
}
function cohort(key, slope, offset, n = 120) {
  const rows = Array.from({ length: n }, (_, i) => {
    const x = (i % 15) - 7
    const sex = i % 2
    const y = offset + slope * (x * x + 7 * x * sex + 3 * sex) + Math.sin(5 * i + key.charCodeAt(0))
    return [y.toFixed(7), String(x), sex ? 'one' : 'two', key + i]
  })
  return {
    name: 'private.csv',
    columns: ['score', 'dose', 'site', 'participant_id'],
    rows,
    delimiter: ',',
    sha256: key.repeat(64),
  }
}
const a = cohort('a', 1, 0)
const b = cohort('b', 2, 12)
const c = cohort('c', 2, 12)
const settings = {
  ...plan,
  predictive: true,
  strategies: true,
  external: b.sha256,
  transport: c.sha256,
}
const run = (third = c, second = b) => runRegression(a, settings, second, third)
test('third-cohort outcomes cannot influence the frozen correction or predictions', () => {
  const good = run(),
    bad = run(cohort('c', 1, 0))
  const t = good.figure.transport,
    other = bad.figure.transport
  assert.deepEqual(t.correction, other.correction)
  assert.equal(t.predicted, other.predicted)
  assert.equal(t.correction.method, 'scaled')
  assert.ok(Math.abs(t.correction.slope - 2) < 0.02)
  assert.ok(t.score < 1 && t.gain > t.margin)
  assert.ok(other.gain < -other.margin)
  assert.match(good.snapshot.text, /reduced prediction error/)
  assert.match(bad.snapshot.text, /increased prediction error/)
  assert.equal(t.test.n, 120)
  assert.equal(t.correction.comparison.wins, 5)
  assert.doesNotMatch(JSON.stringify(good.figure), /participant_id|private.csv|"values"|"main"/)
})
test('small calibration cohorts use offset only. A weak result stays inconclusive', () => {
  const result = run(cohort('c', 1, 0), cohort('b', 1, 0, 25))
  const t = result.figure.transport
  assert.equal(t.correction.method, 'offset')
  assert.equal(t.correction.comparison, undefined)
  assert.match(result.snapshot.text, /did not establish/)
  assert.throws(() => run(cohort('c', 1, 0, 19)), /20 complete/)
})
test('all three pairs are checked for participant overlap and copied records', () => {
  for (const id of ['a0', 'b0']) {
    const d = cohort('c', 1, 20)
    d.rows[7][3] = id
    assert.throws(() => run(d), /Overlapping identifiers/)
  }
  const d = cohort('c', 1, 20)
  d.rows = b.rows.map((r, i) => [...r.slice(0, 3), 'c' + i]).reverse()
  assert.throws(() => run(d), /match training observations/)
  assert.throws(
    () => runRegression(a, { ...settings, transport: b.sha256 }, b, b),
    /untouched third/,
  )
  assert.throws(() => runRegression(a, settings, b), /third cohort/)
})
test('logistic recalibration solves the intercept score and never inverts rankings', () => {
  const p = Array.from({ length: 150 }, (_, i) => 0.2 + (0.6 * (i % 31)) / 30)
  const y = p.map((v, i) => Number(((i * 17) % 43) / 43 > v))
  const result = chooseCorrection(p, y, true)
  assert.equal(result.method, 'offset')
  const updated = p.map((v) => 1 / (1 + (Math.exp(-result.intercept) * (1 - v)) / v))
  const sum = (x) => x.reduce((a, b) => a + b, 0)
  assert.ok(Math.abs(sum(updated) - sum(y)) < 1e-8)
})
test('replay requires the original three fingerprints and checks external and corrected results', async () => {
  const prior = { kind: 'regression', plan: { ...plan, external: b.sha256 } }
  const { figure, report, snapshot } = runRegression(a, prior.plan, b)
  const saved = {
    ...snapshot,
    figure,
    run: await makeRecord({ settings: prior, input: a.sha256, report }),
  }
  const proposal = proposeRevision(
    'Recalibrate on the second cohort and evaluate on a third cohort',
    prior,
  )
  assert.equal(proposal.transport, true)
  const result = (await previewRevision(a, saved, proposal, b, c)).snapshot
  assert.deepEqual(result.figure, runRegression(a, {...settings, selectFill:true}, b, c).figure)
  assert.equal(saved.run.settings.plan.transport, undefined)
  await reproduce(a, result, b, c)
  await assert.rejects(reproduce(a, result, c, b), /third cohort/)
  result.figure.transport.correction.slope += 1
  await assert.rejects(reproduce(a, result, b, c), /differs/)
  assert.ok(proposeRevision('Recalibrate on another cohort', result.run.settings).error)
  assert.equal(proposeRevision('Explain model recalibration', prior), undefined)
  assert.match(
    suggestTool('Investigate model transportability across three cohorts', []).name,
    /three cohorts/,
  )
})

test('a positive log-odds slope must win on held-out calibration rows', () => {
  const predictions = [],
    y = []
  for (const p of [0.2, 0.5, 0.8]) {
    // Squaring the odds gives event rates 1/17, 1/2 and 16/17.
    for (let i = 0; i < 340; i++) {
      predictions.push(p)
      y.push(Number(i < (p === 0.2 ? 20 : p === 0.5 ? 170 : 320)))
    }
  }
  const c = chooseCorrection(predictions, y, true)
  assert.equal(c.method, 'scaled')
  assert.ok(c.comparison.wins >= 4)
  assert.ok(Math.abs(c.slope - 2) < 1e-7)
  assert.ok(Math.abs(c.intercept) < 1e-7)
})

test('interpretation questions and invalid test data do not silently trigger another fit', () => {
  assert.equal(
    proposeRevision('Why did recalibration help?', { kind: 'regression', plan: settings }),
    undefined,
  )
  const bad = cohort('c', 1, 2)
  bad.columns[0] = 'other'
  assert.throws(() => run(bad), /Test table needs/)
  assert.throws(() => run(c, cohort('b', 1, 1, 10)), /Calibration needs/)
})

test('future observations can overturn the calibration result but never choose the specification', () => {
  const compare = (test) => runRegression(a, { ...settings, refine: undefined }, b, test)
  const good = compare(c)
  const changed = structuredClone(c)
  for (const [i, row] of changed.rows.entries()) row[0] = String(+row[1] * 3 + (i % 3))
  const bad = compare(changed)
  const first = good.figure.transport.strategies,
    later = bad.figure.transport.strategies
  assert.deepEqual(first.candidates, later.candidates)
  assert.equal(first.alternative.model, later.alternative.model)
  assert.equal(first.predictor, later.predictor)
  assert.notEqual(first.alternative.gain, later.alternative.gain)
  assert.equal(
    first.alternative.model,
    first.candidates.reduce((a, b) => (a.score < b.score ? a : b)).model,
  )
  assert.equal(
    runRegression(a, { ...settings, predictive: undefined, strategies: undefined }, b, c).figure
      .transport.strategies,
    undefined,
  )
  assert.doesNotMatch(JSON.stringify(good.figure), /challenger|alternativeLoss|private.csv/)
})

test('missing predictors are evaluated only on separate rows with observed outcomes', () => {
  const rows = structuredClone(c.rows)
  for (let i = 0; i < 30; i++) rows[i][1] = 'NA'
  for (let i = 0; i < 7; i++) rows[i][0] = ''
  const output = run({ ...c, rows })
  const t = output.figure.transport
  assert.equal(t.test.n, 90)
  assert.equal(t.strategies.missing.n, 23)
  // Training dose has the same mean and median.
  assert.equal(t.strategies.missing.scores.gain, 0)
  assert.match(output.snapshot.text, /No clear difference/)
  for (let i = 7; i < 11; i++) rows[i][0] = 'NA'
  const smaller = run({ ...c, rows }).figure.transport.strategies.missing
  assert.deepEqual(smaller, { n: 19 })
  const reordered = { ...c, rows: rows.map((r) => r.toReversed()), columns: c.columns.toReversed() }
  assert.deepEqual(run(reordered).figure.transport.strategies.missing, smaller)
})

test('three-cohort comparisons route from a direct goal and from saved studies', () => {
  const question = 'Compare alternative models and missing-data strategies to check generalization.'
  assert.match(suggestTool(question, []).name, /independent data/)
  assert.equal(proposeRevision(question, { kind: 'regression', plan }).transport, true)
  assert.equal(
    proposeRevision('Explain the alternative models tested on independent data.', {
      kind: 'regression',
      plan: settings,
    }),
    undefined,
  )
})

test('the population mix and within-group components reconstruct the original MSE change', () => {
  const third = structuredClone(c)
  // Move the predictor distribution while retaining support in both strata.
  third.rows.forEach((r, i) => {
    if (i % 4 === 0) r[1] = '6'
  })
  const { figure } = run(third)
  const data = figure.transport.strategies
  const { mix, within } = mixEffect(data.population)
  assert.ok(Math.abs(mix) > 1e-7)
  assert.ok(
    Math.abs(mix + within - (figure.transport.test.score ** 2 - figure.external.score ** 2)) < 1e-9,
  )
  third.rows.forEach((r) => {
    r[1] = '6'
  })
  assert.equal(run(third).figure.transport.strategies.population, undefined)
})

import { ridge, imputePredictions } from '../src/predictionChecks.ts'
import { strategyGoal, unsupportedRegression } from '../src/regressionPlan.ts'

test('ridge slopes shrink on the training scale without penalizing the intercept', () => {
  const x = [1, 1, 5, 5],
    y = [3, 3, 11, 11]
  const fit = ridge([y, x], false, 1)
  assert.deepEqual(fit([[1, 3, 5]]), [5, 7, 9])
  assert.deepEqual(fit([[5]]), [9])
  const predict = ridge([[0, 0, 1, 1], x], true, 0.1)
  const [a, b] = predict([[1, 5]])
  assert.ok(a > 0 && b < 1 && Math.abs(a + b - 1) < 1e-10)
  assert.ok(Math.abs(1 - b - 0.1 * Math.log(b / (1 - b))) < 1e-9)
})

test('imputation jointly draws matching training values and withholds the entire sparse comparison', () => {
  const x = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
  const v = x.map((_, i) => i)
  const train = [x, v, v.map((i) => 2 * i)]
  const check = () =>
    imputePredictions(
      train,
      [0.5, 4, 8],
      [
        [1, null, null],
        [0, null, null],
      ],
      ([col, a, b]) => {
        assert.deepEqual(col, [1, 0])
        assert.ok(a[0] >= 5 && a[1] < 5)
        assert.deepEqual(
          b,
          a.map((v) => 2 * v),
        )
        return a
      },
    )
  const pooled = check()
  assert.deepEqual(pooled, check())
  assert.equal(
    imputePredictions(
      train.map((c) => c.slice(1)),
      [0.5, 4, 8],
      [
        [1, null, null],
        [0, null, null],
      ],
      () => assert.fail(),
    ),
    undefined,
  )
})

test('ridge and multiple imputation requests are separate from explanations and unsupported methods', () => {
  for (const q of [
    'Test ridge regression on my dataset',
    'Compare multiple imputation on independent data',
  ]) {
    assert.equal(strategyGoal(q), true)
    assert.equal(unsupportedRegression(q, 'both', true), '')
  }
  assert.equal(strategyGoal('Explain how to use ridge regression'), false)
  assert.equal(strategyGoal('Compare ridge and lasso'), false)
  assert.ok(unsupportedRegression('Compare multiple imputation by chained equations', 'both', true))
  const legacy = runRegression(a, { ...settings, predictive: undefined }, b, c)
  assert.equal(legacy.figure.transport.strategies.ridge, undefined)
  assert.doesNotMatch(legacy.snapshot.text, /Ridge|Multiple imputation/)
})

test('incomplete calibration rows select the filling method independently of test outcomes', () => {
  function gaps(data, count) {
    const rows = structuredClone(data.rows)
    for (let i = 0; i < count; i++) rows[i][1] = 'NA'
    return { ...data, rows }
  }
  const score = (cal, test) =>
    runRegression(a, { ...settings, selectFill: true }, cal, test).figure.transport.strategies
  const cal = gaps(b, 35),
    test = gaps(c, 30)
  const first = score(cal, test)
  const changed = gaps(c, 30)
  for (let i = 0; i < 30; i++) changed.rows[i][0] = String(10 + i)
  const later = score(cal, changed)
  assert.deepEqual(later.selection.methods, first.selection.methods)
  assert.equal(first.selection.selected, later.selection.selected)
  assert.equal(first.selection.n, 35)
  assert.ok(first.selection.methods.length === 3)
  assert.notEqual(first.selection.test.gain, later.selection.test.gain)
  assert.equal(score(gaps(b, 6), test).selection.selected, undefined)
  const sparse = score(cal, gaps(c, 10))
  assert.equal(sparse.selection.selected, first.selection.selected)
  assert.equal(sparse.selection.test, undefined)
  assert.ok(!runRegression(a, settings, cal, test).figure.transport.strategies.selection)
})
