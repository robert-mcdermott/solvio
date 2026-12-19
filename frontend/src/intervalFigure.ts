import type { PairCoverage } from './api'
import type { Run } from './bootstrap'

export type IntervalFigure = {
  kind: 'bootstrap'
  statistic: 'Mean' | 'Median' | 'Mean paired change'
  measure: string
  unit: string
  engine: 'podman' | 'docker' | 'pyodide'
  seed: number
  missing: 'blank' | 'common'
  included: number
  excluded: number
  pairMissing?: PairCoverage
  estimate: number
  interval95: [number, number] | null
}

// The original plot includes individual measurements. Only project the aggregates.
export function intervalFigure(
  run: Run,
  measure: string,
  pairMissing?: PairCoverage,
): IntervalFigure {
  const { seed, unit, missing, operation } = run.selection
  const { included, excluded, estimate, interval95 } = run.output
  return {
    kind: 'bootstrap',
    statistic:
      operation === 'paired_change'
        ? 'Mean paired change'
        : operation === 'bootstrap_mean'
          ? 'Mean'
          : 'Median',
    engine: run.profile.engine ?? 'podman',
    measure,
    unit,
    seed,
    missing,
    included,
    excluded,
    ...(pairMissing && operation === 'paired_change' ? { pairMissing } : {}),
    estimate,
    interval95,
  }
}

export function intervalLabels(f: IntervalFigure) {
  const labels = ['Estimate and interval', 'Sample and method']
  return f.pairMissing ? [...labels, 'Missing pairs'] : labels
}
export function intervalFocus(f: IntervalFigure, index: number) {
  if (index === 2 && f.pairMissing) {
    const { missingBaseline, missingFollowup, missingBoth } = f.pairMissing
    const detail = [
      f.measure,
      f.included + ' of ' + (f.included + f.excluded) + ' complete pairs',
      missingBaseline + ' missing baseline only',
      missingFollowup + ' missing follow-up only',
      missingBoth + ' missing both',
      'Change describes complete pairs only. Reasons for missing visits are unknown.',
    ].join(' · ')
    return { index, label: intervalLabels(f)[index], detail }
  }
  const detail =
    index === 0
      ? f.statistic +
        ' · ' +
        f.measure +
        ' · ' +
        f.estimate +
        ' ' +
        f.unit +
        ' · 95% percentile bootstrap interval ' +
        (f.interval95?.join(' to ') ?? 'collapsed')
      : f.included +
        ' complete · ' +
        f.excluded +
        ' excluded · ' +
        (f.missing === 'blank' ? 'Blanks only' : 'Blanks, NA, N/A, NULL') +
        ' · 2,000 resamples · seed ' +
        f.seed +
        ' · ' +
        f.engine
  return { index, label: intervalLabels(f)[index], detail }
}
