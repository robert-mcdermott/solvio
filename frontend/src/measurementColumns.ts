import type { Dataset } from './dataset'
import { isMissing, measurement } from './descriptive.ts'
export function numericColumn(table: Dataset, column: string, limit = 2000) {
  const index = table.columns.indexOf(column)
  if (index < 0) throw Error('Select one measurement column.')
  if (table.rows.length > limit)
    throw Error('Use at most ' + limit.toLocaleString('en-US') + ' rows.')
  const values = table.rows.map((row, i) => {
    const text = row[index]
    if (isMissing(text, 'common')) return null
    const n = measurement(text)
    if (n === null || Math.abs(n) > 1e12 || (n !== 0 && Math.abs(n) < 1e-12))
      throw Error(
        'Check the measurement in data row ' +
          (i + 1) +
          '. Use a finite decimal, zero or a missing value.',
      )
    return n
  })
  return values
}

export function missingVisit(before: boolean, after: boolean) {
  if (before) return after ? 'missingBoth' : 'missingBaseline'
  return after ? 'missingFollowup' : null
}
