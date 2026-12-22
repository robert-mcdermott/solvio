import { exposureFirstOdds } from './investigationQuestion.ts'
import { validateSavedTrajectory } from './trajectoryIntent.ts'
import { columnKind, id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile } from './descriptive.ts'
import { independentRisk, studyIntent } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'

export type RegressionPlan = {
  outcome: string
  exposure: string
  adjust: string[]
  event?: 0 | 1
  investigation?: true
  transport?: string
  strategies?: true
  predictive?: true
  selectFill?: true
  pool?: true
  external?: string
  site?: string
  refine?: true
  patterns?: 'interactions' | 'curvature' | 'both'
}
export const maxAdjust = 4
type Columns = ReturnType<typeof profile>

export function regressionRequest(q: string) {
  return (
    q.length <= 2000 &&
    !q.trim().startsWith('/') &&
    /\b(?:logistic|odds(?:[ -]ratios?)?|binary outcome|predicts?|multivariable|multiple (?:linear )?regression|adjust(?:ing|ed)? (?:for|by)|control(?:ling|led)? for|account(?:ing)? for|confound(?:er|ing)s?|regress(?:ion)?\b[^.?!]*\b(?:on|with|using)\b[^.?!]*\b(?:and|plus) (?!plot|draw|show|report|write|check|graph|give|visualize)\w+)\b/i.test(
      q,
    ) &&
    !/\b(?:cox|survival|kaplan|hazards?|time[ -]to[ -](?:event|relapse|recurrence|death|progression)|competing[ -](?:risks?|events?)|cumulative incidence|aalen[ –-]johansen|genome|gwas|expression|proteomics|meta.analysis|nextflow|pipeline|pubmed|literature|papers?|do not|don['’]t|never)\b/i.test(
      q,
    )
  )
}

// For a plain comparison, only override the descriptive path when the named
// outcome has two levels. Preserve explicit requests for a particular plot/test.
export function regressionForTable(q: string, cols: Columns) {
  if (multivariableGoal(q) || regressionRequest(q)) return true
  const intent = studyIntent(q)
  if (
    (intent !== 'scatter' && intent !== 'groups') ||
    !/\b(?:associated with|related to|linked to|differ(?:s|ed)? (?:by|between|across)|compare .+ (?:by|across|between))\b/i.test(
      q,
    ) ||
    /\b(?:t[ -]?test|welch\w*|correlat\w*|pearson|spearman|scatter|box[ -]?plot|count\w*|mean|median|summari\w*|rates?|percent\w*)\b/i.test(
      q,
    )
  )
    return false
  const { outcome, exposure, adjust } = regressionDraft(q, cols)
  if (!outcome || !exposure || adjust.length) return false
  const first = cols[index(outcome)],
    second = cols[index(exposure)]
  if (first.distinct !== 2) return false
  return (
    second.distinct === 2 || !/^(arm|group|treatment|cohort|sex|site|condition)$/i.test(first.name)
  )
}

export function patternGoal(q: string): RegressionPlan['patterns'] {
  if (
    /\b(?:investigate|check|look|test|explore)(?: for)? (?:unexpected|hidden) patterns\b/i.test(
      q,
    ) &&
    /\b(?:adjust\w*|regression|multivariable|confound\w*)\b/i.test(q)
  )
    return 'both'
  const interaction =
    /\b(?:interactions?|sub[ -]?groups?|effect modifi\w*|modif(?:y|ies) (?:the )?(?:effect|impact) of|(?:association|effect|relationship|slope|impact|benefit)\b[^.?!]{0,140}\b(?:differ\w*|var(?:y|ies)) (?:by|across|between|for))\b/i.test(
      q,
    )
  const curve = /\b(?:curvature|quadratic|non[ -]?linear(?:ity|ities)?|curved)\b/i.test(q)
  if (interaction) return curve ? 'both' : 'interactions'
  if (curve) return 'curvature'
  if (
    /\b(?:refine (?:the |my |this )?(?:adjusted )?model|cross[ -]?validat\w*|held[ -]?out|jointly test|test (?:the |these )?patterns together)\b/i.test(
      q,
    ) &&
    /\b(?:adjust\w*|regress\w*|model|covariates?|confound\w*)\b/i.test(q)
  )
    return 'both'
}

export function siteGoal(q: string) {
  return (
    !/^\s*(?:explain|define|what is|how to|why|did|how did|how well did)\b/i.test(q) &&
    !/\b(?:don't|don’t|do not|without|never|avoid|no|papers?|literature|pubmed|clustered|paired|repeated)\b/i.test(
      q,
    ) &&
    /\b(?:multi[ -]?(?:site|cent(?:er|re))|(?:across|by|between|different|multiple|several|each|per|other|new|separate)\s+(?:(?:multiple|different|several|independent|other|new|study|validation|research|the|all|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\d+)\s+)*(?:sites?|hospitals?|centers?|centres?|institutions?|populations|clinics?|regions?))\b/i.test(
      q,
    ) &&
    /\b(?:validat\w*|generaliz\w*|generalis\w*|perform\w*|replicat\w*|hold up|test\w*|transport\w*|evaluat\w*|prediction error|accuracy|re[ -]?calibrat\w*|corrective strategies|multiple imputations?|ridge|regulari[sz]ed|alternative models?|model specifications?|missing[ -]data strategies|deteriorat\w*)\b/i.test(
      q,
    )
  )
}

const predictionMethod =
  /\b(?:multiple imputations?|ridge(?: (?:linear |logistic )?regression)?|regulari[sz]ed (?:linear |logistic )?regression)\b/i

export function autoMissingGoal(q: string) {
  return (
    /\b(?:regress\w*|fit|model|adjust\w*|association)\b/i.test(q) &&
    /\b(?:handle|address|allow for|account for|manage|deal with|choose|select|compare|assess)\b[^.?!]{0,45}\b(?:missing[ -](?:data|values|predictors|covariates)|imputation strateg(?:ies|y))\b/i.test(
      q,
    ) &&
    !/\b(?:mean fill|median fill|multiple imputations?|knn|mice|complete cases? only|chained equations)\b/i.test(
      q,
    )
  )
}

export function poolingGoal(q: string) {
  return (
    (autoMissingGoal(q) || /\bmultiple imputations?\b/i.test(q)) &&
    /\b(?:use|using|apply|with|run|fit|refit|pool\w*|regress\w*|adjust\w*|estim\w*|model\w*)\b/i.test(
      q,
    ) &&
    !/^\s*(?:explain|define|why|did|what (?:is|was|does|did|about)|how (?:to|did|much|well|does|do|can))\b/i.test(
      q,
    ) &&
    !/\b(?:third|three|3rd|generaliz\w*|generalis\w*|alternative models?|calibrat\w*|held[ -]?out|hold[ -]?out|cross[ -]?validat\w*|(?:another|independent|unseen|separate|second|new|test|two|both|external|validation) (?:test |validation )?(?:cohorts?|data ?sets?|samples?|tables?|files?|rows|set|sites?|data)|external(?:ly)? validat\w*|across (?:sites|hospitals)|ridge|regulari[sz]ed|predictive (?:accuracy|performance)|prediction error|without|do not|don['’]t|avoid|never|literature|pubmed|papers?)\b/i.test(
      q,
    )
  )
}

export function strategyGoal(q: string) {
  if (poolingGoal(q)) return false
  return (
    !/^\s*(?:explain|define|why|did|what (?:is|was|does|did)|how (?:to|did|much|well|does|do|can))\b/i.test(
      q,
    ) &&
    !/\b(?:don't|don’t|do not|without|never|avoid|no|papers?|literature|pubmed|survival|cox|bootstrap|paired|clustered|repeated)\b/i.test(
      q,
    ) &&
    !/\b(?:two|both) (?:cohorts?|tables?|datasets?|files?)\b/i.test(q) &&
    !/\b(?:lasso|elastic net|mice|chained equations|(?:iterative|stochastic|knn|regression) imputation)\b/i.test(
      q,
    ) &&
    ((predictionMethod.test(q) &&
      /\b(?:fit|use|run|add|apply|investigat\w*|compar\w*|test\w*|evaluat\w*|assess\w*|check\w*|try|explore)\b/i.test(
        q,
      )) ||
      (/\b(?:alternative (?:model\w*|specifications?)|model specifications?|missing[ -](?:data|predictors?|values?) (?:strateg\w*|methods?|approaches?)|imputation strategies)\b/i.test(
        q,
      ) &&
        /\b(?:third|three|3rd|3 cohorts|untouched|fresh|calibration|independent|new sites|across (?:hospitals|sites|institutions)|population differences|generaliz\w*|generalis\w*|alternative models?.{0,70}missing[ -]data)\b/i.test(
          q,
        ) &&
        /\b(?:investigat\w*|compar\w*|test\w*|evaluat\w*|assess\w*|check\w*|try|explore)\b/i.test(
          q,
        )))
  )
}

export function transportGoal(q: string) {
  if (strategyGoal(q)) return true
  if (siteGoal(q))
    return /\b(?:re[ -]?calibrat\w*|corrective strategies|(?:test|assess|evaluat\w*|try) (?:an? |the )?correction|calibration (?:cohort|file|table|data))\b/i.test(
      q,
    )
  if (
    /^\s*(?:explain|define|why|did|what (?:is|was|does|did)|how (?:to|did|much|well))\b/i.test(q) ||
    /\b(?:don't|don’t|do not|without|never|avoid|no|papers?|literature|pubmed|survival|cox|bootstrap|paired|clustered|repeated)\b/i.test(
      q,
    )
  )
    return false
  return (
    /\b(?:re[ -]?calibrat\w*|transportability)\b/i.test(q) ||
    (/\b(?:calibrat\w*|correct\w*|updat\w*|adjust the intercept)\b/i.test(q) &&
      /\b(?:third|three|3rd|3 cohorts|untouched|fresh)\b/i.test(q))
  )
}

export function outcomeFollowup(
  text: string,
  survival: boolean,
  mixed = false,
  trajectory = false,
) {
  if (trajectory && validateSavedTrajectory(text)) return false
  if (
    trajectory &&
    /\b(?:could|would|does|which|why|what|did|how|is|compare|are)\b/i.test(text) &&
    /\b(?:model\w*|sites?|hospitals?|institutions?|measurement differences|corrections?|recalibrat\w*|external|cohorts?|bias|imput\w*|pool\w*|aic|splines?|cross[ -]validat\w*|held[ -]out|predict\w*|generali[sz]\w*|rmse|missing|sensitive|sensitivity|slopes?|quadratic|nonlinear|curvature|trajector\w*|changes?|visits?|dropout)\b/i.test(
      text,
    ) &&
    !/\b(?:refit|rerun|new data|paper\w*|pubmed|literature|studies|code|search|plot|define|what is a|fit a)\b/i.test(
      text,
    )
  )
    return true
  if (
    /\b(?:search|papers?|publications?|literature|pubmed|code|plot|replot|rerun|refit|new data|upload|define|explain how|what is (?:a|an)|do not|don't|never|without|fit|make|draw|create)\b/i.test(
      text,
    )
  )
    return false
  if (
    /^(?:(?:can you|please) )?(?:(?:interpret|summari[sz]e) (?:these|the|my|this) (?:results?|findings?|estimates?|analysis|intervals?)|what (?:does this|do these(?: results| estimates| intervals)?) mean|what can (?:we|i) conclude(?: from (?:these|the) results)?|is (?:it|this) (?:statistically )?significant)[?.! ]*$/i.test(
      text.trim(),
    )
  )
    return true
  const topic = survival
    ? /\b(?:survival|log[ -]?rank|km|median|at risk|incidence|competing|hazards?|cox|fine[– -]?gray|curves?)\b/i
    : /\b(?:visits?|follow[ -]?up|missing|returned|gaps?|complete pairs?|dropout|coverage)\b/i
  return (
    (topic.test(text) ||
      (mixed &&
        /\b(?:slopes?|trends?|trajector\w*|shift|mixed|change|drop[ -]?out|tipping|attrition|sensitivity|retention)\b/i.test(
          text,
        ))) &&
    /\b(?:interpret\w*|summari[sz]\w*|check|verif\w*|compare|what|which|how|could|would|when|significant|conclu\w*|is there|did|does|are)\b/i.test(
      text,
    )
  )
}

export function intervalFollowup(text: string) {
  if (
    /\b(?:search|papers?|publications?|literature|pubmed|code|plot|rerun|new data|upload|do not|don't|never|without)\b/i.test(
      text,
    )
  )
    return false
  return (
    /^(?:(?:can you|please) )?(?:(?:interpret|summari[sz]e) (?:these|the|my|this)(?: (?:pooled|adjusted|regression|bootstrap|group|model))? (?:results?|estimates?|findings?|coefficients?|intervals?|odds ratios?|effects?|analysis)|what (?:does this|do these(?: results| estimates| intervals)?) mean|what can (?:we|i) conclude(?: from (?:these|the) results)?|is (?:it|this) (?:statistically )?significant)[?.! ]*$/i.test(
      text.trim(),
    ) ||
    (/\b(?:coefficient|odds ratio|intervals?|pooled|paired change|bootstrap|group differences?|studies|predictors?|adjusted estimate)\b/i.test(
      text,
    ) &&
      /\b(?:interpret|uncertain|direction|significant|support|include|exclude|cross|which|what about|conclude|prove|causal|cause)\w*\b/i.test(
        text,
      ))
  )
}

export function predictionFollowup(q: string) {
  const text = q.trim()
  if (
    /\b(?:another|rerun|retrain|refit|upload|search|papers?|pubmed|literature|code|plot|don't|never|do not|without|new (?:data|table|file|cohort)|LLM|language model|AI model)\b/i.test(
      text,
    )
  )
    return false
  return (
    /\b(?:which|what|did|how)\b.*\b(?:missing[ -]data (?:method|strateg\w*)|fill(?:ing)? (?:method|strateg\w*)|imputation (?:method|strateg\w*))\b/i.test(
      text,
    ) ||
    /^(?:which changes helped.*|what (?:does this|do these) mean|interpret (?:these|the|my) results|what (?:helped|improved)|which (?:model|method|one) (?:worked|was|performed) (?:best|better))[?.! ]*$/i.test(
      text,
    ) ||
    (/\b(?:ridge|imputation|recalibrat\w*|mean fill\w*|test (?:cohort|rows|error)|alternative model|Brier|RMSE|population mix)\b/i.test(
      text,
    ) &&
      /\b(?:did .{0,50}(?:help|work|reduce|beat|improve|perform)|which (?:model|method|changes?|one)|interpret|what (?:about|helped|improved)|how (?:well )?did .{0,45}(?:perform|do|compare)|was .{0,45}(?:better|worse)|lower error)\b/i.test(
        text,
      ))
  )
}

export function validationGoal(q: string) {
  if (predictionFollowup(q) || poolingGoal(q)) return false
  if (siteGoal(q) || transportGoal(q)) return true
  if (
    /^\s*(?:explain|define|what is|how to)\b/i.test(q) ||
    /\b(?:don't|don’t|do not|without|never|avoid|no|papers?|literature|pubmed)\b/i.test(q)
  )
    return false
  return (
    /\b(?:one|first) (?:cohort|dataset|table|file)\b.*\b(?:evaluat\w*|validat\w*|test\w*) (?:on |in )?(?:another|the other|the second)\b/i.test(
      q,
    ) ||
    /\b(?:external(?:ly)? validat\w*|independent validation|validat\w* externally)\b/i.test(q) ||
    (/\b(?:validat\w*|evaluat\w*|test|replicat\w*|generaliz\w*|generalis\w*|transfer\w*|hold up|perform\w*)\b/i.test(
      q,
    ) &&
      /\b(?:another|other|second|separate|external|independent|new|different|validation|test|unseen|two|both) (?:research |patient |test |validation )?(?:cohorts?|data ?sets?|files?|tables?|populations?|samples?|data|csv|tsv)\b/i.test(
        q,
      ))
  )
}

export function unsupportedRegression(
  q: string,
  patterns?: RegressionPlan['patterns'],
  external = false,
) {
  if (!external && poolingGoal(q)) {
    if (
      /\b(?:mice|chained equations|knn|lasso|bootstrap|interactions?|nonlinear|quadratic|impute (?:the )?outcomes?|outcome imputation|rubin.*prediction|imputation of (?:the )?outcome)\b/i.test(
        q,
      )
    )
      return 'Use an additive model with continuous missing predictors and observed outcomes. Chained equations and outcome imputation are unavailable.'
    if (autoMissingGoal(q)) q = q.replace(/\bimputation strateg(?:ies|y)\b/gi, '')
    q = q.replace(/\bmultiple imputations?\b/gi, '')
  }
  if (
    external &&
    transportGoal(q) &&
    !/\b(?:chained equations|(?:iterative|knn|regression|mice|stochastic) imputation)\b/i.test(q)
  )
    q = q
      .replace(/\bimputation strategies\b/gi, '')
      .replace(new RegExp(predictionMethod.source, 'gi'), '')
  if (external)
    q = q.replace(
      /\b(?:external validation|independent (?:validation|test) (?:data|set|cohort)|predictive (?:performance|accuracy))\b/gi,
      '',
    )
  if (patterns) {
    if (
      /\b(?:external validation|independent (?:validation|test) (?:data|set|cohort)|leave[ -]one[ -]out|time[ -]series|temporal|blocked|stratified|nested|repeated|(?:one|two|three|four|six|seven|eight|nine|ten|(?:[0-46-9]|\d{2,}))[ -]?fold)\b/i.test(
        q,
      )
    )
      return 'This comparison uses five shuffled folds of independent rows from one table. The requested validation design is unavailable.'
    if (
      /\b(?:three[ -]way|3[ -]way|higher[ -]order|cut[ -]?offs?|thresholds?|splits?|deciles?|tertiles?|quartile groups?|cubic|categorize|dichotomi\w*)\b/i.test(
        q,
      )
    )
      return 'Use a two-way interaction with the primary predictor or a quadratic check. Solvio does not search for cutoffs or divide continuous measurements into groups.'
    q = q.replace(/\bpredictive (?:performance|accuracy)\b/gi, '')
    q = q.replace(/\b(?:interactions?|quadratic|nonlinear)\b/gi, '')
  }
  if (
    /[<>=]|\b(?:conditional logistic|case[ -]crossover|multinomial|ordinal|firth|penalized|relative risk|risk ratio|poisson|negative binomial|mixed|random effects?|repeated|longitudinal|paired|cluster\w*|weighted|matched|spline\w*|interactions?|interacting|quadratic|nonlinear|mediat\w*|imput\w*|stratif\w*|only|where|among|over \d|under \d|below|above|filter\w*|subset|excluding|exclude|transform\w*|log\d*|bootstrap|lasso|ridge|regulari[sz]ed|elastic net|mice|predictive|causal)\b/i.test(
      q,
    )
  )
    return 'This request needs a different design. This model supports continuous or two-level outcomes, independent rows and additive, untransformed predictors on all complete rows.'
  return ''
}

export function regressionFields(cols: Columns) {
  return cols.filter(
    (c) =>
      !privateColumn(c.name) &&
      !/^(?:index|row|zip|date|timepoint|record|visit|animal[ _-]?id)$/i.test(c.name) &&
      ((columnKind(c) === 'number' && c.distinct >= 3) ||
        (c.distinct === 2 &&
          (c.invalid === 0 || c.examples.every((v) => !Number.isFinite(Number(v)))))),
  )
}
const normalized = (text: string) =>
  ' ' +
  text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim() +
  ' '

const adjustmentClause =
  /\b(?:adjust(?:ed|ing|ment)? (?:for|by)|control(?:ling|led)? for|account(?:ing)? for|with covariates?)\b/i
const fieldName = (name: string) => normalized(name.replace(/\s*\([^()]+\)\s*$/, ''))

// Surface a partially understood adjustment list before fitting a smaller model.
export function unmatchedAdjustments(question: string, cols: Columns, plan: RegressionPlan) {
  const request = plan.investigation ? investigationQuestion(question) : question
  const names = plan.adjust.map((key) => cols[index(key)].name)
  const unmatched = unmatchedTerms(request, names)
  if (unmatched || !plan.patterns || plan.patterns === 'curvature') return unmatched
  // A modifier named outside the adjustment clause must not disappear when
  // it is unavailable, misspelled or has unsupported categorical coding.
  const modifier = request
    .match(
      /\b(?:interactions? with|(?:differ\w*|var(?:y|ies)) (?:by|across|between|for))\s+([^?.!;]+)/i,
    )?.[1]
    ?.split(adjustmentClause)[0]
  if (!modifier || /^(?:the )?(?:sub[ -]?groups?|groups?)\s*$/i.test(modifier)) return ''
  return unmatchedTerms('adjust for ' + modifier, names)
}

export function unmatchedTerms(question: string, selected: string[]) {
  const clause = question.split(adjustmentClause)[1]
  if (!clause) return ''
  const names = selected.map(fieldName)
  let remainder = normalized(
    clause.split(
      /[;?!]|\.(?!\w)|\b(?:and |then )?(?:(?:use|using|with|apply) multiple imputations?|(?:handle|compare|address|account for|manage) missing[ -](?:data|values|predictors|covariates)|compare (?:adjusted )?models|plot|draw|show|report|write|check|graph|give|visualize|include|make|in (?:my|our|the|this))\b/i,
    )[0],
  )
  for (const name of names.sort((a, b) => b.length - a.length))
    remainder = remainder.replace(name, ' ')
  return remainder
    .replace(/\b(?:and|plus|the|both)\b/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

// Choose a conventional event only when both labels agree on the coding.
export function eventFor(c?: Columns[number]): Pick<RegressionPlan, 'event'> {
  if (c?.distinct === 2) {
    const labels = c.examples.map((v) => v.toLowerCase())
    for (const [negative, positive] of [
      ['0', '1'],
      ['no', 'yes'],
      ['false', 'true'],
      ['control', 'case'],
    ]) {
      if (labels.includes(negative) && labels.includes(positive))
        return { event: labels[0] === positive ? 0 : 1 }
    }
  }
  return {}
}

// Roles follow the research question. Never select covariates by observed significance.
export function regressionDraft(question: string, cols: Columns): RegressionPlan {
  const fields = regressionFields(cols)
  const parts = question.split(adjustmentClause)
  function matches(text: string) {
    const q = normalized(text)
    const hits = cols
      .map((c) => {
        const key = fieldName(c.name)
        return { c, key, pos: q.indexOf(key) }
      })
      .filter((h) => h.pos >= 0)
    return hits
      .filter(
        (h) =>
          !hits.some(
            (k) =>
              h !== k &&
              k.key.length >= h.key.length &&
              h.pos < k.pos + k.key.length - 1 &&
              k.pos < h.pos + h.key.length - 1,
          ),
      )
      .filter((h) => fields.includes(h.c))
      .sort((a, b) => a.pos - b.pos)
      .map((h) => id(h.c.index))
  }
  const main = matches(parts[0])
  const named = matches(parts.slice(1).join(' '))
  const reverse =
    exposureFirstOdds.test(parts[0]) ||
    (/\b(?:predicts?|affects?|influences?|effect of|impact of|association of)\b/i.test(parts[0]) &&
      !/\b(?:regress(?:ion)? .+ on|predicted by|predict .+ (?:from|using|with))\b/i.test(parts[0]))
  const outcome = main[reverse ? 1 : 0]
  const adjust = parts.length > 1 ? named : main.slice(2)
  return {
    outcome: outcome ?? '',
    ...eventFor(outcome ? cols[index(outcome)] : undefined),
    exposure: main[reverse ? 0 : 1] ?? '',
    adjust,
  }
}

export function regressionInput(
  table: Dataset,
  plan: RegressionPlan,
  cols = profile(table, 'common'),
) {
  const keys = [plan.outcome, plan.exposure, ...plan.adjust]
  if (plan.refine && !plan.patterns) throw Error('Choose the patterns to validate.')
  if (plan.patterns && !plan.investigation)
    throw Error('Exploratory checks require the reviewed investigation design.')
  if (plan.investigation && !plan.adjust.length)
    throw Error('Select at least one plausible pre-exposure adjustment to compare models.')
  if (plan.adjust.length > maxAdjust || new Set(keys).size !== keys.length)
    throw Error(
      'Choose distinct columns for the outcome, primary predictor and up to four adjustments. Linear regression here requires an adjustment.',
    )
  const risk = independentRisk(table, cols)
  if (risk) throw Error(risk)
  const fields = regressionFields(cols)
  const selected = keys.map((key, j) => {
    const c = fields.find((f) => id(f.index) === key)
    if (!c)
      throw Error(
        'Choose a continuous or binary outcome and numeric or two-level predictors. Identifiers are excluded.',
      )
    if (!j && c.distinct === 2 && plan.event !== 0 && plan.event !== 1)
      throw Error('Choose which outcome level counts as the event.')
    if (!j && c.distinct !== 2 && !plan.adjust.length && plan.event === undefined)
      throw Error(
        'Choose at least one adjustment variable for this linear model, or use Fit line for a single predictor.',
      )
    if (!j && c.distinct !== 2 && plan.event !== undefined)
      throw Error('Logistic regression needs a two-level outcome.')
    const levels =
      c.distinct === 2
        ? !j && plan.event === 0
          ? [...c.examples].reverse()
          : c.examples
        : undefined
    if (/[\p{Cc}\p{Cf}]/u.test(c.name) || levels?.some((v) => /[\p{Cc}\p{Cf}]/u.test(v)))
      throw Error(
        'Remove control characters and line breaks from variable names and category labels.',
      )
    if (c.name.length > 60 || levels?.some((v) => v.length > 40))
      throw Error('Shorten variable names to 60 characters and category labels to 40.')
    return { name: c.name, index: c.index, missing: c.missing, levels }
  })
  const values = selected.map(() => [] as number[])
  for (const row of table.rows) {
    if (selected.some((c) => isMissing(row[c.index], 'common'))) continue
    selected.forEach((c, j) =>
      values[j].push(c.levels ? c.levels.indexOf(row[c.index]) : Number(row[c.index])),
    )
  }
  const n = values[0].length
  if (n < keys.length + 3)
    throw Error(
      'Need at least ' +
        (keys.length + 3) +
        ' complete rows for this model and sensitivity check. Found ' +
        n +
        '.',
    )
  if (plan.event === undefined && new Set(values[0]).size < 3)
    throw Error('The outcome needs at least three distinct values among complete rows.')
  return { selected, values, n }
}

// Leave ordinary model requests and explicit execution targets on their existing paths.
export function multivariableGoal(question: string, attached = false) {
  const q = question.trim().toLowerCase().replace(/\s+/g, ' ')
  if (
    !q ||
    q.length > 2000 ||
    q.startsWith('/') ||
    /^(?:explain|define|teach|what (?:is|are) (?:an? |the term )|how (?:do|can|should) (?:i|we))\b/.test(
      q,
    ) ||
    /\b(?:do not|don['’]t|never|without|avoid|instead of|no (?:analysis|adjustment)|only explain|write code|nf-core|pipeline|papers?|studies|published|pubmed|literature|publications?|search|clinical trials?|survival|hazards?|cox|expression|gwas|proteomics|nextflow|slurm|python|podman|docker|container|background)\b/.test(
      q,
    )
  )
    return false
  if (poolingGoal(q)) return true
  const data = /\b(?:csv|tsv|spreadsheet|table|data|dataset|file|cohort)\b/.test(q)
  if (
    (siteGoal(q) || transportGoal(q)) &&
    (attached || data || /\b(?:models?|regress\w*|cohorts|datasets|ridge|imputation)\b/.test(q))
  )
    return true
  const comparison =
    (validationGoal(q) && /\b(?:fit|train\w*|predict\w*|model|regress\w*|adjust\w*)\b/.test(q)) ||
    ((attached || data) &&
      /\b(?:explain(?:s|ed)? (?:the |this )?(?:association|relationship|difference)|explained by)\b/.test(
        q,
      )) ||
    /\b(?:confound\w*|competing explanations?|compare (?:the |different |several )?(?:adjusted |nested |alternative |regression |unadjusted and adjusted )?models|multivariable investigation)\b/.test(
      q,
    )
  const investigate =
    /\b(?:investigat\w*|explore|sensitive|sensitivity|robust\w*|holds? up|still)\b/.test(q) &&
    /\b(?:multivariable|adjust\w*|covariates?|control\w* for)\b/.test(q)
  const patterns = patternGoal(q)
  if (
    patterns &&
    /\b(?:in a subgroup|subset|not|no (?:interactions?|subgroups?|nonlinear|curvature)|log\d*|ln|sqrt|gene|genetic|drug interactions?|protein interactions?)\b/.test(
      q,
    )
  )
    return false
  if (
    patterns &&
    (patterns !== 'curvature' ||
      /\b(?:adjust\w*|control\w* for|regression|covariates?|multivariable|confound\w*|account\w* for)\b/.test(
        q,
      ))
  ) {
    return (
      attached ||
      data ||
      /\b(?:predicts?|association|effect|relationship|adjust\w*|regress\w*|outcome|exposure|associated)\b/.test(
        q,
      )
    )
  }
  if (!comparison && !investigate) return false
  return (
    attached ||
    data ||
    /\b(?:predicts?|associated|relationship|association|related|differs?|regress\w*|by|vs|versus|between|exposure|outcome)\b/.test(
      q,
    )
  )
}

// Timing and causal roles cannot be inferred from the associations in the file.
// Suggest a narrow set of recognizable fields, never rank by their fitted effects.
export function candidateReason({ name, distinct }: Columns[number]) {
  const label = name
    .toLowerCase()
    .replace(/\s*\([^()]*\)\s*$/, '')
    .replace(/[_.-]+/g, ' ')
    .trim()
  if (
    /\b(?:post\w*|after|change|response|outcome|event|follow|endpoint|death|discharge|delta|id|date)\b/.test(
      label,
    )
  )
    return ''
  if (
    distinct !== 2 &&
    /^(?:baseline )?(?:site|center|centre|batch|study site|sex|smoking status)$/.test(label)
  )
    return ''
  if (/^(?:baseline |maternal )?age(?: years| in years| at baseline)?$/.test(label))
    return 'Age at measurement'
  if (/^(?:biological )?sex$/.test(label)) return 'Population composition'
  if (/^(?:pre exposure|pretreatment|pre treatment|baseline)\s+\w/.test(label))
    return 'Labeled as a baseline measurement'
  if (/^(?:smoking|smoker|smoking status|bmi|body mass index|pack years)$/.test(label))
    return 'Possible baseline health factor'
  if (/^(?:site|study site|center|centre|batch)$/.test(label))
    return 'Possible site or measurement differences'
  return ''
}

function investigationQuestion(question: string) {
  const modifier = question.match(
    /^(?:does|could|can|might)\s+(.+?)\s+modify (?:the )?((?:effect|impact) of .+)$/i,
  )
  if (modifier) {
    const [main, adjustments] = modifier[2].split(adjustmentClause)
    return (
      main.replace(/[?.!]$/, '') +
      ' vary by ' +
      modifier[1] +
      (adjustments ? ' adjusting for ' + adjustments : '')
    )
  }
  // Keep proposed explanations out of the primary roles when they come first.
  const prefix = question.match(
    /^(?:could|might|can|does|do|did|would)\s+(.+?)\s+(?:confound|explain)\s+(.+)$/i,
  )
  const reordered = prefix ? prefix[2] + ' adjusting for ' + prefix[1] : question
  return reordered.replace(/\b(?:be |is )?explained by\b/i, 'adjusting for')
}

export function investigationDraft(question: string, cols: Columns) {
  if (poolingGoal(question))
    return autoMissingGoal(question)
      ? regressionDraft(question, cols)
      : { ...regressionDraft(question, cols), pool: true as const }
  if (!multivariableGoal(question, true)) return regressionDraft(question, cols)
  const requested = investigationQuestion(question)
  const patterns = patternGoal(requested)
  const plan = regressionDraft(requested, cols)
  if (patterns && adjustmentClause.test(requested)) {
    // A named modifier may precede an explicit adjustment clause.
    const modifiers = regressionDraft(requested.split(adjustmentClause)[0], cols).adjust
    plan.adjust = [...new Set([...modifiers, ...plan.adjust])]
  }
  const candidates = regressionFields(cols).filter(
    (c) => candidateReason(c) && ![plan.outcome, plan.exposure].includes(id(c.index)),
  )
  const propose =
    plan.outcome &&
    plan.exposure &&
    !plan.adjust.length &&
    !adjustmentClause.test(requested) &&
    candidates.length <= maxAdjust
  return {
    ...plan,
    investigation: true as const,
    ...(patterns ? { patterns, refine: true as const } : {}),
    adjust: propose ? candidates.map((c) => id(c.index)) : plan.adjust,
  }
}
