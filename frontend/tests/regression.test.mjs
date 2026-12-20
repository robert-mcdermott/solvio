import test from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { profile } from '../src/descriptive.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import {
  regressionDraft,
  regressionFields,
  regressionRequest,
  unsupportedRegression,
} from '../src/regressionPlan.ts'
import { runRegression } from '../src/regression.ts'
import { linearModel } from '../src/linearModel.ts'
import { regressionScript } from '../src/studyScript.ts'
import { makeRecord } from '../src/chatReplay.ts'
import { proposeRevision, previewRevision } from '../src/chatRevisions.ts'

const csv = [
  'participant_id,birth_weight,arm,age,weight',
  ...Array.from({ length: 25 }, (_, i) =>
    [
      'secret-' + i,
      ((i % 7) + 0.3 * i + ((i * i) % 5)).toFixed(1),
      i % 2 ? 'B' : 'A',
      i === 9 ? 'NA' : 20 + i,
      50 + ((i * 7) % 19),
    ].join(','),
  ),
].join('\n')
const parse = (s) => ({
  ...parseTable(s, ','),
  sha256: 'f'.repeat(64),
  name: 'private.csv',
  delimiter: ',',
})
const table = parse(csv)
const cols = profile(table, 'common')
const plan = { outcome: 'c2', exposure: 'c3', adjust: ['c4', 'c5'] }

test('match roles in natural language without matching a shorter overlapping field', () => {
  const q = 'Regress birth weight on arm in our CSV, adjusting for age and weight.'
  assert.equal(suggestTool(q, []).id, 'plan_browser')
  assert.deepEqual(regressionDraft(q, cols), plan)
  assert.deepEqual(
    regressionDraft('Does arm predict birth weight controlling for age and weight?', cols),
    plan,
  )
  assert.equal(regressionDraft('Adjust for age', cols).outcome, '')
  assert.equal(
    regressionFields(cols).some((c) => c.index === 0),
    false,
  )
  assert.equal(unsupportedRegression('Make an interactive plot of the adjusted coefficients'), '')
  assert.equal(regressionRequest('Regress age on weight and plot a line'), false)
  assert.equal(regressionRequest('Search PubMed for multivariable regression'), false)
  assert.equal(suggestTool('Explain multivariable regression in my data', []), undefined)
  for (const term of [
    'multinomial',
    'mixed effects',
    'age > 40',
    'only women',
    'interactions',
    'clustered',
    'paired',
  ]) {
    assert.ok(unsupportedRegression('Model weight adjusting for age with ' + term))
  }
})

test('adjustment, robust intervals and influence use the same complete rows', () => {
  const { figure, report, snapshot, pairs } = runRegression(table, plan)
  assert.equal(figure.n, 24)
  assert.equal(report.df, 20)
  assert.equal(pairs.length, 24)
  const [adjusted, crude, hc3, dropAge, dropWeight, deletion] = figure.intervals
  const rows = table.rows.filter((r) => r[3] !== 'NA')
  const mean = (arm) =>
    rows.filter((r) => r[2] === arm).reduce((s, r) => s + Number(r[1]), 0) /
    rows.filter((r) => r[2] === arm).length
  assert.ok(Math.abs(crude.estimate - (mean('B') - mean('A'))) < 1e-12)
  assert.equal(hc3.estimate, adjusted.estimate)
  assert.notEqual(hc3.upper, adjusted.upper)
  assert.deepEqual(
    [dropAge.label, dropWeight.label, deletion.label],
    ['Omit age', 'Omit weight', 'Omit highest Cook’s D'],
  )
  assert.match(snapshot.text, /excluded 1 rows?/)
  assert.match(snapshot.text, /cannot identify confounding/)
  assert.doesNotMatch(
    JSON.stringify({ figure, snapshot, report, script: regressionScript(plan) }),
    /private.csv|secret-|residuals":|pairs":/,
  )
})

test('model rejects duplicated participants, sparse groups, overlapping roles and deficient rank', () => {
  assert.throws(
    () => runRegression(parse(csv.replace('secret-2,', 'secret-1,')), plan),
    /repeated identifiers/,
  )
  assert.throws(() => runRegression(table, { ...plan, adjust: ['c3'] }), /distinct columns/)
  const x = [1, 2, 3, 4, 5, 6, 7, 8],
    y = [9, 8, 7, 8, 9, 1, 3, 2]
  assert.throws(() => linearModel(y, [x, x.map((v) => v * 2 + 3)]), /linearly dependent/)
  assert.throws(() => linearModel(x, [x]), /residual variation/)
  assert.throws(() => linearModel(y, [x.map((v) => +(v === 1))]), /determines its own/)
  assert.throws(() => linearModel(y, [x.map(() => 2)]), /constant/)
})

test('refit re-verifies the original analysis and shows changed denominators', async () => {
  const settings = { kind: 'regression', plan }
  const { report, snapshot, figure } = runRegression(table, plan)
  const run = await makeRecord({ settings, report, input: table.sha256 })
  const saved = { ...snapshot, run, figure }
  const request = proposeRevision('Refit without age', settings)
  const result = await previewRevision(table, saved, request)
  assert.equal(result.detail, 'Complete rows · 24 → 25')
  assert.deepEqual(result.snapshot.run.settings.plan.adjust, ['c5'])
  const restore = proposeRevision('Also adjust for age', result.snapshot.run.settings)
  const restored = await previewRevision(table, result.snapshot, restore)
  assert.equal(restored.snapshot.figure.n, 24)
  await assert.rejects(previewRevision({ ...table, sha256: 'a'.repeat(64) }, saved, request))
  await assert.rejects(
    previewRevision(table, saved, proposeRevision('Refit without unknown', settings)),
    /exact name/,
  )
})
