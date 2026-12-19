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
  estimate: number
  interval95: [number, number] | null
}

// The original plot includes individual measurements. Only project the aggregates.
export function intervalFigure(run: Run, measure: string): IntervalFigure {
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
    estimate,
    interval95,
  }
}

export const intervalLabels = ['Estimate and interval', 'Sample and method']
export function intervalFocus(f: IntervalFigure, index: number) {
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
  return { index, label: intervalLabels[index], detail }
}
