import type { Dataset } from './dataset'
import { csvCell } from './csv.ts'

export type MissingRule = 'blank' | 'common'
export type Method = 'numeric' | 'categorical'

export function isMissing(value: string, rule: MissingRule) {
  return value === '' || (rule === 'common' && /^(na|n\/a|null)$/i.test(value))
}

// Require unambiguous decimal notation and bound precision and range before arithmetic.
export function measurement(value: string) {
  return boundedMeasurement(value, 15)
}

export function boundedMeasurement(value: string, precision: 15 | 17) {
  if (value.length > 64) return null
  if (!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(value)) return null
  const digits = value
    .split(/[eE]/)[0]
    .replace(/[+.\-]/g, '')
    .replace(/^0+|0+$/g, '')
  const number = Number(value)
  if (
    digits.length > precision ||
    Math.abs(number) > 1e100 ||
    (digits.length && Math.abs(number) < 1e-100)
  )
    return null
  return number
}

export function profile(table: Dataset, rule: MissingRule) {
  return table.columns.map((name, index) => {
    let missing = 0
    let invalid = 0
    let leadingZero = false
    const examples: string[] = []
    const invalidRows: number[] = []
    const categories = new Set<string>()
    table.rows.forEach((row, i) => {
      const value = row[index]
      if (isMissing(value, rule)) {
        missing++
        return
      }
      if (!categories.has(value) && examples.length < 3) examples.push(value)
      categories.add(value)
      if (/^0\d/.test(value)) leadingZero = true
      if (measurement(value) === null) {
        invalid++
        if (invalidRows.length < 5) invalidRows.push(i + 1)
      }
    })
    return {
      name,
      index,
      missing,
      invalid,
      invalidRows,
      leadingZero,
      examples,
      distinct: categories.size,
    }
  })
}

// Neumaier compensated sum reduces cancellation for observations of differing magnitude.
export function sum(values: number[]) {
  let result = 0
  let correction = 0
  for (const value of values) {
    const next = result + value
    correction +=
      Math.abs(result) >= Math.abs(value) ? result - next + value : value - next + result
    result = next
  }
  return result + correction
}

export function statistics(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const n = sorted.length
  if (!n) throw Error('Choose a column with observed values.')
  function quantile(p: number) {
    const position = p * (n - 1)
    const a = sorted[Math.floor(position)]
    const b = sorted[Math.ceil(position)]
    const fraction = position % 1
    return a === b ? a : a * (1 - fraction) + b * fraction
  }
  const mean = sorted[0] === sorted[n - 1] ? sorted[0] : sum(sorted) / n
  const offsets = sorted.map((value) => value - mean)
  const squared = sum(offsets.map((d) => d * d)) - sum(offsets) ** 2 / n
  return {
    mean,
    sampleSD: n > 1 ? Math.sqrt(Math.max(0, squared) / (n - 1)) : null,
    min: sorted[0],
    q1: quantile(0.25),
    median: quantile(0.5),
    q3: quantile(0.75),
    max: sorted[n - 1],
  }
}

type Group = { rows: number[] } & (
  | { kind: 'interval'; lower: number; upper: number; inclusive: boolean }
  | { kind: 'category'; value: string }
  | { kind: 'missing' }
)

function intervals(values: number[], rows: number[]): Group[] {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const count = Math.min(12, Math.ceil(Math.log2(values.length) + 1))
  const edges = [min]
  for (let i = 1; i < count; i++) {
    const edge = min + ((max - min) * i) / count
    if (edge > edges.at(-1)! && edge < max) edges.push(edge)
  }
  edges.push(max)
  const groups: Group[] = edges.slice(1).map((upper, i) => ({
    kind: 'interval',
    lower: edges[i],
    upper,
    inclusive: upper === max,
    rows: [],
  }))
  values.forEach((value, i) => {
    const bin = edges.findIndex((edge, j) => j > 0 && value < edge)
    groups[bin < 0 ? groups.length - 1 : bin - 1].rows.push(rows[i])
  })
  return groups
}

export function analyze(
  table: Dataset,
  index: number,
  method: Method,
  rule: MissingRule,
  unit: string,
) {
  if (!Number.isInteger(index) || !table.columns[index]) throw Error('Choose a column.')
  const missing: number[] = []
  const observed: number[] = []
  const values: number[] = []
  const categories = new Map<string, number[]>()
  table.rows.forEach((row, i) => {
    const text = row[index]
    if (isMissing(text, rule)) {
      missing.push(i + 1)
      return
    }
    observed.push(i + 1)
    if (method === 'numeric') {
      const value = measurement(text)
      if (value === null) throw Error('Check the numeric format in data row ' + (i + 1) + '.')
      values.push(value)
    } else {
      if (!categories.has(text)) categories.set(text, [])
      categories.get(text)!.push(i + 1)
    }
  })
  if (!observed.length) throw Error('Choose a column with observed values.')
  if (categories.size > 30) throw Error('Choose a column with at most 30 distinct categories.')
  const groups: Group[] =
    method === 'numeric'
      ? intervals(values, observed)
      : [...categories]
          .map(([value, rows]) => ({ kind: 'category' as const, value, rows }))
          .sort((a, b) => b.rows.length - a.rows.length)
  if (missing.length) groups.push({ kind: 'missing', rows: missing })
  const report = {
    version: 'solvio-descriptive-1',
    input: {
      sha256: table.sha256,
      delimiter: table.delimiter,
      rows: table.rows.length,
      columns: table.columns.length,
    },
    column: {
      name: table.columns[index],
      position: index + 1,
      unit: method === 'numeric' ? unit.trim() : '',
    },
    method,
    missingRule: rule,
    observed: observed.length,
    missing: missing.length,
    statistics: method === 'numeric' ? statistics(values) : null,
    distribution: groups.map(({ rows, ...group }) => ({ ...group, count: rows.length })),
  }
  return { report, groups }
}

export type Analysis = ReturnType<typeof analyze>

export function summaryCsv({ report }: Analysis) {
  const { column, input, statistics, distribution } = report
  const header = [
    'column',
    'unit',
    'method',
    'rows',
    'observed',
    'missing',
    'missing_rule',
    'mean',
    'sample_sd',
    'min',
    'q1',
    'median',
    'q3',
    'max',
    'group',
    'category',
    'lower_inclusive',
    'upper',
    'upper_inclusive',
    'count',
    'input_sha256',
    'version',
  ]
  const rows = distribution.map((group) => [
    column.name,
    column.unit,
    report.method,
    input.rows,
    report.observed,
    report.missing,
    report.missingRule,
    statistics?.mean ?? null,
    statistics?.sampleSD ?? null,
    statistics?.min ?? null,
    statistics?.q1 ?? null,
    statistics?.median ?? null,
    statistics?.q3 ?? null,
    statistics?.max ?? null,
    group.kind,
    group.kind === 'category' ? group.value : '',
    ...(group.kind === 'interval'
      ? [group.lower, group.upper, String(group.inclusive)]
      : ['', '', '']),
    group.count,
    input.sha256,
    report.version,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
