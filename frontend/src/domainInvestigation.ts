import type { Turn } from './api'

const seeds = new Map([
  ['survival', ['survival analysis', 'sensitivity analysis']],
  ['mixed', ['longitudinal studies', 'sensitivity analysis']],
  ['trajectory', ['longitudinal studies', 'model selection']],
  ['volcano', ['differential gene expression', 'reproducibility']],
  ['proteomics', ['quantitative proteomics', 'reproducibility']],
])

export function methodsTerms(source: Turn | undefined, project?: string) {
  const data = source?.attachment
  if (
    source?.mode !== 'chat' ||
    !source.plan.savedAnalysis ||
    source.status !== 'complete' ||
    (source.project_origin ?? undefined) !== project ||
    data?.chart?.synthetic !== false ||
    !data.figure ||
    data.pipelineResult ||
    source.plan.pipelineReview ||
    source.plan.analysisRef ||
    source.plan.recoveredRef
  )
    return
  return seeds.get(data.figure.kind)
}

export function methodsRequest(question: string) {
  // Reserve specific estimates, named papers and pathway searches for their own tools.
  return (
    !/@|\b(?:avoid|offline|local only|without|never|do not|don['’]t|no (?:external |online )?(?:search|pubmed|lookup)|pmid|doi|quantitative|published estimates?|which papers|genes? (?:named|like)|pathway enrichment)\b/i.test(
      question,
    ) &&
    /\b(?:pubmed|literature|published|publications?|papers?|external evidence|other studies)\b/i.test(
      question,
    ) &&
    (/\b(?:our|these|those|this|my|the (?:analysis|model|results?|findings?))\b/i.test(question) ||
      /^(?:please )?(?:check|search) (?:the )?(?:literature|pubmed) for (?:alternative|competing) explanations[.!? ]*$/i.test(
        question,
      )) &&
    /\b(?:robust\w*|sensitivity|hold up|reliable|reliability|alternative explanations?|competing explanations?|methodological|assumptions?|informative (?:censoring|dropout)|missing visits?|batch effects?|stricter thresholds?)\b/i.test(
      question,
    )
  )
}

export function localMethodsRequest(question: string) {
  const q = question
    .trim()
    .replace(/[?!. ]+$/, '')
    .replace(/^(?:can you |could you |please )/i, '')
    .replace(
      /[, .]*(?:without (?:a )?(?:literature search|searching|pubmed)|no search|locally)$/i,
      '',
    )
  if (/^(?:run|do|perform) (?:a )?robustness checks?$/i.test(q)) return true
  const request = q.replace(
    /\b(?:these|those|our|this|my|the) (?:findings?|estimates?|results?|conclusions?|analysis|model|hits?)\b/i,
    'it',
  )
  return /^(?:how (?:robust|reliable|sensitive) (?:are|is) it|(?:is|are) it (?:robust|reliable)|(?:check|assess|test) (?:the )?(?:robustness|sensitivity) of it|(?:do|does) it hold up|check it for robustness)$/i.test(
    request,
  )
}
