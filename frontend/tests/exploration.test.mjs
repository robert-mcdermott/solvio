import { recallSource } from '../src/chartRecall.ts'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import { schema } from '../src/dataPlans.ts'
import { tableExecution } from '../src/execution.ts'
import { suggestTool } from '../src/toolSuggestions.ts'
import { prepareAnalysis, verifiedAnalysis, generatedGoal } from '../src/generatedAnalysis.ts'
import { contrasts, exploreDetail } from '../src/exploration.ts'

const table = (csv) => ({ ...parseTable(csv, ','), sha256: 'a'.repeat(64) })
const sample = table(
  'subject_id,age,CRP,arm\n' +
    Array.from({ length: 21 }, (_, i) =>
      ['subject' + i, 20 + i, 10 + i * i + (i % 4), ['usual', 'low', 'high'][i % 3]].join(','),
    ).join('\n'),
)
function plan(q, t = sample) {
  const fields = schema(t)
  const route = tableExecution(q, fields)
  assert.equal(route?.kind, 'generated', q)
  return prepareAnalysis(route.goal, fields, t)
}

test('profile retains partially observed rows and withholds identifiers and text labels', () => {
  const q = 'Profile my dataset for missing values and outliers.'
  assert.equal(suggestTool(q, []).id, 'plan_browser')
  const a = plan(
    q,
    table(
      'participant_id,dose,arm,unused\nID1,1,placebo,NA\nID2,1,active,NA\nID3,2,,\nID4,3,placebo,NULL\nID5,50,active,\nID6,NA,active,',
    ),
  )
  assert.deepEqual(a.labels, ['dose', 'arm', 'unused'])
  assert.doesNotMatch(a.data, /active|placebo|ID/)
  assert.deepEqual(a.expected.series, [
    [5, 4, 1, 1, 2, 3, 50, 1],
    [5, 2],
    [0, 0],
  ])
  const result = verifiedAnalysis(a, a.expected, 'test')
  assert.match(exploreDetail(result.figure, 0), /1 missing/)
  assert.equal(result.chart.rows[2].value, 6)
})

test('one question pattern selects categorical or continuous methods based on the file', () => {
  const groups = plan('Explore CRP vs arm')
  assert.equal(groups.method, 'groups')
  assert.deepEqual(groups.levels, ['high', 'low', 'usual'])
  assert.equal(groups.expected.metrics.length, 3)
  assert.doesNotMatch(groups.data, /usual|subject|high/)
  const pairs = contrasts(verifiedAnalysis(groups, groups.expected, 'test').figure)
  assert.ok(pairs.every((c, i) => c.p >= groups.expected.metrics[i][3] && c.p <= 1))
  assert.deepEqual(
    contrasts({
      levels: ['A', 'B', 'C'],
      metrics: [
        [1, 0, 2, 0.03],
        [1, 0, 2, 0.01],
        [1, 0, 2, 0.04],
      ],
    }).map((c) => c.p),
    [0.06, 0.03, 0.06],
  )
  const curve = plan('Explore CRP vs age')
  assert.equal(curve.method, 'curve')
  assert.ok(curve.expected.metrics[0][7] < curve.expected.metrics[0][6])
  assert.equal(
    curve.expected.series.reduce((n, s) => n + s[0], 0),
    21,
  )
  const ask = 'Is the relationship between CRP and age nonlinear? Show diagnostic plots.'
  assert.equal(suggestTool(ask, []).id, 'plan_browser')
  assert.deepEqual(plan(ask).expected, curve.expected)
  assert.equal(plan('Use Docker to compare CRP by arm').method, 'groups')
})

test('do not treat instructions, subgroups, unidentified columns or repeated visits as independent comparisons', () => {
  for (const q of [
    'Compare CRP by arm among older adults in Docker',
    'Profile my data without missing rows',
    'Explore paired CRP and age',
    'Explain nonlinear relationships between dose and effect',
    'Compare CRP by arm adjusting for age in Python',
    'Profile my dataset and run my script',
    'Find papers about nonlinear relationships between CRP and age',
  ])
    assert.equal(generatedGoal(q, true), undefined, q)
  assert.throws(() => plan('Explore CRP vs blood pressure'), /blood pressure/)
  assert.throws(
    () => plan('Explore CRP vs age', table('CRP,age,visit\n1,20,0\n2,21,1\n3,22,2')),
    /repeated/,
  )
  assert.throws(
    () => plan('Explore CRP by arm', table('CRP,arm\n10,A\n12,A\n13,B\n15,B\nNA,C')),
    /entire group/,
  )
  assert.throws(() => plan('Explore CRP by arm', table('CRP,arm\n10,A\n12,A\n13,B')), /Each group/)
})

test('withhold figures on missingness, contrast, diagnostics and model discrepancies', () => {
  for (const [q, section, col] of [
    ['Profile my data', 'series', 0],
    ['Explore CRP by arm', 'metrics', 3],
    ['Explore CRP versus age', 'series', 4],
    ['Explore CRP versus age', 'metrics', 7],
  ]) {
    const a = plan(q),
      b = structuredClone(a.expected)
    b[section][0][col] += 0.1
    assert.throws(() => verifiedAnalysis(a, b, 'test'), /withheld/)
  }
})

test('reopen the requested diagnostic across several results in the same conversation', () => {
  const turns = ['Profile my dataset', 'Explore CRP vs age', 'Explore CRP by arm'].map((q) => {
    const p = plan(q)
    return {
      id: p.method,
      status: 'complete',
      plan: { savedAnalysis: true },
      attachment: verifiedAnalysis(p, p.expected, 'test'),
    }
  })
  for (const [question, method] of [
    ['Show my data profile', 'profile'],
    ['Show the residual plot again', 'curve'],
    ['Show the group comparison plot', 'groups'],
  ]) {
    assert.equal(recallSource(turns, undefined, question)?.turn.id, method)
  }
})
