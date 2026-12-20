import { snapshot } from './resultSummary.ts'
import type { WorkflowRecord } from './workflowHistory.ts'
import { operations } from './dataPlans.ts'

type Series = {
  version: string
  total: number
  synthetic: boolean
  steps: { measure: string; observed: number }[]
}
export type CoverageFigure = {
  kind: 'coverage'
  missing: 'blank' | 'common'
  series: [Series, Series]
}

export function coverageFigure(
  before: WorkflowRecord,
  after: WorkflowRecord,
  previous: string,
  current: string,
): CoverageFigure {
  function series(record: WorkflowRecord, version: string): Series {
    return {
      version,
      total: record.rows,
      synthetic: record.synthetic,
      steps: record.plan.steps.map(({ operation, x, y }, i) => ({
        measure:
          operations[operation] +
          ' · ' +
          record.labels[x] +
          (operation === 'scatter' && y ? ' + ' + record.labels[y] : ''),
        observed: record.estimates[i].n,
      })),
    }
  }
  return {
    kind: 'coverage',
    missing: before.plan.steps[0].missing,
    series: [series(before, previous), series(after, current)],
  }
}

export function coveragePoints(f: CoverageFigure) {
  return f.series[0].steps.flatMap((_, i) =>
    f.series.map(({ steps, version, total, synthetic }) => {
      const { measure, observed } = steps[i]
      const value = (100 * observed) / total
      const label = 'Step ' + (i + 1) + ' · ' + version
      const detail =
        (synthetic ? 'Synthetic · ' : '') +
        measure +
        ' · ' +
        observed +
        '/' +
        total +
        ' observed · ' +
        (total - observed) +
        ' missing'
      return { label, detail, value, observed, total, version, measure, synthetic }
    }),
  )
}

export function coverageSummary(f: CoverageFigure, savedVersions = false) {
  const points = coveragePoints(f)
  return snapshot(
    'Workflow coverage',
    'Observed rows (%)',
    points,
    [
      ...(savedVersions ? ['From saved workflow estimates. Verify each version by replaying its original file.'] : []),
      'Descriptive coverage only. Files may overlap. Do not pool denominators or infer causes of missingness.',
      'Scatter uses complete pairs. Grouped and follow-up steps count observed primary measurements regardless of label or follow-up availability.',
      f.missing === 'blank'
        ? 'Blanks only treated as missing.'
        : 'Blanks, NA, N/A and NULL treated as missing.',
      ...points.map((p) => p.label + ' · ' + p.detail),
    ],
    f.series.some((s) => s.synthetic),
  )
}
