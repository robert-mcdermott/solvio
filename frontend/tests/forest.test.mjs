import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseTable } from '../src/dataset.ts'
import {
  auditCSV,
  exampleStudies,
  forestScale,
  included,
  initialPlan,
  isStudyExample,
  planIssue,
  reportFor,
  reviewStudies,
  verifyReport,
  wantsForest,
} from '../src/forest.ts'

function input(text = exampleStudies, delimiter = ',') {
  return { ...parseTable(text, delimiter), name: 'never-include.csv', sha256: '0'.repeat(64) }
}
function build(t, patch = {}, omit = []) {
  return reportFor(reviewStudies(t, { ...initialPlan(t, true), ...patch }, isStudyExample(t)), omit)
}

test('forest skill recognizes an explicit request and preserves the seven-study example', () => {
  assert.ok(wantsForest('Create a Forest Plot from my table'))
  assert.ok(wantsForest('forest-plots'))
  assert.ok(!wantsForest('Random forest predictions'))
  const t = input()
  const report = build(t)
  assert.equal(report.synthetic, true)
  assert.equal(report.plan.measure, 'RR')
  assert.equal(report.plan.level, '95')
  assert.equal(included(report).length, 6)
  assert.deepEqual(included(report)[0].values, [0.71, 0.49, 1.03])
  assert.equal(report.studies[6].issue, 'Missing estimate or interval')
  assert.equal(report.studies[6].values, null)
  assert.equal(included(reportFor(report, [1, 7])).length, 5)
  assert.deepEqual(reportFor(report, [7, 6, 6, 4, 0]).omitted, [4, 6])
  assert.throws(() => forestScale(reportFor(report, [1, 2, 3, 4, 5, 6])), /at least one/)
})
test('ratio axes place reciprocal bounds equidistant from one and use original units', () => {
  for (const measure of ['RR', 'OR', 'HR']) {
    const t = input('Study\t' + measure + '\tCI_low\tCI_high\nA\t1\t0.5\t2', '\t')
    const scale = forestScale(build(t, { level: '99' }))
    assert.equal(scale.ref, 1)
    assert.equal(scale.log, true)
    assert.ok(Math.abs(scale.position(0.5) + scale.position(2) - 2 * scale.position(1)) < 1e-12)
    assert.ok(scale.position(0.5) > 0 && scale.position(2) < 1)
    assert.ok(scale.ticks.includes(1))
    assert.ok(scale.ticks.every((n) => n > 0 && scale.position(n) >= 0 && scale.position(n) <= 1))
  }
})
test('difference axes are linear, span zero and require common units for raw differences', () => {
  const t = input('Trial,Estimate,Lower,Upper\nA,-3,-4,-1')
  assert.throws(() => build(t, { measure: 'MD', level: '90' }), /unit/)
  for (const measure of ['MD', 'SMD']) {
    const p = build(t, { measure, units: measure === 'MD' ? 'points' : '', level: '90' })
    const { ref, log, position } = forestScale(p)
    assert.equal(ref, 0)
    assert.equal(log, false)
    assert.ok(position(-4) > 0 && position(0) < 1)
    assert.ok(Math.abs(position(-4) + position(0) - 2 * position(-2)) < 1e-12)
  }
})
test('skips mismatched declarations, invalid sizes, untraceable and duplicate studies', () => {
  const t = input(`Study,Source,N,Measure,Estimate,Lower,Upper,Confidence
A,Figure 1,50,OR,1,0.5,2,95
B,Figure 1,50,RR,1,0.5,2,90
C,Figure 1,2.5,RR,1,0.5,2,95
D,,50,RR,1,0.5,2,95
E,Figure 1,50,RR,1,0.5,2,95
e,Figure 2,50,RR,1,0.5,2,95
F,Figure 3,,Risk ratio,1,0.5,2,95%`)
  assert.equal(initialPlan(t).level, '')
  assert.equal(initialPlan(t).measure, '')
  const r = build(t, { level: '95', measure: 'RR' })
  assert.deepEqual(
    included(r).map((s) => s.row),
    [7],
  )
  assert.equal(included(r)[0].size, null)
  for (const [i, why] of ['measure', 'level', 'size', 'source', 'Repeated', 'Repeated'].entries()) {
    assert.ok(r.studies[i].issue.includes(why))
    assert.equal(r.studies[i].values, null)
  }
  for (const k of ['level', 'measure'])
    assert.match(planIssue(t, { ...r.plan, columns: { ...r.plan.columns, [k]: -1 } }), /Map/)
})
test('never draws reversed, degenerate, out-of-bounds, nonpositive or unrepresentable intervals', () => {
  for (const v of [
    '2,3,1',
    '2,2,2',
    '1,2,3',
    '3,1,2',
    '1,0,2',
    '-2,-3,-1',
    'NaN,1,3',
    '1,1e-300,2',
    '1,0.5,1e400',
    '1,NA,2',
  ]) {
    const r = build(input('Study,HR,Lower,Upper\nA,' + v), { level: '95' })
    assert.equal(included(r).length, 0, v)
    assert.ok(r.studies[0].issue)
  }
})
test('ambiguous mappings, reused fields, mislabeled estimates and levels are blocked', () => {
  const t = input('Study,OR,Lower 95% CI,Upper 95% CI,Label\nA,1,0.5,2,a')
  const p = initialPlan(t, true)
  assert.equal(p.columns.study, -1)
  const columns = { ...p.columns, study: 0 }
  assert.throws(() => build(t, { columns: { ...columns, lower: 1 } }), /different column/)
  assert.throws(() => build(t, { columns, measure: 'HR' }), /different measure/)
  assert.throws(() => build(t, { columns, level: '90' }), /headers/)
  assert.throws(() => build(t, { columns, level: '95', outcome: '' }), /outcome/)
  assert.throws(() => build(t, { columns, level: '95', comparison: 'A\u202e B' }), /comparison/)
  assert.equal(included(build(t, { columns, level: '95' })).length, 1)
  assert.match(planIssue({ ...t, rows: Array(101).fill(t.rows[0]) }, p), /100/)
})
test('exports preserve row decisions, protect spreadsheet cells and omit unrelated fields', () => {
  const t = input(
    'Study,Source,RR,Lower,Upper,Notes\n=1+2,@example,1,0.5,2,unrelated\nB,source,1,0.5,2,secret',
  )
  const report = build(t, { level: '95' }, [1])
  const csv = auditCSV(report)
  assert.match(csv, /"'=1\+2","'@example"/)
  assert.match(csv, /Omitted by reviewer/)
  assert.match(csv, /Shown/)
  assert.doesNotMatch(JSON.stringify(report) + csv, /never-include|unrelated|secret/)
})
test('replay requires the same table fingerprint, recomputes values and checks the schema', () => {
  const t = input()
  const r = build(t, {}, [2])
  const text = JSON.stringify(r, null, 2)
  assert.deepEqual(verifyReport(t, text, true), r)
  for (const sha256 of [null, 'x'])
    assert.throws(() => verifyReport({ ...t, sha256 }, text, true), /fingerprint/)
  for (const patch of [
    { synthetic: false },
    { schema: 'fake' },
    { omitted: [7] },
    { studies: [] },
    { extra: 'x' },
    { plan: { ...r.plan, measure: '__proto__' } },
  ]) {
    assert.throws(() => verifyReport(t, JSON.stringify({ ...r, ...patch }), true))
  }
  t.rows[0][4] = '0.72'
  assert.throws(() => verifyReport(t, text, true), /differ/)
})
