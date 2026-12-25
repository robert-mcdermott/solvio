import { mixedGoal } from './mixed.ts'
import { autoMissingGoal, poolingGoal, strategyGoal, siteGoal, transportGoal, validationGoal, multivariableGoal, patternGoal, regressionRequest } from './regressionPlan.ts'
import { studyIntent } from './studyAnalysis.ts'
import { requestsPathways, wantsExpression } from './expressionIntent.ts'
import { intervalExecution, routeLabel } from './execution.ts'
import { exploratoryGoal } from './exploratoryGoal.ts'
import { generatedGoal } from './generatedAnalysis.ts'
import { matchSkill, skills, type TableSkill } from './skillCatalog.ts'
import { suggestsWorkflow } from './tableWorkflow.ts'

export type Method = TableSkill | 'plan_browser' | 'plan_workflow'
export type SearchPlan = {
  kind: 'search' | 'investigation'
  sources: string[]
}
export type TablePlan = {
  kind: 'table'
  id: Method
  name: string
  requires: string
  evidence?: boolean
}
export type SuggestedPlan = SearchPlan | TablePlan

const excludesTools = (q: string) =>
  /\b(?:do not|don['’]t|never|without|no (?:search|web|pubmed|external|literature|lookups?|papers)|avoid|instead of|only explain|offline|nextflow|nf-core|pipeline|raw counts|raw spectra|genotypes?|write code)\b/i.test(
    q,
  )

// A named pair of axes is enough to ask for the table. Leave requests for
// public records, simulated data, and previous figures with their own tools.
export function tablePlotRequest(q: string) {
  return q.length <= 2000 && !excludesTools(q) &&
    !/\b(?:trial\w*|grants?|funding|studies|papers?|publications?|published|literature|pubmed|search|web|synthetic|simulat\w*|random|example|previous|again|3d|python|container|docker|podman)\b/i.test(q) &&
    /^(?:(?:can|could|would) you )?(?:please )?(?:plot .+ (?:vs\.?|versus|against|by) .+|(?:create|draw|make|show|generate) (?:me )?(?:a )?(?:scatter|box) ?plot (?:of |for )?.+ (?:and|vs\.?|versus|against|by) .+)/i.test(q.trim())
}

// Advisory only. Keystrokes never trigger inference, uploads, or lookups.
export function suggestTool(draft: string, enabled: string[]): SuggestedPlan | undefined {
  const q = draft.trim().replace(/\s+/g, ' ')
  if (mixedGoal(q)) return {kind:'table',id:'plan_browser',name:'Model and compare repeated measurements',requires:'One row per participant and scheduled visit, a continuous outcome and an optional two-level group'}
  const generated = generatedGoal(q)
  if (generated?.verifyR && generated.explore?.method === 'curve') return {
    kind: 'table', id: 'plan_browser', name: 'Compare linear and quadratic fits with Python and R',
    requires: 'Two numeric fields, at least 12 independent complete rows and a personal runner with R',
  }
  if (multivariableGoal(q)) return {
    kind: 'table', id: 'plan_browser', name: poolingGoal(q) && autoMissingGoal(q) ? 'Choose a missing-data strategy for regression' : poolingGoal(q) ? 'Fit and pool regression models with multiple imputation' : strategyGoal(q) ? 'Test model alternatives on independent data' : siteGoal(q) && transportGoal(q) ? 'Test recalibration across sites' : siteGoal(q) ? 'Compare model performance across sites' : transportGoal(q) ? 'Test recalibration across three cohorts' : validationGoal(q) ? 'Validate a model on a separate cohort' : patternGoal(q) ? 'Check the adjusted relationship' : 'Investigate competing explanations',
    requires: 'Independent rows, an outcome, a primary predictor and one to four possible adjustment variables',
  }
  if (exploratoryGoal(q)) return {
    kind: 'table', id: 'plan_browser', name: 'Investigate a table and check sensitivity',
    requires: 'Independent rows, a continuous outcome and a predictor or group',
  }
  if (generated?.explore) {
    if (generated.verifyR) return {
      kind: 'table', id: 'plan_browser', name: 'Check group differences with Python and R',
      requires: 'A continuous measurement, 2–8 independent groups and a personal runner with R',
    }
    const profile = generated.explore.method === 'profile'
    return {
      kind: 'table',
      id: 'plan_browser',
      name: profile ? 'Profile data quality' : 'Explore measurements and check model assumptions',
      requires: profile
        ? 'A table with labeled columns'
        : 'Independent observations with a continuous outcome',
    }
  }
  if (generated) return {
    kind: 'table', id: 'plan_browser', name: generated.verifyR ? 'Verify a linear regression with Python and R' : 'Generate Python for linear regression',
    requires: 'Independent rows, a continuous outcome and one to five numeric predictors',
  }
  if (
    regressionRequest(q) && !excludesTools(q) &&
    /\b(?:(?:fit|run|perform) (?:an? )?(?:binary )?logistic regression|csv|tsv|spreadsheet|(?:my|our|this|attached|uploaded) (?:[\w-]+ ){0,4}(?:table|data|cohort|dataset|file))\b/i.test(q) &&
    !/^(?:explain|define|teach|how (?:do|can|should) (?:i|we))\b/i.test(q)
  )
    return {
      kind: 'table',
      id: 'plan_browser',
      name: 'Regression and model diagnostics',
      requires: 'An independent sample, a continuous or binary outcome and numeric or two-level predictors',
    }
  if (
    !q ||
    q.startsWith('/') ||
    q.length > 2000 ||
    excludesTools(q) ||
    /^(?:please )?(?:explain|teach|define|describe how|what (?:is|does)|how (?:does|is|are)|how (?:do|can|would|should) I|why)\b/i.test(
      q,
    )
  )
    return

  const expressionPathways = wantsExpression(q) && requestsPathways(q)
  const literature =
    (expressionPathways && /\b(?:evidence report|published evidence|cited report)\b/i.test(q)) ||
    /\b(?:pubmed|literature|papers|published (?:studies|research|findings|evidence|results)|publications|prior studies|peer-reviewed studies)\b/i.test(
      q,
    )
  const input =
    (/\b(?:volcano plot|differential (?:gene )?expression)\b/i.test(q) &&
      /\b(?:reactome|pathway enrichment|enriched pathways)\b/i.test(q)) ||
    (expressionPathways && /\b(?:my|our|this|attached)\b/i.test(q)) ||
    /\b(?:csv|tsv|spreadsheet|uploaded|(?:my|our) (?:[\w₂-]+ ){1,6}(?:table|dataset|spreadsheet)|my (?:own )?(?:data|dataset|table|results|samples|cohort|file)|our (?:data|dataset|table|cohort))\b/i.test(
      q,
    )
  const action =
    (expressionPathways && /\b(?:run|perform|find|which|what|investigate)\b/i.test(q)) ||
    /\b(?:analy[sz]e|generate|visuali[sz]e|plot|draw|summari[sz]e|test|compare|calculate|estimate|correlate|check|compute|make|create|fit|count|show|build|assess|explore)\b/i.test(
      q,
    )
  const pubmed = enabled.includes('PubMed')
  const execution = !literature && intervalExecution(q)
  const interval = execution && (input || /\b(?:bootstrap|podman|docker|container|histogram|python)\b/i.test(q)) && execution.request
  if (interval)
    return {
      kind: 'table',
      id: 'plan_browser',
      name: 'Bootstrap interval for the ' + interval.statistic + ' · ' + routeLabel(execution.route),
      requires: interval.after
        ? 'A unique participant ID and two numeric measurements in the same unit, with 2 to 2,000 complete pairs'
        : 'One numeric measurement with 2 to 2,000 independent observations',
    }
  if (!literature && (input || asksAboutData(q)) && !matchSkill(q.toLowerCase()) && studyIntent(q))
    return {
      kind: 'table',
      id: 'plan_browser',
      name: 'Analyze measurements and prepare a report',
      requires: 'A numeric outcome and group labels, or two numeric measurements',
    }
  if (!literature && tablePlotRequest(q) && !matchSkill(q.toLowerCase()))
    return {
      kind: 'table',
      id: 'plan_browser',
      name: 'Plot measurements in chat',
      requires: 'A CSV or TSV with the named measurements or groups',
    }
  if (input && action) {
    if (
      literature &&
      (!pubmed ||
        !/\b(?:compare|against|contrast|find|look up|relate|review|investigate|search|check|contextuali[sz]e)\b/i.test(
          q,
        ))
    )
      return
    const analysis = analysisGoal(q)
    const skill = matchSkill(analysis.toLowerCase())
    if (skill && skill !== 'compare_studies') {
      return {
        kind: 'table',
        id: skill,
        name: skills[skill].title,
        requires: skills[skill].description,
        evidence: literature,
      }
    }
    if (
      !/\bplot\b.+\b(?:versus|vs|against)\b/i.test(analysis) &&
      !/\b(?:scatter|box[ -]?plots?|correlat\w*|summari[sz]e|group means?|count categories|average|mean|median)\b/i.test(
        analysis,
      )
    )
      return
    const steps = suggestsWorkflow(analysis)
    return {
      kind: 'table',
      id: steps ? 'plan_workflow' : 'plan_browser',
      name: steps ? 'Multi-step table analysis' : 'Descriptive analysis',
      requires: 'A rectangular table with labeled measurement or category columns',
      evidence: literature,
    }
  }
  if (
    input ||
    !/\b(?:find|search|identify|look up|check|review|investigate|compare|show|which|what|list|summari[sz]e)\b/i.test(
      q,
    )
  )
    return
  const candidates = [
    ...(literature ? ['PubMed'] : []),
    ...(/\b(?:clinical trials?|clinicaltrials\.gov|recruiting trials?)\b/i.test(q)
      ? ['ClinicalTrials.gov']
      : []),
    ...(/\b(?:NIH (?:grants?|funding|awards?|reporter))\b/i.test(q) ? ['NIH RePORTER'] : []),
  ]
  if (!candidates.length || candidates.some((source) => !enabled.includes(source))) return
  if (
    literature &&
    /\b(?:conflicting|contradictory|disagree|disagreement|counterevidence|inconsistent|opposing|conflicts)\b/i.test(
      q,
    )
  ) {
    return {
      kind: 'investigation',
      sources: ['PubMed', 'PubMed Central', 'ClinicalTrials.gov', 'NIH RePORTER', 'GEO'].filter(
        (s) => enabled.includes(s),
      ),
    }
  }
  return { kind: 'search', sources: candidates }
}

// Keep the literature request out of the calculation planner when separable.
// The researcher reviews this editable draft before sharing any column labels.
export function analysisGoal(goal: string) {
  if (excludesTools(goal)) return goal
  const parts = goal.split(
    /\s*(?:[.;]|,?\s+and(?: then)?\s+|,?\s+then\s+)\s*(?=(?:compare|check|find|search|look|review|investigate|relate|contrast|assess)\b)/i,
  )
  const split = parts.findIndex(
    (p, i) => i > 0 && /\b(pubmed|literature|papers|published|studies|publications)\b/i.test(p),
  )
  return split > 0 ? parts.slice(0, split).join(' and ').trim() : goal
}

// An underspecified analysis of the researcher's own table belongs with the
// method planner, not the public literature query generator.
export function needsAnalysisPlan(text: string) {
  const q = text.trim().replace(/\s+/g, ' ')
  return (
    q.length <= 2000 &&
    !q.startsWith('/') &&
    !/^(?:please )?(?:how|why|explain|teach|define|describe how|rewrite|draft|write|what (?:is|does))\b/i.test(
      q,
    ) &&
    !/\b(?:no|without|don['’]t|do not|never|avoid|nextflow|pipeline|nf-core|write code|find papers|find studies|search pubmed)\b/i.test(
      q,
    ) &&
    /\b(?:analy[sz]e|test|plot|visuali[sz]e|graph|fit|compute|calculate|compare|estimate|analysis|statistics|statistical (?:method|test)|assess|summari[sz]e)\b/i.test(
      q,
    ) &&
    /\b(?:csv|tsv|spreadsheet|(?:my|our|this|uploaded|attached) (?:[\w-]+ ){0,4}(?:data|dataset|table|measurements|observations|cohort|samples|file))\b/i.test(
      q,
    )
  )
}

// A researcher describing their own observations may never use a command verb.
// Ask for the table before generating terms that could leave the workspace.
export function asksAboutData(text: string) {
  const q = text.trim().replace(/\s+/g, ' ')
  if (
    !q ||
    q.startsWith('/') ||
    q.length > 2000 ||
    /\b(?:papers?|published|publications?|literature|pubmed|clinicaltrials\.gov|nih reporter|search|trials? recruiting|nextflow|pipeline|nf-core|do not|don['’]t|never|instead of)\b/i.test(
      q,
    ) ||
    /^(?:please )?(?:explain|teach|define|rewrite|proofread|translate|draft|write|how (?:do|can|should|would) (?:i|we)|what (?:is|does) (?:a|an|the term))\b/i.test(
      q,
    )
  )
    return false
  const owned =
    /\b(?:(?:my|our|this|attached|uploaded) (?:[\w-]+ ){0,5}(?:cohort|datasets?|spreadsheet|tables?|csv|tsv|data|measurements|observations|samples|results|files?)|(?:csv|tsv|spreadsheet) (?:i|we) (?:uploaded|attached))\b/i.test(
      q,
    )
  return (
    owned &&
    /\b(?:are|does|do|did|is|has|have|was|were|how|what|which|whether|track|vary|relat\w+|associat\w+|differ\w*|trend\w*|missing|link\w*|pattern\w*|look at|make sense of|explore|check|inspect|analy[sz]e|visuali[sz]e|graph|show|summari[sz]e|compare|plot|correlat\w+)\b/i.test(
      q,
    )
  )
}
