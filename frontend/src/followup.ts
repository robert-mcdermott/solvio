import type { Turn } from './api'

export type ReviewChoice =
  | 'approve'
  | 'cancel'
  | 'revise'
  | { decision: 'select'; choices: Record<string, string>; criteria: string }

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
