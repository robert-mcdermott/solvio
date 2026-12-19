import { test } from 'node:test'
import assert from 'node:assert/strict'
import { bootstrapDraft } from '../src/bootstrapRequest.ts'
const fields = [
  { id: 'c1', label: 'Arm', kind: 'label' },
  { id: 'c2', label: 'Systolic_pressure', kind: 'number' },
  { id: 'c3', label: 'Age', kind: 'number' },
]
test('bootstrap drafts match complete headers and ask for clarification on ambiguous columns', () => {
  const request = 'Can you estimate the mean systolic pressure with a 95% bootstrap CI?'
  assert.deepEqual(bootstrapDraft(request, fields), {
    operation: 'bootstrap_mean',
    x: 'c2',
    y: null,
    missing: 'common',
  })
  assert.equal(bootstrapDraft('Bootstrap median age', fields).operation, 'bootstrap_median')
  assert.equal(bootstrapDraft('Bootstrap median pressure', fields).x, '')
  assert.equal(bootstrapDraft('Bootstrap mean arm', fields).x, '')
  assert.equal(bootstrapDraft(request, [...fields, { ...fields[1], id: 'c4' }]).x, '')
})
test('no one-sample shortcut for different methods, subsets or unsupported settings', () => {
  for (const text of [
    'Bootstrap mean age by arm',
    'Calculate a 90% bootstrap interval for mean age',
    'Estimate the median age with a 95% bootstrap CI for women',
    'Calculate a 95% bootstrap interval for mean paired change',
    'Bootstrap mean age with 5000 resamples',
    'Calculate a 95% CI for the mean difference between groups',
    'Explain how to bootstrap the mean age',
    'Do not bootstrap mean age',
  ])
    assert.equal(bootstrapDraft(text, fields), undefined, text)
})

test('match directed paired changes to ordered numeric columns without guessing', () => {
  const cols = [
    { id: 'c1', label: 'Week_8', kind: 'number' },
    { id: 'c2', label: 'Baseline', kind: 'number' },
  ]
  const q = 'Estimate the mean paired change from baseline to week 8 with a 95% bootstrap CI'
  assert.deepEqual(bootstrapDraft(q, cols), {
    operation: 'paired_change',
    x: 'c2',
    y: 'c1',
    missing: 'common',
  })
  const reverse =
    'Compute a 95% confidence interval for mean change from week 8 to baseline in my CSV'
  assert.equal(bootstrapDraft(reverse, cols).x, 'c1')
  assert.equal(bootstrapDraft(reverse, cols).y, 'c2')
  assert.equal(bootstrapDraft(q, [...cols, { ...cols[0], id: 'c3' }]).y, '')
  assert.equal(bootstrapDraft(q, [cols[0]]).x, '')
  for (const text of [
    q.replace('mean', 'median'),
    q.replace('95%', '90%'),
    q.replace('week 8', 'week 8 by arm'),
    q.replace('week 8', 'baseline'),
    q.replace('week 8', 'week 8 to month 6'),
    q.replace('week 8', 'week 8 for participants over 60'),
    q.replace('paired change', 'adjusted change'),
  ])
    assert.equal(bootstrapDraft(text, cols), undefined, text)
})
