import { csvCell } from './csv.ts'
import { compareMeasures, type WorkflowRecord } from './workflowHistory.ts'

type Version = { version: number; snapshot: WorkflowRecord }

export function workflowComparison(previous: Version, selected: Version) {
  // Export only analysis inputs and aggregates. Do not serialize project objects.
  const versions = [previous, selected].sort((a, b) => a.version - b.version)
  const [before, after] = versions.map((v) => v.snapshot)
  const records = after.plan.steps.flatMap((_, i) =>
    compareMeasures(after, i, before).flatMap((row) =>
      versions.map(({ version, snapshot }, j) => {
        const step = snapshot.plan.steps[i]
        const value = j === 0 ? row.previous : row.current
        return {
          version,
          step: i + 1,
          operation: step.operation,
          x: snapshot.labels[step.x],
          xUnit: step.unit,
          y: step.y ? snapshot.labels[step.y] : '',
          yUnit: step.yUnit,
          missingRule: step.missing,
          rows: snapshot.rows,
          metric: row.metric,
          status: value === undefined ? 'absent' : value === null ? 'unavailable' : 'reported',
          value: value ?? null,
          synthetic: snapshot.synthetic ? 'yes' : 'no',
          inputSHA256: snapshot.input,
          outputSHA256: snapshot.output,
        }
      }),
    ),
  )
  return {
    schemaVersion: 'solvio.workflow-comparison.v1',
    scope:
      'Saved browser estimates. Replay each version with the matching original file to verify. Compare definitions and units before interpreting differences. No between-cohort test was performed.',
    missingRules: { blank: 'Blanks only', common: 'Blanks, NA, N/A and NULL' },
    statuses: {
      absent: 'Metric or category absent in this run',
      unavailable: 'Statistic could not be calculated',
      reported: 'Saved numeric value, including zero',
    },
    records,
  }
}

export function comparisonCSV(comparison: ReturnType<typeof workflowComparison>) {
  const rows = comparison.records
  return [Object.keys(rows[0]), ...rows.map((row) => Object.values(row))]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}
