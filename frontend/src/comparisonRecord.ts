import {
  fmt,
  incompatible,
  missing,
  type CohortMean,
  type VisitCohort,
} from './measurementComparison.ts'
import { atVisit, coverageOf, difference, comparableVisits } from './visitComparison.ts'
import { methodsRecord } from './methodsRecord.ts'

function sources(rows: VisitCohort[], ref: number, snapshot: string) {
  if (!rows[ref] || rows.length > 8 || rows.slice(1).some((row) => incompatible(rows[0], row)))
    throw Error('Incompatible comparison inputs.')
  return { schema: 'solvio.comparison-methods.v1', snapshot, reference: rows[ref].label }
}

export function verifiedReport(rows: CohortMean[], ref: number, snapshot: string) {
  const base = rows[ref]
  if (rows.length < 2) throw Error('Choose two verified results.')
  return {
    ...sources(rows, ref, snapshot),
    kind: 'verified' as const,
    cohorts: rows.map((row) => ({
      label: row.label,
      methods: {
        ...methodsRecord(row.spec),
        runtime: {
          engine: 'nextflow',
          session: row.session,
          image: row.image,
          histogram: row.figure,
        },
        result: { estimate: row.estimate, interval95: row.interval95 },
      },
      meanDifference: row.estimate - base.estimate,
      missingDifferencePoints: missing(row) - missing(base),
    })),
  }
}

export function longitudinalReport(
  rows: VisitCohort[],
  ref: number,
  index: number,
  snapshot: string,
) {
  if (!comparableVisits(rows) || index < 1 || !coverageOf(rows[0]).schedule.days[index])
    throw Error('Check the follow-up and complete-case series.')
  const days = coverageOf(rows[0]).schedule.days
  return {
    ...sources(rows, ref, snapshot),
    kind: 'visits' as const,
    day: days[index],
    cohorts: rows.map((row) => ({
      label: row.label,
      methods: methodsRecord(row.spec),
      visits: days.map((_, i) => {
        const v = atVisit(row, i)
        const base = atVisit(rows[ref], i)
        const { absent, missingScore } = coverageOf(row).visits[i]
        return {
          ...v,
          absent,
          missingScore,
          availableDifference: difference(v.available, base.available),
          completeDifference: difference(v.complete, base.complete),
          retentionDifferencePoints: 100 * (v.paired / v.baseline - base.paired / base.baseline),
        }
      }),
    })),
  }
}

export type Report = ReturnType<typeof verifiedReport | typeof longitudinalReport>

export function reportMethods(report: Report) {
  const m = report.cohorts[0].methods
  const s = m.paired?.schedule
  const lines = []
  if (s)
    lines.push(
      `Scheduled study days were ${s.days.join(', ')} with inclusive windows of ±${s.tolerance} days. Each participant contributed at most one observation per window. Rows outside these windows were excluded.`,
    )
  if (report.kind === 'visits') {
    lines.push(
      'At each visit, mean change is the average of individual scores minus their own day 0 scores. Available pairs require both scores. The sensitivity analysis uses the same participants with scores at every scheduled visit. Means require at least two participants. Retention uses participants with a baseline score as the denominator.',
      'These are descriptive calculations on reviewed visit grids. No bootstrap interval was computed for this report. The input records retain the original planned bootstrap settings and target day.',
      'Missing assessments do not establish withdrawal. Complete cases may differ systematically from the wider cohort.',
    )
  } else {
    const b = m.bootstrap
    lines.push(
      m.paired
        ? `The mean change uses individual differences (${m.paired.followup} minus ${m.paired.baseline}) for complete pairs. Participants are assumed independent.`
        : 'The arithmetic mean uses nonmissing observations. Rows are assumed independent.',
      `Each cohort’s 95% interval uses ${fmt(b.resamples)} bootstrap samples with replacement, each the size of the included set. Sampling uses the saved input order and Python random.Random with seed ${b.seed}. The limits are the inclusive 2.5th and 97.5th percentiles of the resampled means. Intervals apply to individual means only.`,
    )
  }
  lines.push(
    'No values were imputed. Missing data may bias estimates. Participant overlap is unknown. Differences subtract the reference estimate from each cohort estimate. No pooling or between-group inference was performed.',
  )
  return lines
}
