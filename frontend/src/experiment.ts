import type { Run } from './LabCompute'

export type ModelChoice = { route: string; version: string; reasoning: string; iterate?: true }
export const tests = {
  upper_cap: 'Limit high outcomes only',
  lower_cap: 'Limit low outcomes only',
  upper_range: 'Exclude high predictor values only',
  lower_range: 'Exclude low predictor values only',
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
  ineligible: 'No further distinct check met the data and investigation requirements.',
}
export type Trial = {
  status: keyof typeof stops | 'selected'
  choice: number
  options: { analysis: 'curve' | 'groups'; test: Experiment; signals: string[]; matched: boolean }[]
}

const action =
  /(?:^|[.!?] |(?<=this table) |,? (?:and |then ))(?:(?:can|could|would) you )?(?:please )?(?:use (?:ai|the model) to )?(?:choose|select|plan|propose|design) and (?:run|execute|test) (?:the |an? |any )?(?:additional|further|next|follow[ -]up|alternative) (?:analys[ie]s|checks?|experiments?)(?: (?:in|using|with) (?:R and Python|Python and R))?(?: (?:on|through|using) (?:the )?shared runner)?(?: and (?:revise|update|write) (?:the |a )?report)?[.!?]?$/i

const competing =
  /(?:^|[.!?] |(?<=this table) |,? (?:and |then ))(?:(?:can|could|would) you )?(?:please )?(?:(?:use (?:ai|the model) to |autonomously |iteratively ))?(?:(?:formulate|propose|develop|generate) and )?(?:test|investigate|evaluate|check|compare|explore) (?:the |these |possible )?(?:competing|alternative|rival) (?:explanations|hypotheses)(?: for (?:these |the |our )?(?:results|findings|differences|pattern))?(?: (?:in|using|with) (?:R and Python|Python and R))?(?: (?:on|through|using) (?:the )?shared runner)?(?:,? (?:and|then) (?:revise|update|write|explain) (?:(?:the|a|your|our) )?(?:report|conclusions|findings)(?: in chat)?)?[.!?]?$/i

const checkName =
  '(?:(?:potential )?confounding|interactions?|effect modification|missing (?:data|values|measurements)|(?:alternative|different) (?:model specifications|models|specifications))'
const specifications = new RegExp(
  '(?:^|[.!?] |,? (?:and |then ))(?:(?:can|could|would) you )?(?:please )?' +
    '(?:check|investigate|test|explore|assess|compare) (?:for )?' +
    checkName +
    '(?:,? (?:and |or )?' +
    checkName +
    '){1,5}' +
    '(?: and (?:revise|update) (?:the |our )?(?:report|conclusions))?[.!?]?$',
  'i',
)

export function iterativeRequest(text: string) {
  return experimentGoal(text) !== undefined && competing.test(text.trim().replace(/\s+/g, ' '))
}

export function experimentGoal(text: string) {
  return goalBefore(text, action)
}

// Explicit adjustment checks must never become tail checks on a single outcome.
const explanation = new RegExp(
  '(?:^|[.!?] )(?:could|might|can) ' +
    checkName +
    '(?:,? (?:and |or )?' +
    checkName +
    '){0,4} (?:explain|account for|be driving) (?:this|that|it|the (?:association|difference|reversal)|these (?:findings|results|differences))[.!?]?$',
  'i',
)
export function adjustedTrialGoal(text: string) {
  const question = text.trim().replace(/\s+/g, ' ')
  // The narrow question form allows "explain" without treating a request
  // to explain a statistical method as permission to prepare a run.
  if (text.length <= 2000 && !restricted.test(question)) {
    const match = explanation.exec(question)
    if (match && !/\bexplain\b/i.test(question.slice(0, match.index)))
      return question.slice(0, match.index).trim()
  }
  return goalBefore(text, specifications)
}

const restricted =
  /\b(?:without|never|don['’]t|avoid|do not|not yet|only|offline|private|sensitive|no|how to)\b/i
function goalBefore(text: string, suffix: RegExp) {
  if (text.length > 2000 || restricted.test(text) || /\bexplain\b/i.test(text)) return
  const question = text.trim().replace(/\s+/g, ' ')
  const match = competing.exec(question) ?? suffix.exec(question)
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

export function cohortExperiment(run: Run, round?: number) {
  if (!run.plan.comparison) return
  const [a, b] = run.plan.steps.flatMap((s, i) =>
    s.experiment && s.round === round ? [experimentEffects(run, i)] : [],
  )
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

export const probes: Record<Experiment, string> = {
  cap: 'Do extreme outcomes account for the observed direction?',
  upper_cap: 'Is limiting high outcomes alone enough to reverse direction?',
  lower_cap: 'Is limiting low outcomes alone enough to reverse direction?',
  interior: 'Does the slope depend on the ends of the predictor range?',
  upper_range: 'Is excluding high predictor values alone enough to reverse the slope?',
  lower_range: 'Is excluding low predictor values alone enough to reverse the slope?',
  overlap: 'Does restricting both cohorts to their shared predictor range change either direction?',
}

export function competingPredictions(run: Run, parent: number) {
  const step = run.plan.steps[parent]
  const primary = run.results[parent]
  const finding = primary.finding
  const label = step.labels[0]
  if (step.selection.method === 'groups') {
    const pair = finding?.pair?.map((i) => step.levels[i]).join(' and ')
    const focus = pair ? 'the mean difference between ' + pair : 'a group mean difference'
    return (
      'If extreme ' +
      label +
      ' values drive ' +
      focus +
      ', limiting their influence may reverse its sign. If the difference extends across the distribution, its direction may persist.'
    )
  }
  const predictor = step.labels[1]
  const signal = finding?.reasons?.includes('curvature')
    ? 'The quadratic fit reduced leave-one-out prediction error. '
    : ''
  return (
    signal +
    'If the slope of ' +
    label +
    ' against ' +
    predictor +
    ' depends on the predictor range, restricting that range may reverse the slope. If extreme outcomes matter instead, limiting ' +
    label +
    ' values may reverse it. The slope could also keep its direction under both checks.'
  )
}

export function evidence(run: Run, parent: number) {
  const steps = run.plan.steps
  const checked = steps.flatMap((s, i) =>
    s.parent === parent && s.round && run.results[i]
      ? [{ test: s.follow as Experiment, values: experimentEffects(run, i) }]
      : [],
  )
  const findings =
    checked[0]?.values.map(({ name, original }, j) => {
      const estimates = checked.map((row) => row.values[j].revised)
      const reversed = checked.filter((row) => row.values[j].verdict === 'Direction reverses')
      const uncertain = checked.some(
        (row) => row.values[j].verdict === 'At least one estimate is near zero',
      )
      const changes = reversed.map((v) => v.test)
      let conclusion = changes.length
        ? 'Direction reversed in ' + changes.length + ' of ' + checked.length + ' checks.'
        : uncertain
          ? 'Direction is unresolved.'
          : 'Direction held in all completed checks.'
      if (changes.length)
        conclusion +=
          ' The sign changed under ' + changes.map((t) => '“' + tests[t] + '”').join(' and ') + '.'
      if (uncertain && changes.length) conclusion += ' A near-zero result remains unresolved.'
      for (const [joint, high, low, subject] of [
        ['cap', 'upper_cap', 'lower_cap', 'outcomes'],
        ['interior', 'upper_range', 'lower_range', 'predictor values'],
      ] as const) {
        if (
          !changes.includes(joint) ||
          ![high, low].every((t) => checked.some((row) => row.test === t)) ||
          uncertain
        )
          continue
        const h = changes.includes(high),
          l = changes.includes(low)
        conclusion =
          h && l
            ? 'Either end alone reversed direction. Both are plausible sources of sensitivity.'
            : h || l
              ? 'Changing only the ' +
                (h ? 'high' : 'low') +
                ' ' +
                subject +
                ' reversed direction. Changing only the ' +
                (h ? 'low' : 'high') +
                ' end preserved it.'
              : 'Direction reversed only when both ends were changed together in these three checks.'
      }
      return { name, original, estimates, conclusion }
    }) ?? []
  return { checked, findings }
}
