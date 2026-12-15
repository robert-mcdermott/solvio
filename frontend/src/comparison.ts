import { csvCell } from './csv.ts'
import type { Dataset } from './dataset'
import { isMissing, measurement, statistics, type MissingRule } from './descriptive.ts'

const maxGroups = 12
export function groupProblem(count: number) {
  return count < 2 || count > maxGroups
    ? 'Group by a different column with 2 to ' + maxGroups + ' distinct nonmissing labels.'
    : ''
}

export const recorded = 'Follow-up recorded'
export const absent = 'Follow-up missing'

export function followupProblem(missing: number, total: number) {
  return missing === 0 || missing === total
    ? 'Choose a numeric follow-up column with both recorded and missing measurements.'
    : ''
}

export function compare(
  table: Dataset,
  index: number,
  by: number,
  rule: MissingRule,
  unit: string,
  followup = false,
) {
  if (index === by || ![index, by].every((i) => Number.isInteger(i) && table.columns[i]))
    throw Error('Choose two different columns.')
  type Bucket = { rows: number[]; values: number[] }
  const buckets = new Map<string, Bucket>()
  const unlabeled: Bucket = { rows: [], values: [] }
  let observed = 0
  table.rows.forEach((row, i) => {
    let label = row[by]
    if (followup) {
      const missing = isMissing(label, rule)
      if (!missing && measurement(label) === null)
        throw Error(
          'Check the numeric follow-up in data row ' + (i + 1) + '. Review missing markers.',
        )
      label = missing ? absent : recorded
    }
    if (!isMissing(label, rule) && !buckets.has(label)) {
      buckets.set(label, { rows: [], values: [] })
      if (buckets.size > maxGroups) throw Error(groupProblem(buckets.size))
    }
    const group = buckets.get(label) ?? unlabeled
    group.rows.push(i + 1)
    if (isMissing(row[index], rule)) return
    const value = measurement(row[index])
    if (value === null) throw Error('Check the numeric format in data row ' + (i + 1) + '.')
    group.values.push(value)
    observed++
  })
  const problem = followup
    ? followupProblem(buckets.get(absent)?.rows.length ?? 0, table.rows.length)
    : groupProblem(buckets.size)
  if (problem) throw Error(problem)
  if (!observed) throw Error('Choose a column with observed values.')
  const entries: [string | null, Bucket][] = followup
    ? [
        [recorded, buckets.get(recorded)!],
        [absent, buckets.get(absent)!],
      ]
    : [...buckets]
  if (unlabeled.rows.length) entries.push([null, unlabeled])
  const series = entries.map(([value, { rows, values }]) => ({
    value,
    rows,
    observed: values.length,
    missing: rows.length - values.length,
    statistics: values.length ? statistics(values) : null,
  }))
  const report = {
    version: followup ? 'solvio-followup-1' : 'solvio-grouped-1',
    input: {
      sha256: table.sha256,
      delimiter: table.delimiter,
      rows: table.rows.length,
      columns: table.columns.length,
    },
    column: { name: table.columns[index], position: index + 1, unit: unit.trim() },
    groupBy: { name: table.columns[by], position: by + 1 },
    missingRule: rule,
    observed,
    missing: table.rows.length - observed,
    groups: series.map(({ rows, ...group }) => ({ ...group, count: rows.length })),
  }
  return { series, report }
}

export type Comparison = ReturnType<typeof compare>
export type GroupReport = Comparison['report']

export type BoxGroup = {
  count: number
  observed: number
  statistics: Pick<
    NonNullable<GroupReport['groups'][number]['statistics']>,
    'min' | 'q1' | 'median' | 'q3' | 'max'
  > | null
}
export type BoxReport = {
  version: string
  missingRule: MissingRule
  input?: Pick<GroupReport['input'], 'sha256'>
  column: { name: string; unit: string }
  groupBy: { name: string }
  groups: (BoxGroup & { value: string | null })[]
}
export function groupLabel(report: BoxReport) {
  return (report.version === 'solvio-followup-1' ? 'availability of ' : '') + report.groupBy.name
}

// Both means use observed baseline values only, including zero. A missing group mean stays unavailable.
export function followupStats(report: GroupReport) {
  const [withValue, withoutValue] = report.groups
  const difference =
    withValue.statistics && withoutValue.statistics
      ? withoutValue.statistics.mean - withValue.statistics.mean
      : null
  return {
    withValue,
    withoutValue,
    difference,
    percent: (100 * withoutValue.count) / report.input.rows,
  }
}

export function comparisonCsv({
  column,
  groupBy,
  groups,
  input,
  version,
  missingRule,
}: GroupReport) {
  const header = [
    'column',
    'unit',
    version === 'solvio-followup-1' ? 'follow_up_column' : 'group_by',
    'label',
    'missing_label',
    'rows',
    'observed',
    'missing',
    'mean',
    'sample_sd',
    'min',
    'q1',
    'median',
    'q3',
    'max',
    'missing_rule',
    'input_sha256',
    'version',
  ]
  const rows = groups.map(({ value, count, observed, missing, statistics: s }) => [
    column.name,
    column.unit,
    groupBy.name,
    value,
    String(value === null),
    count,
    observed,
    missing,
    s?.mean ?? null,
    s?.sampleSD ?? null,
    s?.min ?? null,
    s?.q1 ?? null,
    s?.median ?? null,
    s?.q3 ?? null,
    s?.max ?? null,
    missingRule,
    input.sha256,
    version,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
