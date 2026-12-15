import type { Dataset } from './dataset.ts'
import { isMissing, measurement } from './descriptive.ts'

export type MeasurementItem = {
  id: string
  title: string
  series: string
  version: number
  rows: number
  operation: 'nf-mean'
}
export type MeasurementData = { column: string; unit: string; values: (number | null)[] }

export function selectedValues(table: Dataset, column: string) {
  const index = table.columns.indexOf(column)
  if (index < 0) throw Error('Select one measurement column.')
  if (table.rows.length > 2000) throw Error('Use at most 2,000 rows.')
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
  if (values.filter((n) => n !== null).length < 2)
    throw Error('Include at least two observed values.')
  return values
}

export function measurementRequest(text: string) {
  return /^(?:please )?(?:(?:can|could|would) you )?(?:open|run|start|reuse|review) (?:a |my |our |the )?(?:project measurement|cohort mean|measurement|project) workflow(?: (?:with|on) (?:my |a |our )?(?:data|table|csv|tsv))?[.!?]*$/i.test(
    text.trim(),
  )
}
