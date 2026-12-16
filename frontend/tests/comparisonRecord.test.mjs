import { test } from 'node:test'
import assert from 'node:assert/strict'
import { longitudinalReport, verifiedReport, reportMethods } from '../src/comparisonRecord.ts'

function cohort(label, n) {
  return {
    label,
    estimate: n,
    interval95: [n - 1, n + 1],
    session: label,
    image: 'sha',
    figure: 'fig',
    approval: 'private',
    run: 'private',
    completeChanges: [0, n, null],
    spec: {
      artifact: label,
      project: 'private',
      input: label,
      column: 'Day 30',
      version: n,
      title: 'Study',
      unit: 'm',
      included: 3,
      excluded: n,
      method: 'fixed',
      paired: {
        baseline: 'day 0',
        followup: 'day 30',
        digest: label,
        longitudinal: {
          schedule: { days: [0, 14, 30], tolerance: 2, target: 30, endpoint: 'Walk distance' },
          complete: 2,
          tracks: 'private',
          visits: [
            { day: 0, retained: 3, observed: 3, change: 0 },
            { day: 14, retained: 3, change: -n },
            { day: 30, retained: 3, change: 1 },
          ],
        },
      },
    },
  }
}
const rows = [cohort('East', 1), cohort('West', 2)]
test('verified report records exact contrasts, runtime and no project identifiers', () => {
  const report = verifiedReport(rows, 1, 'snapshot')
  assert.equal(report.reference, 'West')
  assert.equal(report.cohorts[0].meanDifference, -1)
  assert.equal(report.cohorts[0].missingDifferencePoints, -15)
  assert.equal(report.cohorts[0].methods.runtime.histogram, 'fig')
  assert.equal(report.cohorts[0].methods.bootstrap.seed, 42)
  assert.doesNotMatch(JSON.stringify(report), /private/)
  assert.match(reportMethods(report).join(' '), /individual differences.*seed 42/)
  assert.throws(() => verifiedReport([rows[0], rows[0]], 0, 'snapshot'))
})

test('visit report uses selected day, withholds missing contrasts, preserves reversals and separates estimates from plans', () => {
  const report = longitudinalReport(rows, 1, 1, 'snapshot')
  assert.equal(report.day, 14)
  assert.equal(report.cohorts[0].methods.paired.schedule.target, 30)
  assert.equal(report.cohorts[0].methods.runtime, null)
  const [, selected, last] = report.cohorts[0].visits
  assert.equal(selected.reversal, true)
  assert.equal(selected.availableDifference, 1)
  assert.equal(selected.completeDifference, -1)
  assert.equal(last.completeDifference, null)
  assert.doesNotMatch(JSON.stringify(report), /private/)
  assert.match(reportMethods(report).join(' '), /No bootstrap interval/)
  assert.throws(() => longitudinalReport(rows, 0, 0, 'snapshot'))
})
