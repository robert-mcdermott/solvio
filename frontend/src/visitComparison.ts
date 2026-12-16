import { fmt, rate, type VisitCohort } from './measurementComparison.ts'
import type { Coverage } from './longitudinal.ts'

export function coverageOf(row: VisitCohort): Coverage {
  return row.spec.paired!.longitudinal!
}

export function comparableVisits(rows: VisitCohort[]) {
  return (
    rows.length > 0 &&
    rows.every(
      (r) =>
        r.completeChanges &&
        r.completeChanges.length === r.spec.paired?.longitudinal?.visits.length,
    )
  )
}

export const difference = (a: number | null, b: number | null) =>
  a === null || b === null ? null : a - b
export const value = (n: number | null) => (n === null ? '—' : fmt(n))
export function atVisit(row: VisitCohort, index: number) {
  const c = coverageOf(row)
  const visit = c.visits[index]
  const available = visit.retained >= 2 ? visit.change : null
  const complete = c.complete >= 2 ? (row.completeChanges?.[index] ?? null) : null
  const shift = difference(complete, available)
  return {
    day: visit.day,
    paired: visit.retained,
    baseline: c.visits[0].observed,
    completeCount: c.complete,
    available,
    complete,
    shift,
    reversal: available !== null && complete !== null && available * complete < 0,
  }
}

export function visitComparisonSummary(
  rows: VisitCohort[],
  ref = 0,
  index?: number,
  retention = false,
) {
  const s = coverageOf(rows[0]).schedule
  const i = index ?? s.days.indexOf(s.target)
  const base = atVisit(rows[ref], i)
  if (retention)
    return [
      'Baseline retention for ' +
        s.endpoint +
        ' at day ' +
        s.days[i] +
        ' (±' +
        s.tolerance +
        ' days). Reference group is ' +
        rows[ref].label +
        '.',
      ...rows.map((row, j) => {
        const m = atVisit(row, i)
        return (
          row.label +
          ' v' +
          row.spec.version +
          ' · ' +
          m.paired +
          '/' +
          m.baseline +
          ' baseline participants scored (' +
          rate((100 * m.paired) / m.baseline) +
          '), ' +
          m.completeCount +
          ' complete at every visit (' +
          rate((100 * m.completeCount) / m.baseline) +
          ').' +
          (j === ref
            ? ''
            : ' Retention minus reference ' +
              fmt(100 * (m.paired / m.baseline - base.paired / base.baseline)) +
              ' percentage points.')
        )
      }),
      'Missing assessments do not establish withdrawal. Participant overlap is unknown.',
    ].join('\n')
  const show = (n: number | null) => (n === null ? 'unavailable' : fmt(n))
  return [
    'Descriptive sensitivity analysis of ' +
      s.endpoint +
      ' (' +
      rows[0].spec.unit +
      '), day ' +
      s.days[i] +
      ' minus baseline. Scheduled days ' +
      s.days.join(', ') +
      ' (±' +
      s.tolerance +
      ' days). Reference group is ' +
      rows[ref].label +
      '.',
    ...rows.map((row, j) => {
      const m = atVisit(row, i)
      return (
        row.label +
        ' v' +
        row.spec.version +
        ' · ' +
        coverageOf(row).participants +
        ' participants. Available pairs ' +
        m.paired +
        '/' +
        m.baseline +
        ' with baseline (' +
        rate((100 * m.paired) / m.baseline) +
        '), mean change ' +
        show(m.available) +
        '. Complete at every visit ' +
        m.completeCount +
        ', mean change ' +
        show(m.complete) +
        '. Complete minus available ' +
        show(m.shift) +
        '.' +
        (m.reversal ? ' Direction reverses.' : '') +
        (j === ref
          ? ''
          : ' Difference from reference for available pairs ' +
            show(difference(m.available, base.available)) +
            ', for complete cases ' +
            show(difference(m.complete, base.complete)) +
            '.')
      )
    }),
    'Means require at least two participants. Participants with complete data may differ systematically from the wider cohort. No imputation or between-group inference. Participant overlap is unknown.',
  ].join('\n')
}

// Retain gaps when a visit has fewer than two contributing participants.
export function segments(
  points: (number | null)[],
  x: (i: number) => number,
  y: (n: number) => number,
) {
  return points
    .map((p, i) => (p === null ? '' : (points[i - 1] == null ? 'M' : 'L') + x(i) + ' ' + y(p)))
    .join(' ')
}
