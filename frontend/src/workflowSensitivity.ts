import { coefficients } from './correlation.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement, statistics } from './descriptive.ts'
import type { WorkflowResults } from './tableWorkflow.ts'

type Report = WorkflowResults[number]['report']

// A missing group label is its own group. Only the measured value is required
// unless another step explicitly counts the labels.
export function contributes(row: string[], report: Report) {
  return (
    !isMissing(row[report.column.position - 1], report.missingRule) &&
    (!('pearson' in report) || !isMissing(row[report.yColumn.position - 1], report.missingRule))
  )
}

export function sharedObservations(table: Dataset, results: WorkflowResults) {
  return table.rows.filter((row) => results.every(({ report }) => contributes(row, report)))
}

// Preserve original labels, even when the shared subset loses an entire
// group. A zero count does not imply a zero mean.
export function sensitivity(table: Dataset, results: WorkflowResults) {
  const rows = sharedObservations(table, results)
  if (results.every(({ report }) => report.observed === rows.length)) return null
  const estimates = results.map(({ report: r }) => {
    if (!rows.length || rows.length === r.observed) return null
    const x = r.column.position - 1
    if ('pearson' in r) {
      const { pearson, spearman } = coefficients(
        rows.map((row, i) => ({
          row: i + 1,
          x: measurement(row[x])!,
          y: measurement(row[r.yColumn.position - 1])!,
        })),
      )
      return { pearson, spearman }
    }
    if ('groups' in r) {
      const groups = r.groups.map(({ value }) => {
        const values = rows
          .filter((row) => {
            const label = row[r.groupBy.position - 1]
            return value === null ? isMissing(label, r.missingRule) : label === value
          })
          .map((row) => measurement(row[x])!)
        return {
          value,
          observed: values.length,
          mean: values.length ? statistics(values).mean : null,
        }
      })
      return { groups }
    }
    if (r.method === 'numeric')
      return { mean: statistics(rows.map((row) => measurement(row[x])!)).mean }
    const counts = r.distribution.flatMap((d) =>
      d.kind === 'category'
        ? [{ value: d.value, count: rows.filter((row) => row[x] === d.value).length }]
        : [],
    )
    return { counts }
  })
  return { rows: rows.length, estimates }
}

const fmt = (value: number | null) =>
  value === null ? 'unavailable' : String(+value.toPrecision(5))
const label = (name: string | null) =>
  name === null ? '(missing label)' : '“' + name.replace(/[\p{Cc}\p{Cf}]/gu, ' ') + '”'
const change = (a: number | null, b: number | null) => fmt(a) + ' → ' + fmt(b)

export function sensitivityNote(
  results: WorkflowResults,
  check: ReturnType<typeof sensitivity>,
  space: number,
) {
  if (!check) return ''
  const { rows, estimates } = check
  const title = 'Missing-data sensitivity · ' + rows + (rows === 1 ? ' shared row' : ' shared rows')
  if (!rows) {
    const note =
      title + '\nNo row contributed to every step. A shared-row comparison is unavailable.'
    return note.length <= space ? note : ''
  }
  const details: string[] = []
  estimates.forEach((s, i) => {
    if (!s) return
    const r = results[i].report
    const prefix = 'Step ' + (i + 1) + ' (n = ' + r.observed + ' → ' + rows + ') · '
    if ('pearson' in r && s.pearson !== undefined && s.spearman !== undefined) {
      const flips = [
        ['Pearson', r.pearson, s.pearson],
        ['Spearman', r.spearman, s.spearman],
      ] as const
      const reversed = flips.filter(
        ([, a, b]) =>
          a !== null &&
          b !== null &&
          Math.abs(a) > 1e-12 &&
          Math.abs(b) > 1e-12 &&
          Math.sign(a) !== Math.sign(b),
      )
      details.push(
        prefix +
          'Pearson ' +
          change(r.pearson, s.pearson) +
          ', Spearman ' +
          change(r.spearman, s.spearman) +
          (s.pearson === null
            ? ' (too few pairs or no variation)'
            : rows === 2
              ? ' (only two pairs)'
              : '') +
          (reversed.length
            ? ' · Sign reversal for ' + reversed.map(([name]) => name).join(' and ')
            : ''),
      )
    } else if ('groups' in r && s.groups) {
      const changes = s.groups.flatMap((g, j) => {
        const before = r.groups[j]
        if (before.observed === g.observed) return []
        return [
          label(g.value) +
            ' (n = ' +
            before.observed +
            ' → ' +
            g.observed +
            ') ' +
            change(before.statistics?.mean ?? null, g.mean),
        ]
      })
      details.push(
        prefix +
          'Group means with fewer observations · ' +
          changes.slice(0, 3).join(', ') +
          (changes.length > 3 ? ' · ' + (changes.length - 3) + ' more in scripts' : ''),
      )
    } else if ('distribution' in r && s.counts) {
      const categories = r.distribution.filter((d) => d.kind === 'category')
      const shifts = s.counts
        .map(({ count, value }, j) => {
          const a = categories[j].count / r.observed,
            b = count / rows
          return { value, a, b, delta: Math.abs(a - b) }
        })
        .sort((a, b) => b.delta - a.delta)
      const top = shifts[0]
      details.push(
        prefix +
          (top.delta === 0
            ? 'Category proportions unchanged'
            : 'Largest change in share · ' +
              label(top.value) +
              ' ' +
              fmt(100 * top.a) +
              '% → ' +
              fmt(100 * top.b) +
              '%'),
      )
    } else if ('statistics' in r && s.mean !== undefined) {
      details.push(prefix + 'Mean ' + change(r.statistics?.mean ?? null, s.mean))
    }
  })
  const caution =
    'The chart uses the original observations. Restricting rows can change the study population and does not rule out missing-data bias.'
  const full = [title, 'Available → shared observations', ...details, caution].join('\n')
  if (full.length <= space) return full
  const compact = [
    title,
    'See the R and Python scripts for estimates on the shared rows.',
    caution,
  ].join('\n')
  return compact.length <= space ? compact : ''
}
