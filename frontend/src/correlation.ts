import type { Dataset } from './dataset'
import { csvCell } from './csv.ts'
import { isMissing, measurement, sum, type MissingRule } from './descriptive.ts'

type Point = { x: number; y: number; row: number }

// Subtract a nearby origin first so small differences survive a large shared offset.
// Normalize before calculating the dot product to avoid squaring products of large sums.
function centered(values: number[]) {
  const offsets = values.map((v) => v - values[0])
  const mean = sum(offsets) / values.length
  const deviations = offsets.map((v) => v - mean)
  const norm = Math.sqrt(sum(deviations.map((v) => v * v)))
  return deviations.map((v) => v / norm)
}

function pearson(x: number[], y: number[]) {
  if (x.length === 2) return x[0] < x[1] === y[0] < y[1] ? 1 : -1
  const a = centered(x)
  const b = centered(y)
  const r = sum(a.map((v, i) => v * b[i]))
  return Math.max(-1, Math.min(1, r))
}

// Compute midranks after pairwise deletion, preserving original pair order.
function ranks(values: number[]) {
  const order = values.map((_, i) => i).sort((a, b) => values[a] - values[b])
  const result = new Array<number>(values.length)
  let i = 0
  while (i < order.length) {
    let end = i + 1
    while (end < order.length && values[order[end]] === values[order[i]]) end++
    const rank = (i + 1 + end) / 2
    while (i < end) result[order[i++]] = rank
  }
  return result
}

export function coefficients(points: Point[]) {
  const xs = points.map((p) => p.x),
    ys = points.map((p) => p.y)
  const reason =
    points.length < 2
      ? 'Fewer than two complete pairs.'
      : xs.every((v) => v === xs[0]) || ys.every((v) => v === ys[0])
        ? 'At least one axis is constant among complete pairs.'
        : null
  return {
    pearson: reason ? null : pearson(xs, ys),
    spearman: reason ? null : pearson(ranks(xs), ranks(ys)),
    reason,
  }
}

export function correlate(
  table: Dataset,
  xIndex: number,
  yIndex: number,
  rule: MissingRule,
  xUnit: string,
  yUnit: string,
) {
  if (xIndex === yIndex || ![xIndex, yIndex].every((i) => Number.isInteger(i) && table.columns[i]))
    throw Error('Choose two different numeric columns.')
  const points: Point[] = []
  const excluded = {
    missingXOnly: [] as number[],
    missingYOnly: [] as number[],
    missingBoth: [] as number[],
  }
  table.rows.forEach((row, i) => {
    function read(index: number) {
      if (isMissing(row[index], rule)) return null
      const value = measurement(row[index])
      if (value === null)
        throw Error(
          'Check the numeric format in ' + table.columns[index] + ' at data row ' + (i + 1) + '.',
        )
      return value
    }
    const x = read(xIndex),
      y = read(yIndex)
    if (x === null && y === null) excluded.missingBoth.push(i + 1)
    else if (x === null) excluded.missingXOnly.push(i + 1)
    else if (y === null) excluded.missingYOnly.push(i + 1)
    else points.push({ row: i + 1, x, y })
  })
  const report = {
    version: 'solvio-correlation-1',
    input: {
      sha256: table.sha256,
      delimiter: table.delimiter,
      rows: table.rows.length,
      columns: table.columns.length,
    },
    column: { name: table.columns[xIndex], position: xIndex + 1, unit: xUnit.trim() },
    yColumn: { name: table.columns[yIndex], position: yIndex + 1, unit: yUnit.trim() },
    missingRule: rule,
    observed: points.length,
    missing: table.rows.length - points.length,
    missingXOnly: excluded.missingXOnly.length,
    missingYOnly: excluded.missingYOnly.length,
    missingBoth: excluded.missingBoth.length,
    ...coefficients(points),
  }
  return { report, points, excluded }
}

export type Correlation = ReturnType<typeof correlate>

export function correlationCsv(r: Correlation['report']) {
  const header = [
    'x',
    'x_unit',
    'y',
    'y_unit',
    'rows',
    'complete_pairs',
    'missing_pairs',
    'missing_x_only',
    'missing_y_only',
    'missing_both',
    'pearson_r',
    'spearman_rho',
    'unavailable_reason',
    'missing_rule',
    'input_sha256',
    'version',
  ]
  const row = [
    r.column.name,
    r.column.unit,
    r.yColumn.name,
    r.yColumn.unit,
    r.input.rows,
    r.observed,
    r.missing,
    r.missingXOnly,
    r.missingYOnly,
    r.missingBoth,
    r.pearson,
    r.spearman,
    r.reason,
    r.missingRule,
    r.input.sha256,
    r.version,
  ]
  return [header, row].map((cells) => cells.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
