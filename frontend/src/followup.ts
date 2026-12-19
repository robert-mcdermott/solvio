import type { Turn } from './api'

export type ReviewChoice =
  | 'approve'
  | 'cancel'
  | 'revise'
  | { decision: 'select'; choices: Record<string, string>; criteria: string }

// Reuse only the approved topic and the researcher's own question. The rest
// of the report, including provisional claims, stays out of the editable draft.
export function gapDraft(plan: Turn['plan'], index: number) {
  const audit = plan.conclusionAudit
  const part = audit?.status === 'checked' && audit.requests?.[index]
  if (!part || part.status === 'answered' || !plan.discovery || !plan.orchestrated ||
      plan.checkpoint !== 'approved' || !plan.finished?.length || plan.findingRef || plan.reviewOf)
    return
  const terms = plan.steps?.[0]?.terms
  if (!terms?.length) return
  const draft = 'Find additional evidence on ' + terms.join(' and ') +
    ' to address this question — ' + part.text
  return draft.length <= 6000 ? draft : undefined
}

export function sameConcepts(left: string[], right: string[]) {
  const normalize = (terms: string[]) =>
    terms
      .map((term) => term.trim().toLowerCase().replace(/\s+/g, ' '))
      .sort()
      .join('\n')
  return normalize(left) === normalize(right)
}

export function conceptError(terms: string[], current: string[]) {
  if (terms.length !== 2 || terms.some((t) => !t.trim())) return 'Enter both search concepts.'
  if (terms.some((t) => !/^[\p{L}\p{N}_ +\-]{1,55}$/u.test(t) || !/[\p{L}\p{N}_]/u.test(t)))
    return 'Use letters, numbers, spaces, hyphens, underscores or plus signs.'
  if (terms.some((t) => /\b(?:and|or|not)\b/i.test(t)))
    return 'Leave out AND, OR and NOT. Solvio joins the concepts.'
  if (sameConcepts([terms[0]], [terms[1]])) return 'Choose two different concepts.'
  if (sameConcepts(terms, current)) return 'Change at least one concept to preview a revision.'
  return ''
}

export function revisionLabel(plan: Turn['plan']) {
  if (!plan.modelTerms || plan.decision?.action !== 'search' || plan.decision.option !== undefined)
    return ''
  const current = plan.decision.terms
  return sameConcepts(plan.modelTerms, current)
    ? 'Original terms restored · ' + current.join(' + ')
    : 'Model proposal · ' +
        plan.modelTerms.join(' + ') +
        '\nResearcher revision · ' +
        current.join(' + ')
}
