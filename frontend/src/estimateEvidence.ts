import type { Turn } from './api'
import { conceptError } from './followup.ts'

function term(label: string) {
  return label
    .replace(/ \([^()]* vs [^()]*\)$/, '')
    .replace(/_/g, ' ')
    .trim()
    .replace(/\s+/g, ' ')
}

export function estimateRequest(
  source: Turn | undefined,
  project: string | undefined,
  question: string,
) {
  const data = source?.attachment
  if (
    !source?.plan.savedAnalysis ||
    source.status !== 'complete' ||
    (source.project_origin ?? undefined) !== project ||
    !data?.chart ||
    data.chart.synthetic !== false ||
    data.pipelineResult ||
    /@|\b(?:avoid|offline|local only|browser only|without (?:an? )?(?:(?:external|public|online|literature) )?(?:search\w*|lookup)|never|do not|don['’]t|no search)\b/i.test(
      question,
    )
  )
    return
  const q = question.trim().replace(/[.? !]+$/, '')
  const literature =
    /\b(?:literature|published|publications?|papers?|pubmed|other studies|these studies|those studies|which studies|(?:conflicting|contradictory|external|prior|existing) (?:evidence|studies|research))\b/i
  const compare =
    /\b(?:reconcil\w*|rerun|refit|compare|comparab\w*|consistent|support\w*|agree|disagree|conflict\w*|contradict\w*|challeng\w*|replicate|investigate|check|disagreements?|validate|corroborate|align|contrast|match|hold up|stack up|explain|similar|differ|evidence for)\b/i
  const local =
    /\b(?:these|this|our|my|it|that|the (?:results?|findings?|model|estimate|association)|conflicting (?:studies|evidence))\b/i
  if (
    !literature.test(q) ||
    !compare.test(q) ||
    (!local.test(q) &&
      !(data.run?.settings.kind === 'adjustedCohorts' && /\bcohort c\b/i.test(q)) &&
      !/^(?:please )?(?:compare|contrast|check) (?:with|against|to)\b/i.test(q))
  )
    return
  let labels: string[]
  const fig = data.figure
  let index = 0
  if (
    data.run?.settings.kind === 'adjustedCohorts' &&
    /\b(?:cohort c|held[- ]out (?:estimate|cohort)|independent cohort|these hypotheses|these predictions)\b/i.test(
      q,
    )
  ) {
    index = 2
    labels = ['', '']
  } else if (data.storedPlan?.method === 'investigation' && data.storedFit?.investigation) {
    // Keep the existing manuscript workflow for ordinary storage requests.
    if (
      !/\b(?:comparab\w*|support\w*|challeng\w*|quantitative\w*|conflict\w*|contradict\w*|disagree\w*|published estimates?|effect sizes?|intervals?)\b/i.test(
        q,
      )
    )
      return
    labels = [
      data.storedPlan.predictors?.[0] ?? '',
      data.storedPlan.event || data.storedPlan.field || '',
    ]
  } else if (
    fig?.kind === 'scatter' &&
    data.chart.rows.map((r) => r.label).join('|') === 'Pearson r|Spearman ρ'
  ) {
    labels = [fig.x, fig.y]
    index = /\bspearman\b/i.test(q) ? 1 : 0
  } else if (fig?.kind === 'regression') {
    labels = [fig.exposure, fig.outcome]
  } else if (fig?.kind === 'mixed' && fig.arms.length === 1) {
    const unit = fig.time.match(/^(?:.+ \()?(day|week|month|year)s?\)?$/i)
    labels = [unit?.[1].toLowerCase() ?? fig.time, fig.outcome]
  } else if (fig?.kind === 'grouped' && fig.welch) {
    labels = [fig.groupBy, fig.measure]
  } else if (fig?.kind === 'survival' && !fig.competing && fig.hazards?.[0]?.model === 'cox') {
    labels = [fig.hazards[0].terms[0].name, fig.endpoint]
  } else return
  const named = q.match(
    /\b(?:research|evidence|studies|papers?|publications?|literature|pubmed|estimates?) (?:on|about|for) ([\p{L}\p{N}+_ -]+?) and ([\p{L}\p{N}+_ -]+?)(?:[.,;?!]| and (?:write|prepare|investigate|include|look|explain|check|search)\b|$)/iu,
  )
  const terms = (named ? named.slice(1) : labels).map(term)
  const error =
    q.length > 600 ||
    conceptError(terms, []) ||
    terms.some((t) => !/[a-z]/i.test(t) || /\b(?:doi|https?|www|pmid|nct\d*)\b|\d{6}/i.test(t))
  return {
    id: source.id,
    index,
    terms,
    error: error
      ? 'Give two short public terms in chat, for example “Compare this with published studies on smoking and birth weight”.'
      : '',
    label: error
      ? 'Specify two public search terms'
      : 'Compare with PubMed · ' + terms.join(' and '),
  }
}
