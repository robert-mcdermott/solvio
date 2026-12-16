import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  comparisonNotes,
  comparisonRequest,
  discussionRequest,
  comparisonSummary,
  incompatible,
  missing,
  plotDomain,
  plotTicks,
  rate,
} from '../src/measurementComparison.ts'

const base = {
  label: 'North',
  spec: {
    artifact: 'a',
    input: 'num1',
    title: 'Fatigue',
    version: 1,
    column: 'Week 8',
    unit: 'points',
    method: 'mean',
    included: 6,
    excluded: 2,
  },
  estimate: 4,
  interval95: [2, 6],
  session: 's1',
}
const other = {
  ...base,
  label: 'South',
  spec: { ...base.spec, version: 2, artifact: 'b', input: 'num2', excluded: 0 },
  estimate: 3,
  interval95: null,
  session: 's2',
}

test('comparison picker restricts method, endpoint, unit and repeats', () => {
  assert.equal(incompatible(base, other), '')
  assert.match(incompatible(base, base), /Same input/)
  const changed = {
    ...other,
    spec: { ...other.spec, unit: 'Points', method: 'median', column: 'Week 4' },
  }
  assert.match(incompatible(base, changed), /units.*endpoint.*method/)
})
test('coverage uses original row denominators and flags unequal missingness', () => {
  assert.equal(missing(base), 25)
  assert.equal(rate(missing(other)), '0%')
  assert.equal(rate(18.75), '18.75%')
  assert.equal(rate(0.05), '0.05%')
  assert.match(comparisonNotes([base, other]).join(' '), /25 percentage points.*unavailable/)
  assert.match(comparisonNotes([base, base]).join(' '), /identical/)
  assert.doesNotMatch(comparisonNotes([base, base]).join(' '), /percentage points/)
})
test('follow-up reports the chosen reference, differences and interpretation limits', () => {
  const text = comparisonSummary([base, other], other)
  assert.match(text, /South.*\nNorth.*mean minus reference 1/)
  assert.match(text, /v2.*Unavailable/)
  assert.match(text, /overlap is unknown/)
  assert.match(
    comparisonSummary([base, other], other, true),
    /missing rate minus reference 25 percentage points/,
  )
})
test('chart domain includes interval bounds and handles constant groups', () => {
  const [lo, hi] = plotDomain([base, other], false)
  assert.deepEqual(plotTicks(29.89, 59.81), [30, 40, 50])
  assert.ok(lo < 2 && hi > 6)
  assert.deepEqual(plotDomain([base, other], true), [0, 100])
  assert.deepEqual(plotDomain([{ ...other, estimate: 0 }], false), [-1, 1])
  assert.equal(comparisonRequest('Compare my verified results'), true)
  assert.equal(comparisonRequest('How do I compare cohort means?'), false)
})

test('a matching column name cannot make a standalone mean a paired result', () => {
  const change = { ...base, spec: { ...base.spec, paired: { baseline: 'T0', followup: 'T1' } } }
  assert.match(incompatible(base, change), /pairing/)
  assert.match(
    incompatible(change, {
      ...base,
      spec: { ...base.spec, paired: { baseline: 'T1', followup: 'T0' } },
    }),
    /visit order/,
  )
  assert.match(comparisonSummary([change]), /within-participant/)
})

test('discussion requests prepare an editable query without inferring topics', () => {
  for (const text of [
    'Compare these results with the literature',
    'Can you draft a discussion?',
    'What does PubMed say about these findings?',
    'Interpret my cohort results using PubMed',
  ]) {
    assert.deepEqual(discussionRequest(text), { topic: '' })
  }
  assert.deepEqual(
    discussionRequest('Draft a discussion using PubMed on walking distance, rehabilitation.'),
    { topic: 'walking distance, rehabilitation' },
  )
  for (const text of [
    'Compare my verified results',
    'Explain how to draft a discussion',
    'Do not draft a discussion',
    'Compare the two trials',
    'Write a discussion of p values in general',
  ]) {
    assert.equal(discussionRequest(text), undefined)
  }
})
