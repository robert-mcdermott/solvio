import { columnKind, id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile } from './descriptive.ts'
import { independentRisk, studyIntent } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'

export type RegressionPlan = { outcome: string; exposure: string; adjust: string[]; event?: 0 | 1 }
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
  if (regressionRequest(q)) return true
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

export function unsupportedRegression(q: string) {
  if (
    /[<>=]|\b(?:conditional logistic|case[ -]crossover|multinomial|ordinal|firth|penalized|relative risk|risk ratio|poisson|negative binomial|mixed|random effects?|repeated|longitudinal|paired|cluster\w*|weighted|matched|spline\w*|interactions?|interacting|quadratic|nonlinear|mediat\w*|imput\w*|stratif\w*|only|where|among|over \d|under \d|below|above|filter\w*|subset|excluding|exclude|transform\w*|log\d*|bootstrap|lasso|ridge|predictive|causal)\b/i.test(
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
  /\b(?:adjust(?:ed|ing)? (?:for|by)|control(?:ling|led)? for|account(?:ing)? for|with covariates?)\b/i
const fieldName = (name: string) => normalized(name.replace(/\s*\([^()]+\)\s*$/, ''))

// Surface a partially understood adjustment list before fitting a smaller model.
export function unmatchedAdjustments(question: string, cols: Columns, plan: RegressionPlan) {
  return unmatchedTerms(
    question,
    plan.adjust.map((key) => cols[index(key)].name),
  )
}

export function unmatchedTerms(question: string, selected: string[]) {
  const clause = question.split(adjustmentClause)[1]
  if (!clause) return ''
  const names = selected.map(fieldName)
  let remainder = normalized(
    clause.split(
      /[.;?!]|\b(?:and |then )?(?:plot|draw|show|report|write|check|graph|give|visualize|include|make|in (?:my|our|the|this))\b/i,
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
    /\b(?:predicts?|affects?|influences?|effect of|impact of|association of)\b/i.test(parts[0]) &&
    !/\b(?:regress(?:ion)? .+ on|predicted by|predict .+ (?:from|using|with))\b/i.test(parts[0])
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
