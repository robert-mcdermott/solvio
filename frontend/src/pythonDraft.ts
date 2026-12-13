import type { ToolVersion } from './api'
import { index, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset'
import { isMissing, measurement, type MissingRule } from './descriptive.ts'
import { hash } from './visits.ts'

export const tools = {
  bootstrap_mean: 'Mean',
  bootstrap_median: 'Median',
  paired_change: 'Mean paired change',
}

export type Figure = 'none' | 'histogram'
export type PythonPlan = {
  figure?: Figure
  operation: keyof typeof tools
  x: string
  y: string | null
  missing: MissingRule
}

export type Suggestion = ToolVersion & {
  plan: PythonPlan
  route: string
  provider: string
  model: string
  reasoning: string
  usage: string
  fields: Field[]
}

export function pythonPlan(raw: unknown, fields: Field[]): PythonPlan {
  const invalid = () => Error('Choose a supported method and distinct numeric columns.')
  if (!raw || typeof raw !== 'object') throw invalid()
  const { operation, x, y, missing, figure } = raw as PythonPlan
  const numeric = (key: string | null) => fields.some((f) => f.id === key && f.kind === 'number')
  if (
    typeof operation !== 'string' ||
    !Object.hasOwn(tools, operation) ||
    !['blank', 'common'].includes(missing) ||
    (figure !== undefined && figure !== 'none' && figure !== 'histogram') ||
    Object.keys(raw).some((k) => !['operation', 'x', 'y', 'missing', 'figure'].includes(k)) ||
    !numeric(x) ||
    (operation === 'paired_change' ? x === y || !numeric(y) : y !== null)
  )
    throw invalid()
  return { operation, x, y, missing, ...(figure === undefined ? {} : { figure }) }
}

export function draftInput(table: Dataset, fields: Field[], plan: PythonPlan) {
  const { x, y, missing } = pythonPlan(plan, fields)
  const columns = y ? [x, y] : [x]
  const rows = table.rows.map((row, i) =>
    columns.map((key) => {
      const text = row[index(key)].trim()
      if (isMissing(text, missing)) return null
      const n = measurement(text)
      if (n === null)
        throw Error('Check the missing rule or numeric value in ' + key + ', row ' + (i + 1) + '.')
      return n
    }),
  )
  const included = rows.filter((row) => !row.includes(null)).length
  if (included < 2 || included > 2000)
    throw Error('Select columns with 2 to 2,000 complete rows. Found ' + included + '.')
  return {
    data: JSON.stringify(rows),
    preview: JSON.stringify(rows.slice(0, 4)),
    included,
    excluded: rows.length - included,
  }
}

// Use the exact same script as the container, with only typed arguments substituted.
export function draftSource(template: string, operation: PythonPlan['operation'], seed = 42) {
  if (!Object.hasOwn(tools, operation) || !Number.isInteger(seed) || seed < 0 || seed > 4294967295)
    throw Error('Choose a supported method and integer seed from 0 to 4294967295.')
  return template.replace('"bootstrap_mean", 42)', '"' + operation + '", ' + seed + ')')
}

export async function reviewRecord(
  table: Dataset,
  plan: PythonPlan,
  unit: string,
  source: string,
  data: string,
  template: string,
  seed: number,
  suggestion?: Suggestion,
) {
  if (!table.sha256 || !source.trim())
    throw Error('Review requires a file fingerprint and a nonempty script.')
  return JSON.stringify(
    {
      version: 1,
      policy: 'draft-only',
      executed: false,
      originalProposal: suggestion && {
        toolId: suggestion.toolId,
        toolVersion: suggestion.toolVersion,
        route: suggestion.route,
        provider: suggestion.provider,
        model: suggestion.model,
        reasoning: suggestion.reasoning,
        plan: suggestion.plan,
      },
      template: {
        operation: plan.operation,
        x: plan.x,
        y: plan.y,
        missing: plan.missing,
        unit: unit.trim(),
        environment: 'Python 3.12+ standard library',
        resamples: 2000,
        seed,
      },
      edited: source !== draftSource(template, plan.operation, seed),
      sourceFileSha256: table.sha256,
      scriptSha256: await hash(source),
      inputSha256: await hash(data),
    },
    null,
    2,
  )
}
