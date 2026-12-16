import type { Turn } from './api'
import type { SavedResult } from './chartRecall'
import { headerUnit } from './measurementChecks.ts'
import { visitTimes } from './measurementPlan.ts'
import { identifier } from './adaptiveAnalysis.ts'
import {
  baselineLabel,
  checkPlan,
  coverage,
  index,
  schema,
  type Field,
  type Plan,
} from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement } from './descriptive.ts'

export const walkingQuestion =
  'Plot the correlation between baseline walking distance and week 8 walking distance.'

export const explanations = {
  summary: 'Summarize the distribution of one measurement using observed values.',
  counts: 'Count rows by category and show missing labels separately.',
  scatter:
    'Estimate Pearson and Spearman correlations on complete pairs. This measures association, not change over time.',
  groups:
    'Compare observed values by group. Missing group labels are shown separately. No significance test.',
  followup:
    'Compare baseline distributions by follow-up availability. This cannot explain why follow-up is missing.',
}

export function investigationFields(table: Dataset) {
  return schema(table).filter((f) => f.kind !== 'empty' && !identifier(f.label))
}

export function selectedFields(fields: Field[]) {
  return fields.filter((f) => f.label.trim()).map((f) => ({ ...f, label: f.label.trim() }))
}

export function checkInvestigationPlan(
  table: Dataset,
  fields: Field[],
  plan: Plan,
  question: string,
) {
  const issue = checkPlan(table, plan)
  if (issue) return issue
  const x = fields.find((f) => f.id === plan.x)
  const y = fields.find((f) => f.id === plan.y)
  if (!x || (plan.y && !y)) return 'Choose columns from the reviewed list.'
  if (
    (plan.operation !== 'counts' && x.kind !== 'number') ||
    ((plan.operation === 'scatter' || plan.operation === 'followup') && y?.kind !== 'number')
  )
    return 'Choose numeric measurements. Check text labels and coded identifiers.'
  // Check the real headers even when the model saw only temporary labels.
  for (const [label, unit] of [
    [x.label, plan.unit],
    [y?.label, plan.yUnit],
  ]) {
    if (!label || !unit?.trim()) continue
    const original = headerUnit(label)
    if (original && original !== unit.trim())
      return 'The unit conflicts with the column header. Leave it blank to keep the original. Solvio cannot convert units here.'
  }
  const requested = visitTimes(question)
  const mapped = visitTimes(x.label + ' ' + (y?.label ?? ''))
  if (requested.length && mapped.some((time) => !requested.includes(time)))
    return 'The selected visit differs from the analysis question. Check the time points.'
  if (plan.operation === 'followup' && y && baselineLabel(y.label))
    return 'A baseline column is mapped to follow-up. Check the visit order.'
  if (plan.operation === 'scatter' && plan.y) {
    const i = index(plan.x),
      j = index(plan.y)
    const a = new Set<number>(),
      b = new Set<number>()
    let pairs = 0
    for (const row of table.rows) {
      if (isMissing(row[i], plan.missing) || isMissing(row[j], plan.missing)) continue
      pairs++
      a.add(measurement(row[i])!)
      b.add(measurement(row[j])!)
    }
    if (pairs < 2 || a.size < 2 || b.size < 2)
      return (
        coverage(table, plan) +
        '. Correlation requires two or more complete pairs and variation on both axes.'
      )
  }
  if (plan.operation === 'followup' && plan.y) {
    const followup = index(plan.y)
    const available = new Set(
      table.rows
        .filter((row) => !isMissing(row[index(plan.x)], plan.missing))
        .map((row) => isMissing(row[followup], plan.missing)),
    )
    if (available.size < 2) return 'Both follow-up groups need an observed baseline value.'
  }
  return ''
}

// Every report action, including planning again from a saved chart, uses the
// originating round. Never silently substitute a newer branch for a missing one.
export function investigationOrigins(turns: Turn[], results: SavedResult[], project?: string) {
  const origins = new Map<string, Turn>()
  let latest: Turn | undefined
  for (const turn of turns) {
    if (
      turn.mode === 'investigation' &&
      turn.status === 'complete' &&
      turn.plan.orchestrated &&
      turn.plan.checkpoint === 'approved' &&
      (turn.project_origin ?? undefined) === project
    ) {
      origins.set(turn.id, turn)
      latest = turn
    }
  }
  for (const { turn } of results) {
    const origin = turn.plan.investigationRef ? origins.get(turn.plan.investigationRef) : latest
    if (origin && (turn.project_origin ?? undefined) === project) origins.set(turn.id, origin)
  }
  return origins
}
