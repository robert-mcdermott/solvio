import { checkReviewedFactors, type DictionaryReview } from './dictionaryReview.ts'
import { trainingQuestion, correctionQuestion } from './factorValidation.ts'
import { factorRequest, factorPlan } from './factorStudy.ts'
import { survivalValidationGoal, validationPlan } from './survivalValidation.ts'
import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, type Settings } from './chatReplay.ts'
import { directPlot, fieldsFromProfile, index, localPlan } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import { generatedGoal } from './generatedAnalysis.ts'
import { tableExecution } from './execution.ts'
import { exploratoryGoal, inquiryPlan } from './exploratoryGoal.ts'
import { mixedGoal, mixedPlan } from './mixed.ts'
import {
  multivariableGoal,
  regressionDraft,
  regressionForTable,
  regressionRequest,
  unmatchedAdjustments,
  unsupportedRegression,
  validationGoal,
} from './regressionPlan.ts'
import { requireCoverage, scopeOf, withCoverage } from './requestMatch.ts'
import type { Snapshot } from './resultSummary.ts'
import { siteCandidates } from './siteValidation.ts'
import { independentRisk, prepareStudy, studyColumns, studyIntent } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'
import { externalTrajectory, trajectorySites } from './trajectoryIntent.ts'

// Restrict automatic persistence to a complete local request. Explicit engines,
// search, filters and local-only work retain the reviewed path.
export function correctionFactors(q: string) {
  const question = correctionQuestion(q)
  return question ? factorRequest(question) : undefined
}
export function externalFactors(q: string) {
  const question = trainingQuestion(q)
  return question ? factorRequest(question) : undefined
}
// Separate an explicit validation request before matching column names. Leave
// model selection, transport and more complex designs on their existing paths.
function validationRegression(q: string) {
  if (q.length > 2000) return
  const request = q
    .trim()
    .match(
      /^(.+?)[,.?!;]?\s+(?:(?:and|then) )?(?:validate|test)(?: (?:it|this|the model))? (?:on|in|against|using) (?:another|(?:a |the )?(?:second|separate|independent|external)) (?:cohort|table|dataset|file)[.!?]?$/i,
    )?.[1]
  if (
    request &&
    regressionRequest(request) &&
    !validationGoal(request) &&
    /\b(?:adjust(?:ed|ing)? for|controlling for)\b/i.test(request) &&
    !/\b(?:third|interactions?|curvature|nonlinear|compare|site.specific|strategies|calibrat\w*|refine\w*|mixed|longitudinal)\b/i.test(
      request,
    )
  )
    return request
}
export function chatCalculationGoal(q: string) {
  q = validationRegression(q) ?? q
  if (correctionFactors(q)) q = correctionQuestion(q)!
  if (externalFactors(q)) q = q.replace(/\bthen (?=validate|test|check|evaluate)/gi, 'and ')
  if (survivalValidationGoal(q))
    q = q.replace(/\bthen (?=validate|test|compare|check|explain)/gi, 'and ')
  if (
    !q.trim() ||
    q.length > 2000 ||
    q.trim().startsWith('/') ||
    /[<>=]|\b(?:private|sensitive|confidential|local(?:ly)? only|offline|don['’]t|do not|no saving|without|never|only|avoid|filter\w*|subset\w*|exclud\w*|among|where|above|below|older|younger|restrict\w*|instead|then|literature|published|papers?|search|evidence|pubmed|nextflow|slurm|docker|podman|python|container|bootstrap|paired|matched|stratif\w*|weighted|spearman|anova|genomics|expression|proteomics|gwas|pipeline)\b/i.test(
      q,
    )
  )
    return false
  if (
    /\b(?:not|except|subgroups?|for (?:women|men|adults|children|patients|participants|people)|(?:over|under|aged?) \d|between \d|review (?:first|before)|do nothing|keep (?:this |it )?(?:local|in (?:my|the) browser)|no (?:upload|storage|save)|teach|define|explain how|how (?:do|can|should) (?:i|we)|caus\w*|permutation|nonparametric|mann.whitney|wilcoxon|median|one.sided)\b/i.test(
      q,
    )
  )
    return false
  if (survivalValidationGoal(q)) return true
  if (/\b(?:survival|cox|hazards?)\b/i.test(q)) return false
  if (externalFactors(q) || factorRequest(q)) return true
  if (mixedGoal(q, true))
    return !/\b(?:adjust\w*|logistic|binary|covariates?|interactions?|confound\w*)\b/i.test(q)
  if (generatedGoal(q, true) && !exploratoryGoal(q, true)) return false
  if (
    validationGoal(q) ||
    multivariableGoal(q, true) ||
    /\b(?:imput\w*|missing data|confound\w*|interactions?)\b/i.test(q)
  )
    return false
  return !!(
    exploratoryGoal(q, true) ||
    regressionRequest(q) ||
    studyIntent(q) ||
    /\b(?:box ?plot|plot|graph|scatter|correlat\w*|summari[sz]e|summary|counts?|frequencies)\b/i.test(
      q,
    )
  )
}

export function needsValidationFile(q: string) {
  return (
    !!validationRegression(q) ||
    !!correctionFactors(q) ||
    !!externalFactors(q) ||
    survivalValidationGoal(q) ||
    (mixedGoal(q, true) && externalTrajectory(q))
  )
}

function named(q: string, label: string) {
  const normalize = (s: string) =>
    ' ' +
    s
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, ' ')
      .trim() +
    ' '
  return normalize(q).includes(normalize(label.replace(/\s*\([^()]+\)\s*$/, '')))
}

function resolve(table: Dataset, q: string, validation?: Dataset): Settings | undefined {
  if (!chatCalculationGoal(q) || !!validation !== needsValidationFile(q)) return
  const regression = validationRegression(q)
  if (regression && validation) {
    const model = resolve(table, regression)
    if (model?.kind !== 'regression' || !model.plan.adjust.length || !validation.sha256) return
    return { kind: 'regression', plan: { ...model.plan, external: validation.sha256 } }
  }
  if (survivalValidationGoal(q))
    return { kind: 'survivalValidation', plan: validationPlan(table, q, validation) }
  const request = correctionFactors(q) ?? externalFactors(q)
  if (request && validation) {
    if (!validation.sha256 || validation.sha256 === table.sha256)
      throw Error('Use distinct training and validation cohorts.')
    return { kind: 'factors', plan: { ...factorPlan(table, request), external: validation.sha256 } }
  }
  const factors = factorRequest(q)
  if (factors) return { kind: 'factors', plan: factorPlan(table, factors) }
  const columns = profile(table, 'common')
  const fields = fieldsFromProfile(columns)
  const route = tableExecution(q, fields)
  if (route?.kind === 'mixed') {
    const plan = mixedPlan(table, q)
    if (
      plan.subject < 0 ||
      plan.time < 0 ||
      plan.outcome < 0 ||
      !named(q, table.columns[plan.outcome]) ||
      !named(q, table.columns[plan.time])
    )
      return
    // Do not add an unrequested grouping variable to the model.
    if (plan.group >= 0 && !named(q, table.columns[plan.group])) plan.group = -1
    if (plan.group < 0 && /\b(?:groups?|sex|arm|treatment|cohort differences)\b/i.test(q)) return
    if (validation) {
      if (!plan.investigate || !validation.sha256 || validation.sha256 === table.sha256)
        throw Error('Choose a distinct validation cohort with independent participants.')
      plan.external = validation.sha256
      if (trajectorySites(q)) {
        const candidates = siteCandidates(validation)
        if (candidates.length !== 1)
          throw Error('Use Review settings to choose the validation site column.')
        plan.site = candidates[0]
      }
    }
    return { kind: 'mixed', plan }
  }
  const risk = independentRisk(table, columns)
  if (risk) throw Error(risk + ' Use Review settings to inspect the data locally.')
  if (route?.kind === 'exploratory') {
    const plan = inquiryPlan(q, fields)
    if (plan.outcome && plan.predictor && fields.filter((f) => named(q, f.label)).length === 2)
      return { kind: 'exploratory', plan }
    return
  }
  if (route) return
  if (regressionForTable(q, columns)) {
    const plan = regressionDraft(q, columns)
    if (
      !plan.outcome ||
      !plan.exposure ||
      unsupportedRegression(q) ||
      unmatchedAdjustments(q, columns, plan) ||
      (plan.event === undefined && /\b(?:odds|binary|logistic)\b/i.test(q)) ||
      (plan.event !== undefined && /\b(?:linear|ols)\b/i.test(q))
    )
      return
    return { kind: 'regression', plan }
  }
  const plot = directPlot(q, fields)
  if (plot && ![plot.plan.x, plot.plan.y!].some((k) => privateColumn(columns[index(k)].name)))
    return { kind: 'table', plan: { ...plot.plan, missing: 'common' } }
  const study = studyColumns(columns, q)
  if (study) {
    const { plan } = study
    // A general report on an unambiguous pair of measurements needs no
    // additional role selection. Never infer unmentioned treatment groups.
    if (
      studyIntent(q) === 'auto' &&
      plan.operation === 'scatter' &&
      fields.length === 2 &&
      /^(?:please )?analy[sz]e (?:my |our |this |the )?(?:dataset|data|table|csv|tsv) and (?:prepare|write|make|create) a report[.!?]?$/i.test(
        q,
      )
    )
      return { kind: 'table', plan, method: 'correlation' }
    if (!plan.x || !plan.y || ![plan.x, plan.y].every((k) => named(q, columns[index(k)].name)))
      return
    const { method, reason } = prepareStudy(table, plan, columns)
    if (reason && /\b(?:welch|confidence|t[ -]?test|p[ -]?value|significan\w*)\b/i.test(q)) return
    return { kind: 'table', plan, method }
  }
  const { plan, notice } = localPlan(q, fields)
  if (notice || !plan.x || !['counts', 'summary', 'groups', 'scatter'].includes(plan.operation))
    return
  const selected = [plan.x, ...(plan.y ? [plan.y] : [])]
  if (
    selected.some((k) => privateColumn(columns[index(k)].name) || !named(q, columns[index(k)].name))
  )
    return
  if (
    plan.y &&
    /\b(?:for|within|subset|except|before|after|if|when|separately|split|colored|coloured|color|facet|log|smooth|curve|trend|linear|regression|significance|interval|mean)\b/i.test(
      q,
    )
  )
    return
  if (
    !plan.y &&
    !/^(?:please )?(?:summari[sz]e|summary of|count|counts of|frequencies of)\b/i.test(q)
  )
    return
  return { kind: 'table', plan: { ...plan, missing: 'common' } }
}

// Use exactly the same calculation and fingerprint as replay. Never spread
// the calculation here: it can contain individual records for local inspection.
// Words outside the resolved calculation stop the request before it runs, unless
// the researcher has accepted leaving those exact words out.
export async function calculateForChat(
  table: Dataset,
  q: string,
  validation?: Dataset,
  test?: Dataset,
  reviews: (DictionaryReview | undefined)[] = [],
  accepted: string[] = [],
): Promise<Snapshot | undefined> {
  if (!!test !== !!correctionFactors(q)) return
  const settings = resolve(table, q, validation)
  if (test && settings?.kind === 'factors' && test.sha256) settings.plan.transport = test.sha256
  if (!settings) return
  const parts = requireCoverage(q, table, scopeOf(table, settings), accepted)
  if (settings.kind === 'factors') checkReviewedFactors(reviews, table, settings.plan)
  const { snapshot, figure, report } = recalculate(
    table,
    settings,
    true,
    undefined,
    validation,
    test,
  )
  if (figure && !fitsChat(figure))
    throw Error('This figure exceeds the chat size limit. Review settings to explore it locally.')
  if (
    !figure &&
    settings.kind !== 'survivalValidation' &&
    settings.kind !== 'factors' &&
    /\b(?:plot|graph|figure|chart)\b/i.test(q)
  )
    return
  const run = await makeRecord({ input: table.sha256, settings, report })
  return withCoverage({ ...snapshot, figure, run }, parts)
}
