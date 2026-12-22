import { calculate, checkPlan, columnKind, id, index, type Plan } from './dataPlans.ts'
import { profile } from './descriptive.ts'
import type { Dataset } from './dataset.ts'
import { privateColumn } from './tableGuide.ts'
import { twoSidedT } from './expressionStats.ts'
import { snapshot, isSample, tableSummary } from './resultSummary.ts'
import type { GroupReport } from './comparison.ts'

export const studyMethods = {
  welch: 'Welch two-sample t-test',
  correlation: 'Pearson and Spearman correlations',
  distributions: 'Group summaries only',
}
export type StudyMethod = keyof typeof studyMethods

// Decline requests with additional design constraints. Never translate a
// filtered or adjusted analysis into an unadjusted comparison of all rows.
export function studyIntent(text: string): 'groups' | 'scatter' | 'auto' | undefined {
  const q = text.trim().toLowerCase().replace(/\s+/g, ' ')
  if (
    !q ||
    q.startsWith('/') ||
    q.length > 2000 ||
    /[<>=]|\b(?:not|never|don['’]t|avoid|without|only|exclud\w*|restrict\w*|subset|filter\w*|where|among|above|below|over \d+|under \d+|older|younger|greater than|less than)\b/.test(
      q,
    ) ||
    /\b(?:stratif\w*|adjust\w*|controlling|control for|account\w* for|regress\w*|covariates?|paired|matched|longitudinal|repeated|cluster\w*|weighted|before|after|baseline|follow[- ]?up|visits?|within|per patient)\b/.test(
      q,
    ) ||
    /\b(?:survival|hazard|expression|genes?|proteins?|pathways?|genome|gwas|meta.analysis|bootstrap|medians?|proportions?|odds|anova|nonparametric|wilcoxon|mann.whitney|one.sided|imput\w*|pubmed|literature|published|papers?|nextflow|pipeline)\b/.test(
      q,
    ) ||
    /^(?:please )?(?:explain|teach|define|how (?:do|can|should) (?:i|we))\b/.test(q)
  )
    return
  const report =
    /\b(?:report|methods|statistical test|significant\w*|confidence interval|p[ -]?value|welch\w*|t[ -]?test)\b/.test(
      q,
    )
  const difference = /\b(?:differ(?:s|ed|ent|ences?)?|vary|varies|higher|lower)\b/.test(q)
  const association =
    /\b(?:associated|association|related|relationship|track together|linked|correlated)\b/.test(q)
  if (difference && association) return
  if (/\b(?:t[ -]?test|welch\w*)\b/.test(q)) return 'groups'
  if (
    /\bcompare .+ (?:by|across|between) .+/.test(q) &&
    !/\b(?:then|summari[sz]e|correlate|count)\b/.test(q)
  )
    return 'groups'
  if (difference || (report && /\b(?:compar\w*|groups?|arms?|welch\w*|t[ -]?test)\b/.test(q)))
    return 'groups'
  if (association || (report && /\bcorrelat\w*\b/.test(q))) return 'scatter'
  if (report && /\b(?:analy[sz]e|analy[sz]is|explore)\b/.test(q)) return 'auto'
}

type Profile = ReturnType<typeof profile>
const design = /^(?:visit|date|time|timepoint|batch|year|zip|event|status|day|month|row|index)$/i
const groupName =
  /^(?:arm|group|treatment|condition|cohort|site|sex|exposure group|treatment group|study arm)$/i
const norm = (s: string) =>
  ' ' +
  s
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim() +
  ' '

export function studyColumns(
  cols: Profile,
  question: string,
  intent: ReturnType<typeof studyIntent> = studyIntent(question),
) {
  if (!intent) return
  const eligible = cols.filter((c) => !privateColumn(c.name) && !design.test(c.name) && c.distinct > 1)
  const group = (s: string) => groupName.test(s.replaceAll('_', ' '))
  const outcomes = eligible.filter(
    (c) => columnKind(c) === 'number' && !group(c.name) && c.distinct >= 3,
  )
  const groups = eligible.filter(
    (c) => c.distinct <= 12 && (group(c.name) || columnKind(c) === 'label' || c.distinct === 2),
  )
  const q = norm(question)
  const key = (name: string) => norm(name.replace(/\s*\([^()]+\)\s*$/, ''))
  const mentioned = (c: Profile[number]) => q.includes(key(c.name))
  const named = outcomes.filter(mentioned)
  const by = groups.filter(mentioned)
  // A named category can explain a difference in means. Never assign numeric
  // ranks to its labels just because the question used "associated".
  const categorical =
    intent === 'scatter' &&
    named.length === 1 &&
    by.length === 1 &&
    !/\b(?:correlat\w*|spearman|pearson|scatter)\b/i.test(question)
  const operation = categorical
    ? 'groups'
    : intent === 'auto'
      ? outcomes.length === 1 && groups.length
        ? 'groups'
        : outcomes.length === 2 && !groups.length
          ? 'scatter'
          : undefined
      : intent
  if (!operation) return
  const grouped = operation === 'groups'
  const partners = grouped ? groups : outcomes
  if (!outcomes.length || !partners.length || (!grouped && outcomes.length < 2)) return
  named.sort((a, b) => q.indexOf(key(a.name)) - q.indexOf(key(b.name)))
  const first = named.length === 1 || (!grouped && named.length === 2) ? named[0] : undefined
  const second = grouped
    ? by.length === 1
      ? by[0]
      : undefined
    : named.length === 2
      ? named[1]
      : undefined
  const plan: Plan = {
    operation,
    x: first ? id(first.index) : '',
    y: second ? id(second.index) : null,
    missing: 'common',
    unit: '',
    yUnit: '',
  }
  if (grouped && groups.length === 1 && /\b(?:groups?|arms?)\b/.test(q)) plan.y = id(groups[0].index)
  if (intent === 'auto') {
    plan.x = id(outcomes[0].index)
    if (grouped && groups.length === 1) plan.y = id(groups[0].index)
    if (!grouped) plan.y = id(outcomes[1].index)
  }
  return { outcomes, partners, plan }
}

export function independentRisk(table: Dataset, cols: Profile) {
  for (const c of cols) {
    const label = c.name.replace(/[ _-]/g, '')
    if (/^(?:visit|visitnumber|timepoint|pairid|familyid|clusterid|householdid)$/i.test(label))
      return 'Check the study design for repeated or clustered observations.'
    if (
      /^(?:id|identifier|(?:participant|subject|patient|person|donor|sample|animal)(?:id|identifier|number|key|code)?)$/i.test(
        label,
      ) &&
      (c.missing || c.distinct !== table.rows.length)
    )
      return 'Missing or repeated identifiers in ' + c.name + '. Check the unit of observation.'
  }
  return ''
}

export function critical95(df: number) {
  let lo = 0,
    hi = 16 // df >= 1, so the 97.5th percentile is at most 12.707
  for (let i = 0; i < 55; i++) {
    const mid = (lo + hi) / 2
    if (twoSidedT(mid, df) > 0.05) lo = mid
    else hi = mid
  }
  return hi
}

function contrast(r: GroupReport) {
  const [reference, target] = r.groups.filter((g) => g.value !== null)
  if (!reference?.statistics?.sampleSD || !target?.statistics?.sampleSD)
    throw Error('Each group needs at least two observations and nonzero variation.')
  const a = reference.statistics.sampleSD ** 2 / reference.observed
  const b = target.statistics.sampleSD ** 2 / target.observed
  const se = Math.sqrt(a + b)
  const df =
    1 / ((a / (a + b)) ** 2 / (reference.observed - 1) + (b / (a + b)) ** 2 / (target.observed - 1))
  const difference = target.statistics.mean - reference.statistics.mean
  const t = difference / se
  const hi = critical95(df)
  return {
    difference,
    se,
    df,
    t,
    p: twoSidedT(t, df),
    lower: difference - hi * se,
    upper: difference + hi * se,
  }
}

export function prepareStudy(table: Dataset, plan: Plan, cols = profile(table, 'common')) {
  if (
    !['groups', 'scatter'].includes(plan.operation) ||
    !plan.y ||
    plan.missing !== 'common' ||
    plan.unit ||
    plan.yUnit
  )
    throw Error('Choose two columns for this analysis.')
  const issue = checkPlan(table, plan, cols)
  if (issue) throw Error(issue)
  const x = cols[index(plan.x)],
    y = cols[index(plan.y)]
  if (
    privateColumn(x.name) ||
    privateColumn(y.name) ||
    x.distinct < 3 ||
    (plan.operation === 'scatter' && y.distinct < 3)
  )
    throw Error(
      'Use measurements with at least three distinct values. Keep identifiers out of the analysis.',
    )
  const result = calculate(table, plan)
  const r = result.report
  const risk = independentRisk(table, cols)
  if ('pearson' in r) {
    if (r.reason || r.observed < 3) throw Error(r.reason || 'At least three complete pairs are needed.')
    return { method: 'correlation' as const, result, reason: risk, included: r.observed }
  }
  if (!('groups' in r)) throw Error('Expected grouped measurements.')
  const groups = r.groups.filter((g) => g.value !== null)
  const included = groups.reduce((n, g) => n + g.observed, 0)
  if (!included) throw Error('No measurements have a group label.')
  const reason =
    risk ||
    (groups.length !== 2
      ? 'This comparison has more than two groups.'
      : groups.some((g) => !g.statistics?.sampleSD)
        ? 'Each group needs at least two observations and nonzero variation for this test.'
        : '')
  return { method: reason ? ('distributions' as const) : ('welch' as const), result, reason, included }
}

const fmt = (v: number) => String(+v.toPrecision(6))
const missing =
  'Blanks, NA, N/A and NULL were treated as missing. No imputation. Missing data may bias the estimates.'

export function runStudy(table: Dataset, plan: Plan, method: StudyMethod) {
  const { result, reason, included, method: suggested } = prepareStudy(table, plan)
  if (method !== suggested && !(method === 'distributions' && suggested === 'welch'))
    throw Error('The method does not match these data.')
  const synthetic = isSample(table)
  const r = result.report
  const coverage =
    included +
    ' of ' +
    table.rows.length +
    ' rows analyzed · ' +
    (table.rows.length - included) +
    ' excluded.'
  if ('pearson' in r) {
    const base = tableSummary(result, synthetic)
    const direction = (value: number | null) =>
      !value ? 'zero' : value > 0 ? 'positive' : 'negative'
    const linear = direction(r.pearson)
    const rank = direction(r.spearman)
    const text = [
      base.text,
      linear === rank
        ? 'Both coefficients are ' + linear + ' in the observed pairs.'
        : 'The coefficients differ in direction. Inspect the scatter plot before interpreting the pattern.',
      coverage,
      'Descriptive estimates only. Pearson measures linear association. Spearman uses midranks for ties. Both use the same complete pairs.',
      reason,
      missing,
      'These unadjusted associations cannot establish causation. Inspect outliers and nonlinearity.',
    ]
      .filter(Boolean)
      .join('\n')
    return { result, report: r, snapshot: { ...base, text } }
  }
  if (!('groups' in r)) throw Error('Expected a group comparison.')
  const groups = r.groups.filter((g) => g.value !== null)
  const unknown = r.groups.find((g) => g.value === null)
  const effect = method === 'welch' ? contrast(r) : null
  const notes = [
    r.column.name + ' by ' + r.groupBy.name,
    coverage,
    ...groups.map(
      (g) =>
        g.value +
        ' · ' +
        g.observed +
        '/' +
        g.count +
        ' measured · mean ' +
        (g.statistics ? fmt(g.statistics.mean) : 'unavailable') +
        ' · sample SD ' +
        (g.statistics?.sampleSD == null ? 'unavailable' : fmt(g.statistics.sampleSD)),
    ),
    unknown
      ? 'Rows excluded for missing group labels · ' +
        unknown.count +
        '. These appear separately in the box plot.'
      : '',
    ...(effect
      ? [
          groups[1].value +
            ' minus ' +
            groups[0].value +
            ' · mean difference ' +
            fmt(effect.difference) +
            ' (95% CI ' +
            fmt(effect.lower) +
            ' to ' +
            fmt(effect.upper) +
            ').',
          'Two-sided Welch t = ' +
            fmt(effect.t) +
            ' · df ' +
            fmt(effect.df) +
            ' · p ' +
            (effect.p < 1e-15 ? '< 1e-15' : '= ' + fmt(effect.p)) +
            '.',
          effect.lower <= 0 && effect.upper >= 0
            ? 'The interval includes zero. This does not establish equivalence.'
            : 'The interval excludes zero under the stated assumptions.',
          'This test assumes independent observations. Check the sampling unit. Separate sample variances and Welch–Satterthwaite degrees of freedom. Check skew and outliers, especially in small groups.',
        ]
      : [reason, 'Descriptive summaries only. No hypothesis test was run.']),
    missing,
    'Unadjusted comparison. Causal effects cannot be inferred.',
  ].filter(Boolean)
  const summary = snapshot(
    studyMethods[method],
    'Mean ' + r.column.name,
    groups.flatMap((g) =>
      g.statistics
        ? [{ label: String(g.value) + ' (n=' + g.observed + ')', value: g.statistics.mean }]
        : [],
    ),
    notes,
    synthetic,
  )
  return { result, report: { ...r, effect }, snapshot: summary }
}
