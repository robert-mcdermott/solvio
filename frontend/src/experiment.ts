import type { Run } from './LabCompute'

export type ModelChoice = { route: string; version: string; reasoning: string }
export const tests = {
  cap: 'Limit extreme outcomes',
  interior: 'Check the interior predictor range',
  overlap: 'Compare the shared predictor range',
}
export type Experiment = keyof typeof tests
export const stops = {
  stop: 'The model recommended stopping after the verified checks.',
  unavailable: 'The model request did not complete.',
  invalid: 'The response did not select a permitted analysis.',
  policy: 'The selected model or lab allowance was unavailable.',
  interrupted: 'Planning was interrupted. The model request was not repeated.',
  ineligible: 'No eligible experiment remained after the initial checks.',
}
export type Trial = {
  status: keyof typeof stops | 'selected'
  choice: number
  options: { analysis: 'curve' | 'groups'; test: Experiment; signals: string[]; matched: boolean }[]
}

const action =
  /(?:^|[.!?] |(?<=this table) |,? (?:and |then ))(?:(?:can|could|would) you )?(?:please )?(?:use (?:ai|the model) to )?(?:choose|select|plan|propose|design) and (?:run|execute|test) (?:the |an? |any )?(?:additional|further|next|follow[ -]up|alternative) (?:analys[ie]s|checks?|experiments?)(?: (?:in|using|with) (?:R and Python|Python and R))?(?: (?:on|through|using) (?:the )?shared runner)?(?: and (?:revise|update|write) (?:the |a )?report)?[.!?]?$/i

export function experimentGoal(text: string) {
  if (
    text.length > 2000 ||
    /\b(?:without|never|don['’]t|avoid|do not|not yet|only|offline|private|sensitive|no|explain|how to)\b/i.test(
      text,
    )
  )
    return
  const match = action.exec(text.trim().replace(/\s+/g, ' '))
  if (match) return match.input.slice(0, match.index).trim()
}

export function experimentEffects(run: Run, index: number) {
  const step = run.plan.steps[index]
  if (!step.experiment || !run.results[index]) return []
  const source = run.results[step.parent!].output
  const checked = run.results[index].output
  const names =
    step.selection.method === 'groups'
      ? step.levels.flatMap((a, i) => step.levels.slice(i + 1).map((b) => a + ' − ' + b))
      : ['Linear slope']
  const column = step.selection.method === 'groups' ? 0 : 3
  return names.map((name, k) => {
    const original = source.metrics[k][column],
      revised = checked.metrics[k][column]
    const verdict =
      Math.min(Math.abs(original), Math.abs(revised)) <= 1e-12
        ? 'At least one estimate is near zero'
        : Math.sign(original) !== Math.sign(revised)
          ? 'Direction reverses'
          : 'Direction retained'
    return { name, original, revised, verdict }
  })
}

export function cohortExperiment(run: Run) {
  if (!run.plan.comparison) return
  const [a, b] = run.plan.steps.flatMap((s, i) => (s.experiment ? [experimentEffects(run, i)] : []))
  if (!a?.length || !b?.length) return
  const removed: string[] = [],
    persistent: string[] = [],
    added: string[] = [],
    ambiguous: string[] = []
  for (const [i, v] of a.entries()) {
    const w = b[i]
    if (
      Math.min(
        Math.abs(v.original),
        Math.abs(w.original),
        Math.abs(v.revised),
        Math.abs(w.revised),
      ) <= 1e-12
    ) {
      ambiguous.push(v.name)
      continue
    }
    const before = Math.sign(v.original) !== Math.sign(w.original)
    const after = Math.sign(v.revised) !== Math.sign(w.revised)
    if (before) (after ? persistent : removed).push(v.name)
    else if (after) added.push(v.name)
  }
  return (
    [
      removed.length &&
        'The cohorts no longer point in opposite directions for ' +
          removed.join(', ') +
          '. The disagreement is sensitive to this choice.',
      persistent.length &&
        'Opposite directions persist for ' +
          persistent.join(', ') +
          '. This check did not resolve the discrepancy.',
      added.length &&
        'The sensitivity analysis introduced opposing directions for ' + added.join(', ') + '.',
      ambiguous.length &&
        'Near-zero estimates leave the cross-cohort direction unresolved for ' +
          ambiguous.join(', ') +
          '.',
    ]
      .filter(Boolean)
      .join(' ') || 'Cohort directions agree in both comparisons. Magnitudes may still differ.'
  )
}
