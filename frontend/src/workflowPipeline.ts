import { modelReferences } from './adjustedCohorts.ts'
import { experimentGoal } from './experiment.ts'
import type { Snapshot } from './resultSummary.ts'
import { isMissing } from './descriptive.ts'
import type { Dataset } from './dataset.ts'
import { index, schema } from './dataPlans.ts'
import { reproduce } from './chatReplay.ts'
import type { GeneratedGoal } from './generatedAnalysis.ts'
import { localExploration } from './exploration.ts'

export type Stage = {
  label: string
  analysis: GeneratedGoal
  rows: number
  adjusted?: { labels: string[]; reference: number[][] }
}
export type Pipeline = {
  models?: () => ReturnType<typeof modelReferences>
  stages: Stage[]
  step: number
  previous?: string
}

// Match execution requests only. A named file belongs to the initial analysis.
export function runnerAlternativeRequest(text: string) {
  // Unadjusted sensitivity jobs cannot answer questions about covariates.
  if (
    /\b(?:confounding|confounders?|interactions?|effect modification|missing (?:data|values|measurements))\b/i.test(
      text,
    )
  )
    return false
  if (experimentGoal(text) === '') return true
  const q = text
    .trim()
    .replace(/\s+/g, ' ')
    .replace(
      /\b(?:in |using |with )?(?:r|python)(?: (?:and|or) (?:python|r))? (?=analys[ie]s\b)/i,
      '',
    )
  return (
    !/@|\b(?:without|never|don['’]t|avoid|do not|no sharing|explain|how to|only|instead|literature|new (?:data|file)|different (?:data|file)|new cohort|another (?:cohort|dataset)|no (?:runner|execution)|not yet)\b/i.test(
      q,
    ) &&
    /^(?:(?:can|could|would) you )?(?:please )?(?:(?:generate|propose|plan) and )?(?:check|try|test|execute|run|perform|compare|investigate|verify|tell me|show me|follow[ -]up(?: on)?|explore)\b/i.test(
      q,
    ) &&
    /\b(?:(?:unexpected|surprising|conflicting|contradictory) (?:findings|patterns|results)|(?:robust|alternative|other|sensitivity) (?:analys[ie]s|models?|methods?|checks?|tests?|approach(?:es)?)|which (?:findings|conclusions|results) (?:hold up|are robust))\b/i.test(
      q,
    )
  )
}

export function labInvestigationRequest(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?(?:investigate|check (?:the )?(?:robustness|sensitivity) of|stress[- ]test) (?:these|the|my|our) (?:results|findings|comparisons)(?:,? (?:and |then )(?:write|prepare|create|generate) (?:a )?(?:(?:scientific|research|reproducible) )?report)?[?.!]?$/i.test(
    text.trim().replace(/\s+/g, ' '),
  )
}

export function adjustedVerificationRequest(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?(?:independently )?(?:check|verify|reproduce|refit|rerun)(?: (?:these|the|this|our|my|both))?(?: (?:analysis|results?|estimates?|findings|models?|comparison|cohorts?|fits?))? (?:in|using|with) R(?: (?:on|using) (?:the )?shared runner)?[?.!]?$/i.test(
    text.trim().replace(/\s+/g, ' '),
  )
}

export function pipelineRequest(text: string) {
  return /^(?:(?:can|could|would) you )?(?:please )?(?:run|perform|do|start|fit) (?:the |these |some )?(?:follow[- ]?up (?:analyses|models|checks|tests)|model checks|statistical follow[- ]?ups) (?:in|using|with) (?:python and r|r and python)[?.!]?$/i.test(
    text.trim().replace(/\s+/g, ' '),
  )
}

// Derive a bounded sequence from the reproduced workflow. Only a declared
// outcome can orient regression. Never infer direction from the correlation.
export async function planPipeline(
  table: Dataset,
  saved: Snapshot,
  second?: Dataset,
): Promise<Pipeline> {
  const settings = saved.run?.settings
  if (settings?.kind === 'adjustedCohorts' && settings.plan.checks && second) {
    const rebuilt = await reproduce(table, saved, second)
    if (rebuilt.kind !== 'adjustedCohorts') throw Error('Expected an adjusted comparison.')
    const plan = settings.plan
    return {
      step: 0,
      models: () => modelReferences(table, second, plan, rebuilt.report),
      stages: [table, second].map((data, i) => {
        const cols = (i ? plan.second : plan.first).map((key) => index(key))
        return {
          label: 'Verify adjusted cohort ' + (i ? 'B' : 'A'),
          analysis: { terms: [], verifyR: true },
          rows: data.rows.filter((row) =>
            cols.slice(0, 2).every((j) => !isMissing(row[j], 'common')),
          ).length,
          adjusted: { labels: cols.map((j) => data.columns[j]), reference: plan.checks![i] },
        }
      }),
    }
  }
  if (settings?.kind === 'workflowComparison' && settings.plan.investigation && second) {
    await reproduce(table, saved, second)
    return {
      step: 0,
      stages: [
        ...stagesFor(table, settings.plan.first.steps),
        ...stagesFor(second, settings.plan.second.steps),
      ],
    }
  }
  if (
    settings?.kind !== 'workflow' ||
    !settings.sharedRows ||
    settings.checks?.length ||
    saved.run?.files?.length !== 1
  )
    throw Error('Choose one saved workflow with a named outcome.')
  const verified = await reproduce(table, saved)
  if (verified.kind !== 'workflow') throw Error('Reproduce a descriptive workflow first.')
  return { stages: stagesFor(table, verified.plan.steps), step: 0 }
}

function stagesFor(table: Dataset, steps: import('./tableWorkflow').WorkflowPlan['steps']) {
  const target = steps[0]
  if (target.operation !== 'summary')
    throw Error(
      'Start the workflow with a numeric summary of the outcome so the model direction is clear.',
    )
  const stages: Stage[] = []
  const fields = schema(table)
  const outcome = table.columns[index(target.x)]
  for (const [i, step] of steps.entries()) {
    if (step.operation === 'summary' || step.operation === 'counts') continue
    if (
      !step.y ||
      (step.operation === 'groups'
        ? step.x !== target.x
        : step.operation !== 'scatter' || ![step.x, step.y].includes(target.x))
    )
      throw Error(
        'All comparison and plot steps must use the first measurement. Separate unrelated outcomes first.',
      )
    const other = table.columns[index(step.x === target.x ? step.y : step.x)]
    const groups = step.operation === 'groups'
    const label = groups
      ? 'Compare ' + outcome + ' by ' + other
      : 'Compare linear and quadratic fits for ' + outcome + ' on ' + other
    const analysis: GeneratedGoal = {
      terms: [],
      verifyR: true,
      explore: { method: groups ? 'groups' : 'curve', names: [outcome, other] },
    }
    if (stages.some((s) => s.label === label))
      throw Error('Remove duplicate comparisons before fitting models.')
    try {
      const fit = localExploration(analysis.explore!, fields, table, true)
      if (fit.labels[0] !== outcome || fit.labels[1] !== other)
        throw Error('The column mapping changed.')
      stages.push({ label, analysis, rows: fit.selection.included })
    } catch (e) {
      throw Error('Step ' + (i + 1) + ' · ' + (e as Error).message + ' No container jobs started.')
    }
  }
  if (!stages.length) throw Error('Add a group comparison or a scatter plot to the workflow first.')
  return stages
}
