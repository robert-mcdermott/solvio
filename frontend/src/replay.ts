import { calculate, checkPlan, id, type Plan } from './dataPlans.ts'
import type { Correlation } from './correlation'
import type { Dataset } from './dataset'
import type { Analysis, Method, MissingRule } from './descriptive'
import type { Comparison } from './comparison'
import type { ColumnWidth } from './figure'

export type FigureSettings = { width: ColumnWidth; palette: 'teal' | 'mono' }
export type Result = Analysis | Comparison | Correlation
type Fields = Record<string, unknown>

export type Replay = {
  name: string
  input: { sha256: string; delimiter: Dataset['delimiter']; rows: number; columns: number }
  column: { name: string; position: number }
  yColumn?: { name: string; position: number; unit: string }
  groupBy?: { name: string; position: number }
  unit: string
  rule: MissingRule
  method: Method
  figure?: FigureSettings
  saved: Fields
}

export function analysisJson(result: Result, figure: FigureSettings) {
  const report =
    'series' in result || 'points' in result ? { ...result.report, figure } : result.report
  return JSON.stringify(report, null, 2) + '\n'
}

function fields(value: unknown): value is Fields {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function positive(value: unknown, max: number): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value > 0 && value <= max
}

function column(value: unknown, count: number) {
  if (
    !fields(value) ||
    !positive(value.position, count) ||
    typeof value.name !== 'string' ||
    !value.name.trim() ||
    value.name.length > 120
  )
    throw Error('The saved column name or position is invalid.')
  return { name: value.name, position: value.position }
}

// Read only known settings. Saved numbers and labels in result arrays are never used to render results.
export async function readReplay(file: File): Promise<Replay> {
  if (!/\.json$/i.test(file.name) || file.size > 2 * 1024 * 1024)
    throw Error('Choose an Analysis JSON file up to 2 MiB.')
  let parsed: unknown
  try {
    parsed = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
  } catch {
    throw Error('Could not read this file as UTF-8 JSON. Choose the original Analysis JSON export.')
  }
  if (
    !fields(parsed) ||
    (parsed.version !== 'solvio-descriptive-1' &&
      parsed.version !== 'solvio-followup-1' &&
      parsed.version !== 'solvio-grouped-1' &&
      parsed.version !== 'solvio-correlation-1')
  )
    throw Error('Unsupported analysis version. Choose a Solvio Analysis JSON export.')

  const { figure, ...saved } = parsed
  const paired = saved.version === 'solvio-correlation-1'
  const grouped = saved.version === 'solvio-grouped-1' || saved.version === 'solvio-followup-1'
  const { input, missingRule: rule } = saved
  if (!fields(input) || typeof input.sha256 !== 'string' || !/^[0-9a-f]{64}$/.test(input.sha256))
    throw Error(
      'This export has no valid SHA-256 fingerprint. Start a new analysis with the original table.',
    )
  if (
    !positive(input.rows, 10000) ||
    !positive(input.columns, 100) ||
    input.rows * input.columns > 100000 ||
    (input.delimiter !== ',' && input.delimiter !== '\t')
  )
    throw Error('Invalid saved table size or delimiter.')
  const selected = column(saved.column, input.columns)
  const groupBy = grouped ? column(saved.groupBy, input.columns) : undefined
  let yColumn: Replay['yColumn']
  if (paired) {
    const y = column(saved.yColumn, input.columns)
    if (
      y.position === selected.position ||
      !fields(saved.yColumn) ||
      typeof saved.yColumn.unit !== 'string' ||
      saved.yColumn.unit.length > 40 ||
      !('pearson' in saved) ||
      !('spearman' in saved)
    )
      throw Error('Invalid correlation settings or incomplete results.')
    yColumn = { ...y, unit: saved.yColumn.unit }
  }
  const method = grouped || paired ? 'numeric' : saved.method
  if (
    !fields(saved.column) ||
    typeof saved.column.unit !== 'string' ||
    saved.column.unit.length > 40 ||
    (method !== 'numeric' && method !== 'categorical') ||
    (rule !== 'blank' && rule !== 'common') ||
    (method === 'categorical' && saved.column.unit !== '') ||
    groupBy?.position === selected.position
  )
    throw Error('Invalid method, grouping, unit or missing-value rule in this export.')
  const results = grouped ? saved.groups : saved.distribution
  if (!paired && (!Array.isArray(results) || !positive(results.length, grouped ? 13 : 31)))
    throw Error('This export is missing its saved distribution or group summaries.')

  let settings: FigureSettings | undefined
  if (figure !== undefined) {
    if (
      (!grouped && !paired) ||
      !fields(figure) ||
      (figure.width !== 85 && figure.width !== 175) ||
      (figure.palette !== 'teal' && figure.palette !== 'mono')
    )
      throw Error('Invalid figure settings in this export.')
    settings = { width: figure.width, palette: figure.palette }
  }
  return {
    name: file.name,
    input: {
      sha256: input.sha256,
      rows: input.rows,
      columns: input.columns,
      delimiter: input.delimiter,
    },
    column: selected,
    yColumn,
    groupBy,
    method,
    rule,
    unit: saved.column.unit,
    figure: settings,
    saved,
  }
}

export function checkInput(table: Dataset, replay: Replay) {
  const { input, column, groupBy, yColumn } = replay
  if (!table.sha256)
    throw Error(
      'SHA-256 is unavailable here. Reopen Solvio on localhost or HTTPS to replay this analysis.',
    )
  if (table.sha256 !== input.sha256)
    throw Error(
      'The file fingerprint differs. Choose the exact original file, including its original line endings.',
    )
  if (
    table.delimiter !== input.delimiter ||
    table.rows.length !== input.rows ||
    table.columns.length !== input.columns ||
    table.columns[column.position - 1] !== column.name ||
    (yColumn && table.columns[yColumn.position - 1] !== yColumn.name) ||
    (groupBy && table.columns[groupBy.position - 1] !== groupBy.name)
  )
    throw Error(
      'The file matches the fingerprint, but its columns or format differ from the saved settings. Check the extension and JSON export.',
    )
}

// Only descend through the freshly computed, bounded report. JSON property order is immaterial.
function difference(fresh: unknown, saved: unknown, path: string): string | undefined {
  if (fresh === saved) return
  if (Array.isArray(fresh)) {
    if (!Array.isArray(saved) || fresh.length !== saved.length) return path
    for (const [i, value] of fresh.entries()) {
      const changed = difference(value, saved[i], path + '[' + i + ']')
      if (changed) return changed
    }
    return
  }
  if (!fields(fresh) || !fields(saved)) return path
  const keys = Object.keys(fresh)
  for (const key of keys) {
    const field = path ? path + '.' + key : key
    if (!Object.hasOwn(saved, key)) return field
    const changed = difference(fresh[key], saved[key], field)
    if (changed) return changed
  }
  if (keys.length !== Object.keys(saved).length) return path || 'report'
}

export function checkReport(result: Result, replay: Replay) {
  const field = difference(result.report, replay.saved, '')
  return { matched: !field, field }
}

export function replayTable(table: Dataset, replay: Replay) {
  checkInput(table, replay)
  const other = replay.yColumn ?? replay.groupBy
  const plan: Plan = {
    operation: replay.yColumn
      ? 'scatter'
      : replay.groupBy
        ? replay.saved.version === 'solvio-followup-1'
          ? 'followup'
          : 'groups'
        : replay.method === 'numeric'
          ? 'summary'
          : 'counts',
    x: id(replay.column.position - 1),
    y: other ? id(other.position - 1) : null,
    unit: replay.unit,
    yUnit: replay.yColumn?.unit ?? '',
    missing: replay.rule,
  }
  const problem = checkPlan(table, plan)
  if (problem) throw Error(problem)
  const result = calculate(table, plan)
  return { plan, figure: replay.figure, result, verification: checkReport(result, replay) }
}
