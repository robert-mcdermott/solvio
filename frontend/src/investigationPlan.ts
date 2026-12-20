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
  localPlan,
  schema,
  type Field,
  type Plan,
} from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement, profile } from './descriptive.ts'

export const walkingQuestion =
  'Plot the correlation between baseline walking distance and week 8 walking distance.'

export const walkingWorkflowQuestion =
  'Summarize week 8 walking distance, then plot the correlation between baseline walking distance and week 8 walking distance.'

export function localInvestigationWorkflow(question: string, fields: Field[]) {
  // Keep "correlate A and B" together. Only split prose at a new analysis request.
  const clauses = question
    .split(
      /[;\n]+|(?:[,.]|\band\b|\bthen\b)\s*(?:(?:and\s+)?then\s+|and\s+)?(?=(?:summari[sz]e|summary|compare|comparison|counts?|scatter|plot|graph|correlate|correlation|check)\b)/i,
    )
    .map((c) => c.trim())
    .filter(Boolean)
  if (clauses.length < 2 || clauses.length > 4)
    throw Error(
      'Describe two to four steps. Separate them with semicolons or put each on a new line.',
    )
  const steps: Plan[] = []
  for (const clause of clauses) {
    const { plan } = localPlan(clause, fields, steps.at(-1))
    steps.push(plan)
  }
  if (steps.some((step) => step.missing === 'common')) {
    if (/\bblanks? only\b/i.test(question))
      throw Error('Choose one missing-value rule for all steps.')
    steps.forEach((step) => (step.missing = 'common'))
  }
  return {
    steps,
    focus: Math.max(
      0,
      steps.findIndex((s) => s.operation === 'scatter' || s.operation === 'followup'),
    ),
  }
}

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
  columns = profile(table, plan.missing),
) {
  const issue = checkPlan(table, plan, columns)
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

export function investigationScope(
  table: Dataset,
  fields: Field[],
  labels: Field[],
  question: string,
) {
  return {
    labels,
    validate(step: Plan, previous: Plan[], columns: ReturnType<typeof profile>) {
      const issue = checkInvestigationPlan(table, fields, step, question, columns)
      if (issue) return issue
      for (const [id, unit] of [
        [step.x, step.unit],
        [step.y, step.yUnit],
      ]) {
        if (!id || !unit?.trim()) continue
        for (const prior of previous) {
          const old = prior.x === id ? prior.unit : prior.y === id ? prior.yUnit : ''
          if (old.trim() && old.trim() !== unit.trim())
            return 'Use the same unit for this column in every step. No values are converted.'
        }
      }
      return ''
    },
  }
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

// Keep the latest revision of each distinct source, in conversation order.
export function expressionCohorts(choices: SavedResult[]) {
  const seen = new Set<string>()
  return [...choices]
    .reverse()
    .filter(({ source }) => {
      const { figure, run } = source
      if (
        figure?.kind !== 'volcano' ||
        !figure.pathways ||
        run?.settings.kind !== 'expression' ||
        seen.has(run.input)
      )
        return false
      seen.add(run.input)
      return true
    })
    .reverse()
}

// Only intercept a comparison when the user points back to their own results.
export function expressionComparisonRequest(text: string) {
  const q = text.toLowerCase().trim().replace(/\s+/g, ' ')
  if (/\b(?:new data|do not|don['’]t|except|excluding|without|instead of)\b/.test(q)) return false
  if (
    /^(?:(?:can|could|would) you )?(?:please )?(?:interpret|investigate|explain|reconcile|compare|draft|write|why)\b/.test(q) &&
    /\b(?:my|our|these|both|saved|those|this chat)\b/.test(q) &&
    /\b(?:cohorts|datasets|cross[- ]cohort)\b/.test(q) &&
    /\b(?:expression|pathways?|enrichment|gene effects?|genes?)\b/.test(q) &&
    /\b(?:interpret|disagree\w*|differences?|differ|discordan\w*|mixed signs|conflict\w*|discussion|reconcile)\b/.test(q)
  ) return true
  return (
    /^(?:(?:can|could|would) you )?(?:please )?(?:compare|contrast|which|what|show|how do)\b/.test(
      q,
    ) &&
    /\b(?:pathways?|enrichment|gene effects?|gene expression|genes?)\b/.test(q) &&
    /\b(?:compare|contrast|shared|common|agree|differ|overlap|across|between)\b/.test(q) &&
    /\b(?:my|our|these|both|saved|those|this chat)\b/.test(q) &&
    /\b(?:cohorts|datasets|results|analyses|tables|plots|studies)\b/.test(q) &&
    !/\b(?:papers?|literature|pubmed|published|publications?|search|investigate)\b/.test(
      q,
    )
  )
}

// Only assemble existing work. Leave requests for new research or advice to the agent.
export function reportRequest(text: string) {
  const q = text.toLowerCase().trim().replace(/\s+/g, ' ')
  const action =
    /^(?:(?:can|could|would) you )?(?:please )?(?:create|make|prepare|generate|compile|export|build|write|put|turn|combine|draft|show|give)\s+/.exec(
      q,
    )
  if (!action || !/\breport\b/.test(q)) return
  const bare =
    /^(?:me )?(?:(?:an?|the|my|our) )?(?:(?:analysis|research|cited|investigation) )?report[.?!]?$/.test(
      q.slice(action[0].length),
    )
  if (
    (!bare &&
      !/\b(?:results?|analys[ie]s|outcomes?|endpoints?|charts?|figures?|plots?|investigation|findings|this chat)\b/.test(
        q,
      )) ||
    /\b(?:search|find|investigate|new data|report (?:about|on) (?!my |these |our |the saved )|do not|don't|except|excluding)\b/.test(
      q,
    )
  )
    return
  return {
    figures:
      /\b(?:figures?|charts?|plots?)\b/.test(q) &&
      !/\b(?:without|no|omit|exclude|summary only)\b/.test(q),
    evidence:
      /\b(?:citations?|cited|references?|literature|evidence|investigation|sources?)\b/.test(q) &&
      !/\b(?:without|no|omit|exclude) (?:any )?(?:citations?|references?|evidence|sources?)\b/.test(
        q,
      ),
    latest: /\b(?:latest|last|most recent) (?:saved )?(?:result|analysis|chart|figure|plot)\b/.test(
      q,
    ),
  }
}
