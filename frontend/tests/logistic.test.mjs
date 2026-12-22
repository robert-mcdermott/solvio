import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { regressionForTable, regressionDraft, unsupportedRegression } from '../src/regressionPlan.ts'
import { logisticModel } from '../src/logisticModel.ts'
import { runRegression } from '../src/regression.ts'
import { regressionScript } from '../src/studyScript.ts'
import { makeRecord } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'
import { plotRequest } from '../src/chartRecall.ts'

const parse = (rows) => ({
  ...parseTable('response,arm,age\n' + rows.join('\n'), ','),
  sha256: 'a'.repeat(64),
  name: 'private.csv',
  delimiter: ',',
})
// 2 / 6 vs 4 / 6, plus one incomplete observation. First outcome is the event.
const rows = [
  'yes,A,33',
  'no,A,28',
  'no,A,35',
  'yes,A,24',
  'no,A,21',
  'no,A,40',
  'yes,B,23',
  'yes,B,34',
  'no,B,28',
  'yes,B,37',
  'yes,B,27',
  'no,B,29',
  'NA,A,56',
]
const table = parse(rows)
const cols = profile(table, 'common')
const plan = { outcome: 'c1', exposure: 'c2', event: 0, adjust: [] }

test('choose the family from the outcome, preserve direction and flag unsupported designs', () => {
  for (const q of [
    'Does arm predict response in my CSV?',
    'Predict response from arm in my CSV',
    'Estimate odds of response by arm in our cohort',
    'Fit a logistic regression of response on arm',
  ]) {
    assert.equal(suggestTool(q, [])?.id, 'plan_browser')
    assert.deepEqual(regressionDraft(q, cols), plan)
  }
  assert.deepEqual(regressionDraft('Is response associated with age adjusting for arm?', cols), {
    ...plan,
    exposure: 'c3',
    adjust: ['c2'],
  })
  assert.deepEqual(regressionDraft('Regress age on arm adjusting for response', cols), {
    outcome: 'c3',
    exposure: 'c2',
    adjust: ['c1'],
  })
  assert.ok(regressionForTable('Does response differ by arm?', cols))
  assert.ok(regressionForTable('Is response associated with age?', cols))
  assert.equal(regressionForTable('Is arm associated with age?', cols), false)
  assert.equal(regressionForTable('Compare age by arm', cols), false)
  assert.equal(regressionForTable('Compare response by arm with a box plot', cols), false)
  assert.equal(plotRequest('Show the adjusted odds ratio plot again'), 'regression')
  assert.ok(unsupportedRegression('conditional logistic regression'))
  assert.ok(unsupportedRegression('Fit a mixed logistic model'))
  assert.equal(suggestTool('Explain logistic regression', []), undefined)
})

test('exact 2x2 odds and Wald variance, aggregate storage, event reversal and deletion', async () => {
  const { figure, snapshot, report, pairs } = runRegression(table, plan)
  assert.deepEqual(figure.odds, { events: 6, eventIndex: 0 })
  assert.equal(figure.n, 12)
  assert.equal(pairs.length, 12)
  assert.match(snapshot.text, /sparse-data bias/)
  const term = figure.intervals[0]
  assert.ok(Math.abs(term.estimate - 4) < 1e-8)
  assert.ok(Math.abs(report.terms[0].se - Math.sqrt(1.5)) < 1e-8)
  assert.doesNotMatch(JSON.stringify(report), /"prob"|"pairs"|"cooks"|"leverage"|private.csv/)
  assert.doesNotMatch(regressionScript(plan), /private.csv|response|yes/)
  const settings = { kind: 'regression', plan }
  const run = await makeRecord({ settings, report, input: table.sha256 })
  const revised = await previewRevision(
    table,
    { ...snapshot, figure, run },
    proposeRevision('Reverse the event', settings),
  )
  const inverse = revised.snapshot.figure.intervals[0]
  assert.ok(Math.abs(inverse.estimate - 0.25) < 1e-9)
  assert.ok(Math.abs(inverse.upper * term.lower - 1) < 1e-8)
  assert.ok(report.deletion)
})

test('require explicit coding for unfamiliar outcomes and reject unstable models', () => {
  const data = parse(rows.map((r) => r.replace('yes', 'high').replace('no', 'usual')))
  const draft = regressionDraft('Odds of response by arm', profile(data, 'common'))
  assert.equal(draft.event, undefined)
  assert.throws(() => runRegression(data, draft), /which outcome level/)
  assert.equal(runRegression(data, { ...draft, event: 1 }).figure.outcome, 'response (usual vs high)')
  const y = [0, 0, 0, 1, 1, 1]
  assert.throws(() => logisticModel(y, [y]), /separat/)
  assert.throws(() => logisticModel(y, [[0, 0, 1, 1, 2, 2]]), /separat/)
  assert.throws(() => logisticModel(y, [y, y]), /collinearity/)
  assert.throws(() => logisticModel(y, [[1, 1, 1, 1, 1, 1]]), /constant/)
  assert.throws(() => logisticModel([0, 0, 0, 0, 0, 1], [y]), /Too few/)
  assert.throws(() => runRegression(table, { ...plan, outcome: 'c3' }), /two-level/)
})

test('odds questions keep the event as outcome even when both fields are binary', () => {
  for (const q of [
    'Does arm increase the odds of response after accounting for age?',
    'Does arm lower odds of response controlling for age?',
    'Does arm predict the odds of response after adjusting for age?',
    'Estimate the odds of response by arm adjusting for age',
  ]) {
    assert.deepEqual(regressionDraft(q, cols), { ...plan, adjust: ['c3'] }, q)
  }
})
