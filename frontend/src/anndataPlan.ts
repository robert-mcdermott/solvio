import { coverageIssue, roles, type Mapping, type Inspection } from './anndata.ts'

export const stepNames = {
  missingness: 'Check annotation completeness',
  coverage: 'Count distinct donors and observations',
  complete_visits: 'Check donor coverage at every visit',
  sample_ids: 'Check sample IDs for conflicting donors',
  donor_summary: 'Summarize a numeric measurement using one median per donor',
  paired_change: 'Match donors at two selected visits and summarize within-donor changes',
  change_plot: 'Plot the median and quartiles of paired changes',
  summary_plot: 'Plot the median and quartiles across donor medians',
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
export const summaryQuestion = 'Plot donor medians of fluorescence by cohort and visit.'
export const pairedQuestion =
  'Plot changes in cell fluorescence within each participant from week 0 to week 4 by cohort.'
export const unsupported =
  'Try asking about missing annotations, donor medians or donor counts by condition or visit. This pilot cannot filter rows, identify individuals or analyze expression.'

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
    (steps.includes('paired_change') &&
      (groupBy === 'condition' ||
        !steps.slice(0, steps.indexOf('paired_change')).includes('donor_summary'))) ||
    (steps.includes('change_plot') && !steps.includes('paired_change')) ||
    (steps.includes('summary_plot') && !steps.includes('donor_summary')) ||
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
  summary = false,
  paired = false,
): Intent {
  const steps: Step[] = ['missingness']
  if (groupBy !== 'none') {
    steps.push('coverage')
    if (groupBy !== 'condition' && complete) steps.push('complete_visits')
    if (samples) steps.push('sample_ids')
    if (summary) steps.push('donor_summary')
    if (paired && summary && groupBy !== 'condition') {
      steps.push('paired_change')
      if (figure === 'change_plot') steps.push('change_plot')
    }
    if (summary && figure === 'summary_plot') steps.push('summary_plot')
    if (figure === 'donor_plot' || figure === 'observation_plot') steps.push(figure)
  }
  return { groupBy, steps }
}

export function localIntent(question: string): Intent | null {
  const q = question.toLowerCase().replace(/[-_]/g, ' ')
  const namedVisit = /\b(?:week|day|visit|month)\s*\d/.test(q)
  // Prefer a clarification over silently substituting a descriptive check for another analysis.
  if (
    /\b(expression|differential|significan\w*|p value|test|survival|correlat\w*|regress\w*|cluster\w*|genes?|markers?|predict\w*|treatment effect|code|script|python|execute|install|filter\w*|excluding|exclude|only|except|without|ignore|heatmap|umap|tsne)\b/.test(
      q,
    ) ||
    /\b(?:cohort|arm|group)\s*\d|\b(?:which|list|identify|name|show me the names of)\s+(?:individual\s+)?(?:donors|patients|participants|subjects|donor ids)\b/.test(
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
  if (namedVisit && !/\b(changes?|differences?)\b/.test(q)) return null
  if (!condition && !visit) {
    if (gaps && !plot && /\b(annotations?|fields?|metadata|columns?|values?|ids?)\b/.test(q))
      return intentFor('none', false, false, '')
    return null
  }
  if (
    visit &&
    /\b(changes?|differences?)\b/.test(q) &&
    /\b(donors?|patients?|subjects?|participants?)\b/.test(q)
  ) {
    if (
      /\b(percent\w*|relative|ratios?|fold|means?|averages?|trends?|counts?|coverage|between (groups|conditions|cohorts)|unpaired|independent|slope|rates?)\b|%/.test(
        q,
      )
    )
      return null
    return intentFor(
      condition ? 'both' : 'visit',
      false,
      samples,
      plot ? 'change_plot' : '',
      true,
      true,
    )
  }
  const summary =
    /\b(medians?|descriptive (statistics|summaries|summary)|summari[sz]e|summaries|summary)\b/.test(
      q,
    ) &&
    /\b(donors?|participants?|patients?|subjects?|individuals?)\b/.test(q) &&
    !/\b(counts?|how many|number of|coverage|attendance)\b/.test(q)
  if (
    /\b(means?|averages?|change|changes|difference|differences|trends?|fold|distribution|boxplot|violin)\b/.test(
      q,
    ) ||
    (!summary && /\bmedians?\b/.test(q))
  )
    return null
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
    plot ? (summary ? 'summary_plot' : observations ? 'observation_plot' : 'donor_plot') : '',
    summary,
  )
}

export function scopeMapping(mapping: Mapping, intent: Intent): Mapping {
  const projected: Mapping = {
    donor: '',
    sample: '',
    condition: '',
    visit: '',
  }
  for (const role of planRoles(intent)) projected[role] = mapping[role] ?? ''
  return projected
}

export function planRoles(intent: Intent) {
  const selected: (keyof Mapping)[] = roles.filter(
    (role) =>
      intent.groupBy !== 'none' &&
      (role === 'donor' ||
        (role === 'sample'
          ? intent.steps.includes('sample_ids')
          : intent.groupBy === 'both' || intent.groupBy === role)),
  )
  if (intent.steps.includes('donor_summary')) selected.push('measurement')
  return selected
}

export function planIssue(report: Inspection, mapping: Mapping, intent: Intent) {
  if (intent.groupBy === 'none') return
  if (
    intent.steps.includes('donor_summary') &&
    !Object.entries(report.inventory.fields).some(
      ([name, field]) =>
        field.numeric && field.distinct && !roles.some((role) => mapping[role] === name),
    )
  )
    return 'No unused numeric annotation has recorded values. Review the grouping fields or turn off donor summaries.'
  const absent = planRoles(intent).filter((role) => !mapping[role])
  if (absent.length) return 'Choose a field for ' + absent.join(', ') + ' or revise the plan.'
  const problem = coverageIssue(report, scopeMapping(mapping, intent))
  if (problem) return problem
  if (
    (intent.steps.includes('complete_visits') || intent.steps.includes('paired_change')) &&
    report.inventory.fields[mapping.visit].distinct < 2
  )
    return 'This check needs at least two recorded visit levels. Choose another field or remove this check.'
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
    ...(proposal.reusedWorkflowSha256 && {
      reusedWorkflowSha256: proposal.reusedWorkflowSha256,
    }),
    source: proposal.source,
    edited: !!proposal.edited,
    groupBy: proposal.intent.groupBy,
    steps: proposal.intent.steps,
  }
}
