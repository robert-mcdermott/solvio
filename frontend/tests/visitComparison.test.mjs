import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  atVisit,
  comparableVisits,
  difference,
  segments,
  visitComparisonSummary,
} from '../src/visitComparison.ts'
import { reviewMissing, visitComparisonRequest } from '../src/measurementComparison.ts'

function row(label, count = 2) {
  const visits = [
    { observed: 4, retained: 4, change: 0 },
    { observed: count, retained: count, change: count ? 0 : null },
    { retained: 4, change: -2 },
  ]
  return {
    label,
    completeChanges: [0, 0, 1],
    spec: {
      version: 1,
      unit: 'points',
      excluded: 0,
      paired: {
        longitudinal: {
          participants: 4,
          complete: count,
          visits,
          schedule: { days: [0, 7, 14], target: 14, tolerance: 2, endpoint: 'Score' },
        },
      },
    },
  }
}
test('visits are routed without turning general research questions into comparisons', () => {
  for (const request of [
    'Compare longitudinal cohorts',
    'Show my visits',
    'Run a complete-case sensitivity analysis',
  ])
    assert.ok(visitComparisonRequest(request))
  assert.equal(
    visitComparisonRequest('Find complete-case sensitivity analyses in the literature'),
    false,
  )
})
test('intermediate gaps count even with full final coverage', () => {
  const group = row('A')
  assert.ok(reviewMissing(group))
  assert.equal(reviewMissing(row('B', 4)), false)
  assert.ok(comparableVisits([group]))
  assert.equal(comparableVisits([{ ...group, completeChanges: undefined }]), false)
  assert.equal(atVisit(group, 2).shift, 3)
  assert.equal(atVisit(group, 2).reversal, true)
  assert.equal(atVisit(group, 0).reversal, false)
  assert.equal(atVisit(row('Sparse', 1), 1).available, null)
  assert.equal(atVisit(row('B', 1), 2).complete, null)
  assert.equal(atVisit(row('B', 0), 2).shift, null)
  assert.equal(difference(0, null), null)
  assert.equal(difference(null, -1), null)
  assert.equal(difference(0, 0), 0)
})
test('an unavailable visit breaks the line and never becomes a zero', () => {
  assert.equal(
    segments(
      [0, null, -3, 4],
      (i) => i * 2,
      (y) => y,
    ),
    'M0 0  M4 -3 L6 4',
  )
})
test('summaries follow the displayed day, measure and reference', () => {
  const rows = [row('Site A'), row('Site B', 0)]
  assert.match(visitComparisonSummary(rows), /Complete minus available 3.*Direction reverses/)
  assert.match(visitComparisonSummary(rows, 1), /Reference group is Site B/)
  assert.match(visitComparisonSummary(rows, 1), /for complete cases unavailable/)
  assert.match(visitComparisonSummary(rows, 1, 1, true), /day 7.*Site B.*\nSite A.*2\/4.*50%/)
  assert.doesNotMatch(visitComparisonSummary(rows, 1, 1, true), /Direction reverses/)
})
