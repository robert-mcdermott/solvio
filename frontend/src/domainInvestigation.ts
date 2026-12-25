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

const newData =
  /@|\b(?:different|other|new|another|fresh|second|third|external|separate) (?:data(?:set)?|file|cohort|table|population)s?\b/i
const alternativeMethod =
  /\b(?:(?:alternative|different|another|other|sensitivity|competing) (?:analys[ie]s|models?|methods?|approach(?:es)?|specifications?|fits?|tests?)|alternatives?\b(?=\s*(?:[?.!,]|$|on\b|against\b|using\b|would\b|do\b|and\b|to this\b))|sensitivity checks?)\b/i
export function proposeAlternative(q: string) {
  return (
    !newData.test(q) &&
    !/\b(?:literature|pubmed|papers?|what is|what are the benefits|what does|explain)\b/i.test(q) &&
    /^(?:(?:please|can you|could you) )?(?:suggest|propose|recommend|outline|plan|what|which|how would)\b/i.test(
      q.trim(),
    ) &&
    (alternativeMethod.test(q) || /\belse would you try\b/i.test(q)) &&
    !/\b(?:and|then) (?:run|execute|try|perform)\b/i.test(q)
  )
}

export function alternativeRequest(q: string, proposed = false) {
  if (
    proposed &&
    /^(?:yes[, ]+|please )?(?:go ahead|do it|run (?:it|that|them|the checks|the plan)|proceed)[. !]*$/i.test(
      q.trim(),
    )
  )
    return true
  if (proposeAlternative(q)) return false
  return (
    !newData.test(q) &&
    !/^(?:what|which|why|how|is|are|should|would (?:this|these|it))\b/i.test(q.trim()) &&
    !/@|\b(?:without|don['’]t|avoid|never|do not|no (?:saving|analysis)|pubmed|literature|papers?|describe|which|explain|could i|how (?:would|do|can)|instead of|what (?:are|would)|planning only|only propose|not yet|no refits?|not run|instead|use r|use python|using r|using python)\b/i.test(
      q,
    ) &&
    /\b(?:try|test|run|compare|execute|perform|conduct|fit|refit|recalculate|reanaly[sz]e|check|apply)\b/i.test(
      q,
    ) &&
    (alternativeMethod.test(q) ||
      /\b(?:robustness|sensitivity) (?:on|using|against) (?:the |my )?original (?:data|file)\b/i.test(
        q,
      ))
  )
}

export function refitInput(source: Turn | undefined) {
  const saved = source?.attachment
  const f = saved?.figure
  const run = saved?.run
  if (f?.kind === 'proteomics') return f.recheck?.input
  if (!run || (run.files && run.files.length > 1)) return
  const s = run.settings
  if (
    (s.kind === 'mixed' && !s.plan.external && (f?.kind === 'mixed' || f?.kind === 'trajectory')) ||
    (s.kind === 'survival' && f?.kind === 'survival') ||
    (s.kind === 'expression' && f?.kind === 'volcano')
  )
    return run.input
}
