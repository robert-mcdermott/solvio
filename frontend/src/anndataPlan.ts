import { coverageIssue, roles, type Mapping, type Inspection } from './anndata.ts'

export const stepNames = {
  missingness: 'Check annotation completeness',
  coverage: 'Count distinct donors and observations',
  complete_visits: 'Check donor coverage at every visit',
  sample_ids: 'Check sample IDs for conflicting donors',
  donor_plot: 'Plot distinct donors',
  observation_plot: 'Plot observations',
} as const

export type Step = keyof typeof stepNames
export type GroupBy = 'none' | 'condition' | 'visit' | 'both'
export type Intent = { groupBy: GroupBy; steps: Step[] }
export type Proposal = {
  intent: Intent
  source: string
  usage?: string
  edited?: boolean
  reusedWorkflowSha256?: string
}
export const exampleQuestion =
  'How many donors have data at every visit in each cohort? Plot the donor counts.'
export const unsupported =
  'Try asking about missing annotations or donor counts by condition or visit. This pilot cannot filter rows, identify individuals or analyze expression.'

export function validateIntent(raw: unknown): Intent {
  if (!raw || typeof raw !== 'object' || Object.keys(raw).sort().join(',') !== 'groupBy,steps')
    throw Error(unsupported)
  const { groupBy, steps } = raw as Intent
  if (
    !['none', 'condition', 'visit', 'both'].includes(groupBy) ||
    !Array.isArray(steps) ||
    !steps.length ||
    steps.some((s) => typeof s !== 'string' || !Object.hasOwn(stepNames, s)) ||
    new Set(steps).size !== steps.length ||
    steps[0] !== 'missingness' ||
    (groupBy === 'none' ? steps.length !== 1 : steps[1] !== 'coverage') ||
    (steps.includes('complete_visits') && groupBy === 'condition') ||
    steps.slice(0, -1).some((s) => s.endsWith('_plot'))
  )
    throw Error(unsupported)
  return { groupBy, steps }
}

export function intentFor(
  groupBy: GroupBy,
  complete: boolean,
  samples: boolean,
  figure: string,
): Intent {
  const steps: Step[] = ['missingness']
  if (groupBy !== 'none') {
    steps.push('coverage')
    if (groupBy !== 'condition' && complete) steps.push('complete_visits')
    if (samples) steps.push('sample_ids')
    if (figure === 'donor_plot' || figure === 'observation_plot') steps.push(figure)
  }
  return { groupBy, steps }
}

export function localIntent(question: string): Intent | null {
  const q = question.toLowerCase().replace(/[-_]/g, ' ')
  // Prefer a clarification over silently substituting a descriptive check for another analysis.
  if (
    /\b(expression|differential|significan\w*|p value|test|survival|correlat\w*|regress\w*|cluster\w*|genes?|markers?|predict\w*|treatment effect|code|script|python|execute|install|filter\w*|excluding|exclude|only|except|without|ignore|heatmap|umap|tsne)\b/.test(
      q,
    ) ||
    /\b(?:week|day|visit|month|cohort|arm|group)\s*\d|\b(?:which|list|identify|name|show me the names of)\s+(?:individual\s+)?(?:donors|patients|participants|subjects|donor ids)\b/.test(
      q,
    )
  )
    return null
  const condition = /\b(cohorts?|conditions?|groups?|arms?|treatments?)\b/.test(q)
  const visit =
    /\b(visits?|time ?points?|follow ?up|weeks?|days?|months?|longitudinal|paired)\b/.test(q)
  const samples = /\b(samples?|specimens?|biosamples?)\b/.test(q)
  const counts =
    /\b(donors?|individuals?|subjects?|patients?|participants?|cells?|observations?|coverage|balance|representation)\b/.test(
      q,
    )
  const gaps = /\b(missing\w*|gaps?|incomplete|completeness|blank\w*|empty)\b/.test(q)
  const plot = /\b(chart\w*|plot\w*|graph\w*|figure|visuali[sz]\w*)\b/.test(q)
  if (!condition && !visit) {
    if (gaps && !plot && /\b(annotations?|fields?|metadata|columns?|values?|ids?)\b/.test(q))
      return intentFor('none', false, false, '')
    return null
  }
  if (!counts && !samples) return null
  const complete =
    visit &&
    (gaps || /\b(every|all|across|both|paired|overlap|complete|follow ?up|retention)\b/.test(q))
  const observations =
    /\b(?:plot|chart|graph|visuali[sz]e)\s+(?:the |of )?(?:number of )?(?:cells?|observations?)\b/.test(
      q,
    )
  return intentFor(
    condition && visit ? 'both' : condition ? 'condition' : 'visit',
    complete,
    samples,
    plot ? (observations ? 'observation_plot' : 'donor_plot') : '',
  )
}

export function scopeMapping(mapping: Mapping, intent: Intent): Mapping {
  const projected: Mapping = { donor: '', sample: '', condition: '', visit: '' }
  for (const role of planRoles(intent)) projected[role] = mapping[role]
  return projected
}

export function planRoles(intent: Intent) {
  return roles.filter(
    (role) =>
      intent.groupBy !== 'none' &&
      (role === 'donor' ||
        (role === 'sample'
          ? intent.steps.includes('sample_ids')
          : intent.groupBy === 'both' || intent.groupBy === role)),
  )
}

export function planIssue(report: Inspection, mapping: Mapping, intent: Intent) {
  if (intent.groupBy === 'none') return
  const absent = planRoles(intent).filter((role) => !mapping[role])
  if (absent.length) return 'Choose a field for ' + absent.join(', ') + ' or revise the plan.'
  const problem = coverageIssue(report, scopeMapping(mapping, intent))
  if (problem) return problem
  if (
    intent.steps.includes('complete_visits') &&
    report.inventory.fields[mapping.visit].distinct < 2
  )
    return 'Visit completeness needs at least two recorded visit levels. Choose another field or remove this check.'
}

export function missingness(report: Inspection) {
  return Object.entries(report.inventory.fields)
    .map(([field, { missing }]) => ({
      field,
      missing,
      recorded: report.inventory.observations - missing,
    }))
    .sort((a, b) => b.missing - a.missing || a.field.localeCompare(b.field))
}

export function workflow(proposal: Proposal) {
  return {
    version: 1,
    ...(proposal.reusedWorkflowSha256 && { reusedWorkflowSha256: proposal.reusedWorkflowSha256 }),
    source: proposal.source,
    edited: !!proposal.edited,
    groupBy: proposal.intent.groupBy,
    steps: proposal.intent.steps,
  }
}
