import { id } from './dataPlans.ts'
import { checkParticipants } from './skillCatalog.ts'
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
export type SingleData = { column: string; unit: string; values: (number | null)[] }

export type Pair = [number, number] | 'missingBaseline' | 'missingFollowup' | 'missingBoth'
export type PairedData = {
  baseline: string
  followup: string
  unit: string
  confirmed: boolean
  pairs: Pair[]
  pairDigest?: string
}
export type MeasurementData = SingleData | PairedData

function numericColumn(table: Dataset, column: string) {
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
  return values
}

export function selectedValues(table: Dataset, column: string) {
  const values = numericColumn(table, column)
  if (values.filter((n) => n !== null).length < 2)
    throw Error('Include at least two observed values.')
  return values
}

export function selectedPairs(
  table: Dataset,
  participant: string,
  baseline: string,
  followup: string,
): Pair[] {
  const key = (name: string) => id(table.columns.indexOf(name))
  if (!baseline || !followup || baseline.toLowerCase() === followup.toLowerCase())
    throw Error('Select two distinct visit columns.')
  const error = checkParticipants(table, participant ? key(participant) : '', {
    operation: 'paired_change',
    x: key(baseline),
    y: key(followup),
    missing: 'common',
  })
  if (error) throw Error(error)
  const a = numericColumn(table, baseline),
    b = numericColumn(table, followup)
  return a.map((v, i) => {
    const w = b[i]
    if (v === null || w === null) return missingVisit(v === null, w === null)!
    if (Math.abs(w - v) > 1e12 || (w !== v && Math.abs(w - v) < 1e-12))
      throw Error('Change outside the supported range in data row ' + (i + 1) + '.')
    return [v, w]
  })
}

export function missingVisit(before: boolean, after: boolean) {
  if (before) return after ? 'missingBoth' : 'missingBaseline'
  return after ? 'missingFollowup' : null
}

export function pairCounts(pairs: (Pair | null)[]) {
  return {
    included: pairs.filter((p) => typeof p !== 'string').length,
    missingBaseline: pairs.filter((p) => p === 'missingBaseline').length,
    missingFollowup: pairs.filter((p) => p === 'missingFollowup').length,
    missingBoth: pairs.filter((p) => p === 'missingBoth').length,
  }
}

export function pairedRequest(text: string) {
  return /^(?:please )?(?:(?:can|could|would) you )?(?:open|run|start|review|analyze|analyse|plot|estimate|calculate|compare) (?:a |my |our |the )?(?:paired (?:change|changes|outcomes|measurements|longitudinal analysis)|within[- ]participant changes?|longitudinal analysis)(?: workflow)?(?: (?:with|on) (?:my |a |our )?(?:data|table|csv|tsv))?[.!?]*$/i.test(
    text.trim(),
  )
}

export function measurementRequest(text: string) {
  return (
    pairedRequest(text) ||
    /^(?:please )?(?:(?:can|could|would) you )?(?:open|run|start|reuse|review) (?:a |my |our |the )?(?:project measurement|cohort mean|measurement|project) workflow(?: (?:with|on) (?:my |a |our )?(?:data|table|csv|tsv))?[.!?]*$/i.test(
      text.trim(),
    )
  )
}
