import { sameSchedule } from './longitudinal.ts'
import type { MeasurementSpec } from './api'

export type ReviewedInput = {
  run: string
  date: string
  spec: MeasurementSpec
  completeChanges?: (number | null)[]
  verifiedVisits?: boolean
  reviewDigest?: string
  checksum: string
}
export type VerifiedMean = ReviewedInput & {
  approval: string
  session: string
  estimate: number
  interval95: [number, number] | null
  image: string
  figure: string
}
export type VisitCohort = ReviewedInput & { label: string }
export type VisitComparison = Omit<MeanComparison, 'rows' | 'action'> & {
  action: 'compareVisits'
  rows: VisitCohort[]
}
export type CohortMean = VerifiedMean & { label: string }
export type CompareMeans = {
  action: 'compareMeans'
  selections: { run: string; checksum: string; label: string }[]
  confirmed: boolean
  missingReviewed: boolean
}
export type MeanComparison = Omit<CompareMeans, 'selections'> & {
  rows: CohortMean[]
  digest: string
}

export function visitComparisonRequest(text: string) {
  return /^(?:please )?(?:(?:can|could|would) you )?(?:compare|plot|show|review|check|run) (?:my |our |the |a )?(?:longitudinal cohorts|longitudinal results|visit trajectories|visit schedules|visits|cohorts across visits|complete[- ]case sensitivity(?: analysis)?)(?: in this project)?[.!?]*$/i.test(
    text.trim(),
  )
}

// Open a local draft only. Never infer public search terms from private column or cohort names.
export function discussionRequest(text: string) {
  const request = text.trim().replace(/^(?:please )?(?:(?:can|could|would) you )?/i, '')
  const match = request.match(
    /^(?:(?:draft|write|generate|prepare|create) (?:a |the )?(?:research )?discussion(?: section)?(?: (?:of|for|about) (?:these |my |our |the )?(?:verified |cohort )?(?:results|cohorts|findings|comparison))?(?: (?:using|with) (?:pubmed|the literature))?|(?:compare|check|interpret|discuss) (?:this|these|my|our|the)(?: (?:verified |cohort )?(?:results|cohorts|findings|comparison|estimates))? (?:with|against|using|in light of) (?:pubmed|the literature|published studies)|what does (?:the literature|pubmed) say about (?:these|our|my) (?:results|findings|cohorts))(?: (?:on|for|about) ([^?!]{1,169}?))?[.!?]*$/i,
  )
  return match ? { topic: match[1]?.trim() ?? '' } : undefined
}

export function comparisonRequest(text: string) {
  return /^(?:please )?(?:(?:can|could|would) you )?(?:compare|plot|show|chart) (?:my |our |the )?(?:verified (?:cohorts|results|measurements|means)|project measurements|cohorts|cohort means|workflow versions|cohort results|measurement results)(?: (?:in|across) (?:this project|cohorts|versions))?[.!?]*$/i.test(
    text.trim(),
  )
}

export const fmt = (value: number) => String(Number(value.toPrecision(6)))
export const total = (row: ReviewedInput) => row.spec.included + row.spec.excluded
export const missing = (row: ReviewedInput) => (100 * row.spec.excluded) / total(row)
export const rate = (value: number) => String(Number(value.toFixed(2))) + '%'
export const interval = (row: Pick<VerifiedMean, 'interval95'>) =>
  row.interval95
    ? (fmt(row.interval95[0]) === fmt(row.interval95[1])
        ? row.interval95
        : row.interval95.map(fmt)
      ).join(' to ')
    : 'Unavailable'

export function incompatible(base: ReviewedInput, other: ReviewedInput) {
  const reasons = []
  if (base.spec.unit !== other.spec.unit) reasons.push('Different units')
  if (
    base.spec.paired?.baseline !== other.spec.paired?.baseline ||
    base.spec.paired?.followup !== other.spec.paired?.followup
  )
    reasons.push('Different pairing or visit order')
  if (
    !sameSchedule(
      base.spec.paired?.longitudinal?.schedule,
      other.spec.paired?.longitudinal?.schedule,
    )
  )
    reasons.push('Different visit schedule or windows')
  if (base.spec.column !== other.spec.column) reasons.push('Different endpoint column')
  if (base.spec.method !== other.spec.method) reasons.push('Different method')
  if (
    base.spec.artifact === other.spec.artifact ||
    ('session' in base && 'session' in other && base.session === other.session)
  )
    reasons.push('Same input version or run')
  return reasons.join(' · ')
}

export function reviewMissing(row: ReviewedInput) {
  const c = row.spec.paired?.longitudinal
  return row.spec.excluded > 0 || !!(c && c.complete < c.participants)
}

export function comparisonNotes(
  rows: ReviewedInput[],
  visits = rows.some((r) => !('session' in r)),
) {
  const notes = []
  if (!visits && rows[0]?.spec.paired)
    notes.push(
      'Each mean describes within-participant change from baseline to follow-up among complete pairs only.',
    )
  if (!visits && rows.some((r) => r.spec.excluded)) {
    const amounts = rows.map(missing)
    const gap = Math.max(...amounts) - Math.min(...amounts)
    notes.push(
      (gap > 0
        ? 'Missing rates differ by ' + fmt(gap) + ' percentage points across the selected groups. '
        : '') +
        'Means exclude missing observations. Differences in who was measured may bias comparisons.',
    )
  }
  if (!visits && rows.some((r) => 'interval95' in r && !r.interval95))
    notes.push('At least one interval is unavailable because its bootstrap limits coincide.')
  if (new Set(rows.map((r) => r.spec.paired?.digest ?? r.spec.input)).size < rows.length)
    notes.push(
      'Some versions contain identical values in the same order. Check for duplicate cohorts.',
    )
  return notes
}

export function comparisonSummary(rows: CohortMean[], base = rows[0], coverage = false) {
  return [
    'Descriptive comparison of ' +
      rows[0].spec.column +
      ' (' +
      rows[0].spec.unit +
      '). Reference group is ' +
      base.label +
      '.',
    ...rows.map(
      (r) =>
        r.label +
        ' (' +
        r.spec.title +
        ' v' +
        r.spec.version +
        '), mean ' +
        fmt(r.estimate) +
        ', 95% percentile bootstrap interval ' +
        interval(r) +
        ', ' +
        r.spec.included +
        ' observed, ' +
        r.spec.excluded +
        ' missing of ' +
        total(r) +
        ' (' +
        rate(missing(r)) +
        ')' +
        (r === base
          ? ''
          : coverage
            ? ', missing rate minus reference ' +
              fmt(missing(r) - missing(base)) +
              ' percentage points'
            : ', mean minus reference ' + fmt(r.estimate - base.estimate)) +
        '.',
    ),
    ...comparisonNotes(rows),
    'Intervals describe individual means (2,000 resamples, seed 42). Participant overlap is unknown. No between-group inference.',
  ].join('\n')
}

export function plotDomain(rows: VerifiedMean[], coverage: boolean) {
  if (coverage) return [0, 100]
  const points = rows.flatMap((r) => [r.estimate, ...(r.interval95 ?? [])])
  const min = Math.min(...points),
    max = Math.max(...points)
  const pad =
    max === min
      ? Math.abs(min) * 0.1 || 1
      : Math.max((max - min) * 0.1, Math.max(Math.abs(max), Math.abs(min)) * Number.EPSILON * 4)
  return [min - pad, max + pad]
}

export function plotTicks(low: number, high: number) {
  const target = (high - low) / 5
  const scale = 10 ** Math.floor(Math.log10(target))
  const step = [1, 2, 2.5, 5, 10].find((n) => n * scale >= target)! * scale
  const first = Math.ceil(low / step)
  return Array.from({ length: 6 }, (_, i) => (first + i) * step).filter(
    (t) => t >= low && t <= high,
  )
}
