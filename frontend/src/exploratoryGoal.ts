import type { Field } from './dataPlans.ts'
import { privateColumn } from './tableGuide.ts'

// A multi-step request is distinct from a single named statistic or a literature search.
export function exploratoryGoal(text: string, attached = false) {
  if (text.length > 2000) return false
  const q = text.trim().toLowerCase().replace(/\s+/g, ' ')
  // Leave explicit engines, other study designs, filters and literature requests
  // to their own planners. Never silently reduce these to an unadjusted pair.
  if (
    /[<>=]|\b(?:without|never|no|not|avoid|don['’]t|only|podman|docker|container|python|nextflow|slurm|nf-core)\b/.test(
      q,
    ) ||
    /\b(?:literature|papers?|published|studies|review|systematic|search|evidence|publications?|pubmed|trials?)\b/.test(
      q,
    ) ||
    /\b(?:mixed|clustered|random effects?|paired|matching|matched|repeated|longitudinal|visits?|weighted|randomized|indirect|causal)\b/.test(
      q,
    ) ||
    /\b(?:multivaria\w*|bootstrap|adjust\w*|controlling|covariates?|confound\w*|interaction\w*|stratif\w*|imput\w*|regression|correlation|anova|median)\b/.test(
      q,
    ) ||
    /\b(?:specificity|diagnostic accuracy|meta.analysis|hazards?|genom\w*|expression|proteom\w*|gwas|pathways?|logistic|survival|cox|time.to.event)\b/.test(
      q,
    ) ||
    /\b(?:subgroups?|restrict\w*|where|among|aged|over \d+|under \d+|except|exclud\w*|filter\w*|subsets?|before|after|for (?:men|women|patients|adults|children))\b/.test(
      q,
    ) ||
    /\b(?:explain how|how (?:can|do|should) (?:i|we))\b/.test(q) ||
    /^(?:explain|define|teach|what (?:is|does) (?:an?|the term)|how to)\b/.test(q)
  )
    return false
  const data = /\b(?:csv|tsv|spreadsheet|table|data|dataset|file)\b/.test(q)
  const check =
    /\b(?:sensitivity (?:tests?|checks?|analys[ie]s)|robust(?:ness)?|influential (?:points?|rows?|observations?)|(?:unexpected|unusual|surprising) (?:findings?|results?|observations?|patterns?|values?)|what looks unusual|holds? up|sensitive to outliers?|outliers? (?:affect|change|drive)|driven by outliers?)\b/.test(
      q,
    )
  const task =
    /\b(?:investigat\w*|explor\w*|analy[sz]e|profile|compare|check|assess|differ\w*|associat\w*|relationship|predict\w*|vs|versus|across|by|vary|varies)\b/.test(
      q,
    )
  return (
    (attached ||
      data ||
      (check &&
        /\b(?:by|vs|across|predicts?|between|differ\w*|associated|relationship)\b/.test(q))) &&
    ((check && (task || data)) ||
      (/\binvestigate\b/.test(q) &&
        /\b(?:whether|relationship|association|by|vs|across|predicts?|between|differ\w*)\b/.test(
          q,
        )) ||
      (/\b(?:compare|analy[sz]e|differs?|relationship|varies|associated)\b/.test(q) &&
        /\b(?:unexpected|outliers?|sensitivity)\b/.test(q)) ||
      /\b(?:exploratory investigation|multi[- ]step (?:exploratory )?analysis)\b/.test(q) ||
      (/\b(?:investigate|explore)\b/.test(q) &&
        /\b(?:report|findings|outliers?|sensitivity)\b/.test(q)) ||
      (/\bprofile\b/.test(q) && /\b(?:investigate|compare|explore|relationship)\b/.test(q)))
  )
}

export type InquiryPlan = {
  outcome: string
  predictor: string
  method: 'auto' | 'groups' | 'curve'
}

const normalize = (text: string) =>
  ' ' +
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim() +
  ' '

export function inquiryPlan(question: string, fields: Field[]): InquiryPlan {
  const q = normalize(question)
  const method = /\b(?:non ?linear|quadratic|curve)\b/.test(q)
    ? 'curve'
    : /\b(?:across|groups|differ|differs|compare means)\b/.test(q)
      ? 'groups'
      : 'auto'
  const empty = { outcome: '', predictor: '', method } as InquiryPlan
  const eligible = fields.filter((f) => f.kind !== 'empty' && !privateColumn(f.label))
  const named = eligible
    .map((f) => ({ ...f, at: q.indexOf(normalize(f.label)) }))
    .filter((f) => f.at >= 0)
    .sort((a, b) => a.at - b.at)
  if (named.length === 2 && named[1].at >= named[0].at + normalize(named[0].label).length - 1) {
    const [a, b] = named
    const reverse =
      /\b(?:effect|impact|influence) of $/.test(q.slice(0, a.at + 1)) ||
      /\b(?:predicts?|affects?|influences?)\b/.test(
        q.slice(a.at + normalize(a.label).length - 1, b.at),
      )
    const symmetric = /\b(?:and|versus|vs|with)\b/.test(
      q.slice(a.at + normalize(a.label).length - 1, b.at),
    )
    const [y, x] =
      reverse || (symmetric && a.kind !== 'number' && b.kind === 'number') ? [b, a] : [a, b]
    if (y.kind === 'number') return { ...empty, outcome: y.id, predictor: x.id }
  }
  // With no stated relationship, infer roles only for one measurement and one label.
  if (
    named.length === 0 &&
    eligible.length === 2 &&
    !/\b(?:by|vs|versus|between|across|associated|predict|differs?)\b/.test(q)
  ) {
    const y = eligible.find((f) => f.kind === 'number')
    const x = eligible.find((f) => f.kind === 'label')
    if (y && x) return { ...empty, outcome: y.id, predictor: x.id }
  }
  return empty
}
