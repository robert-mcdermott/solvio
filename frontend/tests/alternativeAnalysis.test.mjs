import test from 'node:test'
import assert from 'node:assert/strict'
import {
  personChanges,
  expressionAlternative,
  restrictedTimes,
} from '../src/alternativeAnalysis.ts'
import { alternativeRequest, proposeAlternative } from '../src/domainInvestigation.ts'
import { analyzeExpression } from '../src/expression.ts'
import { survivalReport } from '../src/survival.ts'

test('distinguishes planning and consent from requests for an automatic refit', () => {
  for (const q of ['Suggest alternative analyses', 'What other models would you try?']) {
    assert.ok(proposeAlternative(q))
    assert.ok(!alternativeRequest(q))
  }
  assert.ok(alternativeRequest('Propose and run alternative analyses on the original data'))
  assert.ok(alternativeRequest('Run it', true))
  for (const q of [
    'Run it',
    'Compare alternative treatments for this condition',
    'Test alternative explanations in published studies',
    'Do not run alternative analyses',
    'What is an alternative test?',
    'Compare alternative models using @new/data.csv',
    'Run alternative analyses using a new dataset',
    'Check the literature for alternative methods.',
  ]) {
    assert.ok(!alternativeRequest(q), q)
  }
})

test('individual trends use one weight per participant and exclude missing endpoints', () => {
  const rows = Array.from({ length: 6 }, (_, i) => [
    [i, 0, 3],
    [i, 1, 12],
    [i, 2, i === 5 ? 'NA' : 3 + i],
  ])
    .flat()
    .map((row) => row.map(String))
  const plan = { group: -1, subject: 0, time: 1, outcome: 2 }
  const result = personChanges({ rows }, plan, ['all'], 0, 2)
  assert.deepEqual(result.slopes.groups, [{ n: 5, mean: 2, variance: 2.5 }])
  assert.deepEqual(result.slopes, result.paired)
  assert.ok(Math.abs(result.paired.critical - 2.776445) < 0.00001)
  assert.throws(
    () => personChanges({ rows: rows.slice(3) }, plan, ['all'], 0, 2),
    /five participants/,
  )
})

test('imported raw probabilities use the full family for both adjustments', () => {
  const table = {
    columns: ['id', 'logFC', 'p'],
    rows: [
      ['a', '2', '.01'],
      ['b', '-2', '.026'],
      ['c', '2', '.9'],
    ],
  }
  const plan = {
    method: 'import',
    gene: 0,
    effect: 1,
    p: 2,
    reference: [],
    comparison: [],
    baseline: 'A',
    contrast: 'B',
    correction: 'BH',
  }
  const report = analyzeExpression(table, plan)
  assert.deepEqual(expressionAlternative(table, report, { alpha: 0.05, minimum: 1 }), {
    tested: 3,
    original: 2,
    alternative: 1,
    same: 1,
    reversed: 0,
  })
  assert.equal(report.plan.correction, 'BH')
})

test('restricted time lost integrates target incidence with tied competing events', () => {
  const table = {
    columns: ['id', 'time', 'event'],
    rows: Array.from({ length: 15 }, (_, i) => [
      String(i),
      i < 5 ? '1' : '4',
      i < 3 ? '1' : i < 5 ? '2' : '0',
    ]),
  }
  const plan = {
    columns: { id: 0, time: 1, status: 2, group: -1 },
    unit: 'days',
    origin: 'Entry',
    event: '1',
    censored: '0',
    endpoint: 'Target',
    competing: { code: '2', name: 'Other' },
  }
  const [windows] = restrictedTimes(table, survivalReport(table, plan))
  assert.ok(Math.abs(windows[1].estimate - 0.6) < 1e-9)
  assert.ok(Math.abs(windows[1].variance - (9 * 0.2 * 0.8) / 14) < 1e-9)
  assert.ok(Math.abs(windows[0].estimate - 0.2) < 1e-9)
})
