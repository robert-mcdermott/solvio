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

export type PythonPlan = {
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
  const { operation, x, y, missing } = raw as PythonPlan
  const numeric = (key: string | null) => fields.some((f) => f.id === key && f.kind === 'number')
  if (
    typeof operation !== 'string' ||
    !Object.hasOwn(tools, operation) ||
    !['blank', 'common'].includes(missing) ||
    Object.keys(raw).some((k) => !['operation', 'x', 'y', 'missing'].includes(k)) ||
    !numeric(x) ||
    (operation === 'paired_change' ? x === y || !numeric(y) : y !== null)
  )
    throw invalid()
  return { operation, x, y, missing }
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

// Only fixed snippets enter the source. No prompts, field names or cell text.
export function draftSource(operation: PythonPlan['operation']) {
  const paired = operation === 'paired_change'
  const stat = operation === 'bootstrap_median' ? 'median' : 'fmean'
  return `"""Exploratory percentile bootstrap. Requires independent rows.
Input: JSON rows [${paired ? 'before, after' : 'value'}]. Drop incomplete rows. No imputation.
"""
import json
import random
import sys
from statistics import ${stat}, quantiles


def analyze(rows):
    if not all(isinstance(row, list) and len(row) == ${paired ? 2 : 1} for row in rows):
        raise ValueError("Unexpected input shape")
    values = [${paired ? 'after - before for before, after in rows\n              if before is not None and after is not None' : 'value for (value,) in rows if value is not None'}]
    n = len(values)
    if not 2 <= n <= 2000:
        raise ValueError("Expected 2 to 2000 complete rows")
    rng = random.Random(42)
    estimates = [${stat}(rng.choices(values, k=n)) for _ in range(2000)]
    cuts = quantiles(estimates, n=40, method="inclusive")
    return {
        "included": n,
        "excluded": len(rows) - n,
        "estimate": ${stat}(values),
        "interval95": [cuts[0], cuts[-1]] if cuts[0] < cuts[-1] else None,
    }


if __name__ == "__main__":
    print(json.dumps(analyze(json.load(sys.stdin)), allow_nan=False))
`
}

export async function reviewRecord(
  table: Dataset,
  plan: PythonPlan,
  unit: string,
  source: string,
  data: string,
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
        ...plan,
        unit: unit.trim(),
        environment: 'Python 3.12+ standard library',
        resamples: 2000,
        seed: 42,
      },
      edited: source !== draftSource(plan.operation),
      sourceFileSha256: table.sha256,
      scriptSha256: await hash(source),
      inputSha256: await hash(data),
    },
    null,
    2,
  )
}
