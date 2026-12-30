import type { Settings } from './chatReplay.ts'
import type { Dataset } from './dataset.ts'
import { isMissing } from './descriptive.ts'

// Routing decides which built-in calculation resembles a question. This module
// checks the reverse. Every word must be explained by the calculation that
// would run, by the columns it uses, or by ordinary phrasing. An unknown word
// is reported, never ignored, so the lists below may be incomplete safely.

const compile = (phrases: string) =>
  new RegExp('\\b(?:' + phrases.trim().split(/\s*\n\s*/).join('|') + ')\\b', 'gi')
const list = (words: string) => words.trim().split(/\s+/).join('|')

// How the data may be handled asks nothing of an analysis. These count only next to the data, since
// “sensitive” can also name a group of cell lines.
const handling =
  '(?:confidential|sensitive|private|internal|unpublished|proprietary|identifiable|de-?identified)'

const ordinary = compile(`
${list(`a an the this that these those it its they them their there here of in on at to from by for
with as into via per and or but so if than whether how much is are was were be been being am do does
did done doing has have had having can could would will shall should may might let lets me my mine our
ours us we i you your please thanks thank hi hello hey just also too both either each every all any
some such which what who whom whose while when about regarding between across versus vs against
then first next finally now again same overall general generally really actually`)}
${list(`want need like know learn see look looks looking find finds found finding findings tell show
shows give get make made create draw run running use uses using used perform carry conduct calculate
compute estimate estimates estimated determine decide choose pick select test tests testing tested
hypothesis check checks analyse analyze analyses analysis analytical explore exploring examine assess
evaluate investigate investigation study understand compare compared compares comparing comparison
comparisons help try apply include including provide prepare write generate summarise summarize
describe interpret interpretation explain assuming following out up`)}
${list(`report reports reproducible reproduce figure figures plot plots plotted graph graphs chart
charts visualize visualise visualization display output result results summary methods method approach
approaches model models statistic statistics statistical statistically question objective best
appropriate suitable supported simple basic brief short clear full complete detailed section text`)}
${list(`data dataset datasets table tables file files csv tsv spreadsheet sheet column columns variable
variables field fields measurement measurements measure measures measured level levels value values
concentration concentrations reading readings outcome outcomes predictor predictors exposure response
participant participants patient patients subject subjects individual individuals people person sample
samples observation observations row rows cohort trial experiment`)}
publication[- ](?:ready|quality)
use (?:the )?ai
independent (?:rows|observations|participants|samples|groups)
two (?:groups?|arms?|variables|measurements|columns)
${handling} (?:data|datasets?|tables?|files?|records?)
(?<=\\b(?:data|datasets?|tables?|files?|this|these|it) (?:is|are) )${handling}
`)

const relation = `
${list(`differ differs differed different difference differences vary varies varied variation higher
lower greater larger smaller bigger more less highest lowest increase increases increased decrease
decreases decreased reduce reduces reduced raise raises raised elevated similar effect effects affect
affects influence influences impact relate relates related relation relationship relationships associate
associated association associations link linked links connected depend depends track tracks tracking
strong strongly strength weak weakly pattern patterns`)}
(?:track|move|vary|change)s? (?:together|in tandem)
go(?:es)? (?:up|together|down)
`
const inference = `
${list('significant significantly significance')}
p[- ]?values?
95 ?%? ?(?:(?:confidence )?intervals?|ci'?s?)
(?:confidence )?intervals?
ci'?s?
two[- ](?:sided|tailed)
`
const grouping = list(
  'group groups grouped arm arms treatment treatments condition conditions category categories',
)
const spread = 'means?\naverages?\nsd\nstandard deviations?\ndistributions?\nbox[- ]?plots?'
const welch = `${inference}
welch(?:'s|s)?
(?:unpaired|independent|two[- ]samples?)(?: samples?)?(?=[- ](?:samples? )?(?:welch(?:'s|s)? )?t[- ]?tests?)
t[- ]?tests?
unequal variances?
effect sizes?
`
const correlation = `
correlat\\w*
(?:pearson|spearman)(?:'s|s)?
rank correlations?
coefficients?
scatter ?plots?
scatter
linear(?= (?:relat|associat|correlat))
linearly
monotonic(?:ally)?
`
const adjustment = `
regress\\w*
after (?=adjust|control|account)
adjust\\w*
control(?:led|ling|s)?
account(?:ed|ing|s)?
covariates?
confounders?
multivaria\\w*
multiple (?=(?:linear |logistic )?regression)
predict(?:s|ed|or|ors)?
coefficients?
slopes?
fit(?:s|ted|ting)?
robustness
robust (?:standard errors?|ses?|intervals?|variances?)
sensitivity
`
const linear = 'linear(?:ly)?\nols\nordinary least squares\nhc3'
const logistic = 'logistic\nodds(?:[- ]ratios?)?\nbinary\nlikely\nrisk(?! (?:differences?|ratios?))\nevents?'
const screening = `
outliers?
influential
unexpected
unusual
surprising
sensitiv(?:e|ity)
robustness
robust(?= (?:to|against|across|in)\\b|[.?!,]|$)
holds? up
drive[ns]?
explor(?:e|es|atory)
profile
multi[- ]step
tend(?:s|ency)?
predict(?:s|ed)?
explain(?:s|ed)?
`
const curves = 'curves?\ncurved\nnon[- ]?linear\\w*\nquadratic\nlinear(?:ly)?\ntrends?\nfits?\nslopes?'
const refinements =
  'interactions?\neffect modification\nnon[- ]?linear\\w*\ncurvature\nquadratic\npatterns?'
const longitudinal = `
mixed(?:[- ](?:effects?|models?))*
random (?:intercepts?|slopes?)
longitudinal
repeated (?:measures?|measurements?|visits?)
trajector\\w*
trends?
growth
slopes?
fit(?:s|ted|ting)?
over time
time
chang(?:e|es|ed)
visits?
follow[- ]?up
drop[- ]?outs?
missing(?:ness)?
sensitivity
bias
`
// The mixed planner adds these comparisons whenever a question names them.
const longitudinalModels = `
(?:natural |cubic )*splines?
quadratic
non[- ]?linear\\w*
curvature
(?:(?:participant|subject)[- ]level )?cross[- ]?validat\\w*
held[- ]out
(?:individual|participant[- ]specific) slopes?
irregular
uneven
unbalanced
varying (?:times|schedules)
schedules?
informative
aic
(?:multiple )?imput\\w*
pool(?:ed|ing)?
uncertainty
errors?
`
const validation = `
validat\\w*
(?:second|another|other|new|separate|independent|external|different|unseen)(?: validation)? (?:cohorts?|tables?|datasets?|data|files?|populations?|sites?|hospitals?)
external(?:ly)?
generali[sz]e\\w*
replicat\\w*
transport\\w*
sites?
hospitals?
institutions?
clinics?
corrective strategies
corrections?
recalibrat\\w*
`
const survival = `${validation}
cox
survival
train(?:s|ed|ing)?
fit(?:s|ted|ting)?
hold up
hazards?
risk
predict\\w*
calibrat\\w*
discriminat\\w*
performance
`
const cohorts = `${relation}${adjustment}${screening}${curves}${correlation}
${refinements}
${validation}
${grouping}
${spread}
cohorts?
consisten\\w*
confound\\w*
(?:natural |restricted |cubic )*splines?
(?:adjusted )?prediction
performance
population differences?
populations?
missing(?:ness)?(?:[- ]data)?
(?:multiple )?imput\\w*
verif(?:y|ied)
(?:shared |isolated )?(?:runner|container)
browser
r(?: and python)?
python(?: and r)?
diagnos\\w*
why
fail(?:s|ed|ure)?
chang(?:e|es|ed|ing)
(?:competing|alternative|rival) (?:hypotheses|explanations|models|specifications|model specifications)
explanations?
different (?:models|specifications|model specifications)
specifications
(?:additional|further|follow[- ]?up)
propose[sd]?
formulate[sd]?
develop(?:ed)?
design(?:ed)?
execute[sd]?
autonomously
revis(?:e|es|ed|ing)
updat(?:e|es|ed|ing)
conclusions?
odds(?:[- ]ratios?)?
logistic
one report
direction
conflict\\w*
disagree\\w*
hold(?:s|ing)?
potential
possible
baseline
iterat\\w*
experiments?
`

const cache = new Map<string, RegExp>()
function vocabulary(phrases: string) {
  let found = cache.get(phrases)
  if (!found) cache.set(phrases, (found = compile(phrases)))
  return found
}

type Token = { text: string; start: number; end: number }
function tokens(text: string): Token[] {
  return [...text.matchAll(/[\p{L}\p{N}]+/gu)].map((m) => ({
    text: m[0].toLowerCase(),
    start: m.index,
    end: m.index + m[0].length,
  }))
}
const same = (a: string, b: string) =>
  a === b || (b.length > 2 && a === b + 's') || (a.length > 2 && b === a + 's')

type Scope = {
  label: string
  words: string
  // Columns in the calculation, then the subset whose categories are compared.
  columns: number[]
  groups: number[]
}

function levels(table: Dataset, column: number) {
  const found = new Set<string>()
  for (const row of table.rows) {
    if (!isMissing(row[column], 'common')) found.add(row[column].trim())
    if (found.size > 30) return []
  }
  return [...found]
}

const position = (key: string) => Number(key.slice(1)) - 1
const join = (names: string[]) =>
  names.length > 1 ? names.slice(0, -1).join(', ') + ' and ' + names.at(-1) : (names[0] ?? '')

export function scopeOf(table: Dataset, settings: Settings): Scope | undefined {
  const name = (i: number) => table.columns[i]
  if (settings.kind === 'table') {
    const { operation, x, y } = settings.plan
    const columns = [x, ...(y ? [y] : [])].map(position)
    const [a, b] = columns.map(name)
    if (operation === 'groups' && y)
      return {
        label:
          settings.method === 'welch'
            ? `a Welch two-sample t-test of ${a} by ${b}`
            : `group summaries of ${a} by ${b}, with no hypothesis test`,
        words: relation + grouping + '\n' + spread + (settings.method === 'welch' ? welch : ''),
        columns,
        groups: [columns[1]],
      }
    if (operation === 'scatter' && y)
      return {
        label: `Pearson and Spearman correlations of ${a} and ${b}, with no hypothesis test`,
        words: relation + correlation,
        columns,
        groups: [],
      }
    if (operation === 'counts')
      return {
        label: `counts of ${a}`,
        words: 'counts?\nfrequenc(?:y|ies)\ncategor(?:y|ies)\nnumbers?',
        columns,
        groups: columns,
      }
    if (operation === 'summary')
      return {
        label: `a descriptive summary of ${a}`,
        words: spread + '\ndescriptive\nmedians?\nquartiles?\nranges?\nminimum\nmaximum',
        columns,
        groups: [],
      }
    return
  }
  if (settings.kind === 'regression') {
    const { outcome, exposure, adjust, event, external, patterns } = settings.plan
    const columns = [outcome, exposure, ...adjust].map(position)
    return {
      label:
        (event === undefined ? 'a linear regression of ' : 'a logistic regression of ') +
        name(columns[0]) +
        ' on ' +
        name(columns[1]) +
        (adjust.length ? ', adjusting for ' + join(columns.slice(2).map(name)) : '') +
        (external ? ', validated on the second file' : ''),
      words:
        relation +
        inference +
        adjustment +
        grouping +
        '\n' +
        (event === undefined ? linear + '\nmeans?' : logistic) +
        '\n' +
        refinements +
        (patterns ? '\n' + curves : '') +
        (external ? validation : ''),
      columns,
      groups: event === undefined ? [columns[1]] : columns.slice(0, 2),
    }
  }
  if (settings.kind === 'exploratory') {
    const { outcome, predictor, method } = settings.plan
    const columns = [position(outcome), position(predictor)]
    const pair = `${name(columns[0])} by ${name(columns[1])}`
    const curve = method === 'curve'
    return {
      label:
        (curve
          ? 'linear and quadratic fits of '
          : method === 'groups'
            ? 'Welch group comparisons of '
            : 'an exploratory comparison of ') +
        pair +
        ', with an outlier check',
      words:
        relation +
        inference +
        screening +
        (method === 'groups' ? '' : curves + '\nregression\n') +
        (curve ? '' : grouping + '\n' + spread + welch),
      columns,
      groups: curve ? [] : [columns[1]],
    }
  }
  if (settings.kind === 'mixed') {
    const { subject, time, outcome, group, compare, external, site } = settings.plan
    const columns = [outcome, time, subject, ...(group >= 0 ? [group] : [])]
    return {
      label:
        `a longitudinal mixed model of ${name(outcome)} over ${name(time)}` +
        (group >= 0 ? ' by ' + name(group) : '') +
        (external ? ', validated on the second file' : ''),
      words:
        relation +
        inference +
        longitudinal +
        (compare ? longitudinalModels : '') +
        (external || site ? validation : '') +
        (group >= 0 ? grouping : ''),
      columns,
      groups: group >= 0 ? [group] : [],
    }
  }
  if (settings.kind === 'survivalValidation') {
    const { time, event, predictors, horizon, unit } = settings.plan
    return {
      label:
        'a Cox model using ' + join(predictors.map(name)) + ', validated on the second file',
      words:
        relation + survival + String(horizon).replace('.', '\\.') + '[- ]?' + unit.replace(/s$/, 's?'),
      columns: [time, event, ...predictors],
      groups: [],
    }
  }
}

// Mark whole phrases first. A column or category must match as a sequence, so
// "week 8" cannot be explained by an unrelated column that contains an 8.
function explain(question: string, table: Dataset, scope: Scope) {
  const words = tokens(question)
  const known = words.map(() => false)
  const mark = (start: number, end: number) =>
    words.forEach((w, i) => {
      if (w.start >= start && w.end <= end) known[i] = true
    })
  function phrase(text: string, exact = false) {
    const parts = tokens(text)
    const hits: number[] = []
    if (!parts.length) return hits
    for (let i = 0; i + parts.length <= words.length; i++)
      if (
        parts.every((p, j) => same(words[i + j].text, p.text)) &&
        // A one-letter category such as A must not match an article.
        (!exact || question.slice(words[i].start, words[i + parts.length - 1].end) === text)
      )
        hits.push(i)
    return hits.flatMap((i) => parts.map((_, j) => i + j))
  }
  for (const pattern of [ordinary, vocabulary(scope.words)])
    for (const match of question.replaceAll('’', "'").matchAll(pattern))
      mark(match.index, match.index + match[0].length)
  // Possessives and contractions belong to the word before them.
  words.forEach((w, i) => {
    if (i && /^['’]$/.test(question.slice(words[i - 1].end, w.start)) && /^(?:s|re|ve|ll|d|m)$/.test(w.text))
      known[i] = true
  })
  for (const column of scope.columns) {
    const title = table.columns[column]
    const parts = tokens(title)
    const named = [title, title.replace(/\s*\([^()]+\)\s*$/, '')].flatMap((s) => phrase(s))
    for (const i of named) known[i] = true
    words.forEach((w, i) => {
      if (
        parts.some(
          (p) =>
            (same(w.text, p.text) && !/^\d+$/.test(p.text)) ||
            // Temperature may name a column labelled Temp. If the label already
            // appears, a longer word such as smokers is a separate request.
            (!named.length && p.text.length > 2 && w.text.length > 4 && w.text.startsWith(p.text)),
        )
      )
        known[i] = true
    })
  }
  const partial: boolean[] = []
  for (const column of scope.groups) {
    const all = levels(table, column)
    const named = all.map((value) => phrase(value, value.length === 1)).filter((hits) => hits.length)
    // Two named doses out of three describe a comparison that omits the third.
    const subset = all.length > 2 && named.length > 1 && named.length < all.length
    for (const hits of named)
      for (const i of hits) {
        const number = /^\d+$/.test(words[i].text) && named.length < all.length
        if (subset || number) partial[i] = true
        else known[i] = true
      }
  }
  partial.forEach((missing, i) => {
    if (missing) known[i] = false
  })
  return { words, known }
}

const maxParts = 8
const maxLength = 60

function leftovers(question: string, words: Token[], known: boolean[]) {
  const parts: string[] = []
  let start = -1
  words.forEach((word, i) => {
    if (known[i]) return
    if (start < 0) start = i
    const next = words[i + 1]
    // Join neighbours so the notice quotes the question, such as “90% power”.
    if (next && !known[i + 1] && !/[.?!,;:()]\s|\n/.test(question.slice(word.end, next.start)))
      return
    parts.push(
      question
        .slice(words[start].start, word.end + (question[word.end] === '%' ? 1 : 0))
        .replace(/[\p{Cc}\p{Cf}\s]+/gu, ' ')
        .slice(0, maxLength)
        .trim(),
    )
    start = -1
  })
  const unique = parts.filter(
    (part, i) => parts.findIndex((p) => p.toLowerCase() === part.toLowerCase()) === i,
  )
  return unique.length > maxParts
    ? [...unique.slice(0, maxParts - 1), unique.length - maxParts + 1 + ' more']
    : unique
}

export function uncovered(question: string, table: Dataset, scope: Scope) {
  const { words, known } = explain(question, table, scope)
  return leftovers(question, words, known)
}

// Before a model selects columns, any eligible column may still be used.
// Report only words that no available calculation could account for.
export function uncoveredForPlanner(
  question: string,
  table: Dataset,
  fields: { id: string; kind: string }[],
  twoFiles = false,
) {
  const columns = fields.map((f) => position(f.id))
  return uncovered(question, table, {
    label: '',
    words: twoFiles ? cohorts :
      relation + inference + adjustment + linear + '\n' + logistic + screening + curves + '\n' +
      refinements + '\n' + grouping + '\n' + spread + welch,
    columns,
    groups: columns.filter((_, i) => fields[i].kind !== 'continuous'),
  })
}

export function cohortScope(table: Dataset, columns: string[], label: string): Scope {
  const used = columns.map(position)
  return { label, words: cohorts, columns: used, groups: used.slice(0, 2) }
}

export const quoted = (parts: string[]) => parts.map((p) => '“' + p + '”').join(', ')

export class UncoveredRequest extends Error {
  parts: string[]
  label: string
  // Reuse the reviewed model selection if the researcher accepts it.
  selection?: unknown
  constructor(parts: string[], label: string, selection?: unknown) {
    super(
      'This analysis would not cover ' +
        quoted(parts) +
        '. The closest calculation here is ' +
        label +
        '. Nothing was calculated.',
    )
    this.name = 'UncoveredRequest'
    this.parts = parts
    this.label = label
    this.selection = selection
  }
}

// Stop unless the researcher accepted these exact words.
export function requireCoverage(
  question: string,
  table: Dataset,
  scope: Scope | undefined,
  accepted: string[] = [],
  selection?: unknown,
) {
  if (!scope) return []
  const parts = uncovered(question, table, scope)
  if (parts.some((part) => !accepted.includes(part)))
    throw new UncoveredRequest(parts, scope.label, selection)
  return parts
}

// Saved text feeds reports, exports and follow-up questions. Carry the
// limitation there instead of relying on each reader to check the run record.
export function coverageNote(parts?: string[]) {
  return parts?.length ? 'Not covered by this result · ' + quoted(parts) + '\n' : ''
}

export function withCoverage<
  R extends { uncovered?: string[] },
  T extends { text: string; run?: R },
>(result: T, parts: string[]): T {
  if (!parts.length || !result.run) return result
  const text = coverageNote(parts) + result.text
  if (text.length > 4000 && result.text.length <= 4000)
    throw Error('This summary exceeds 4,000 characters. Shorten the question.')
  return { ...result, text, run: { ...result.run, uncovered: parts } }
}
