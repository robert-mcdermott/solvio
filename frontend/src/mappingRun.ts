import type { Turn } from './api.ts'
import { jsonFingerprint } from './chatReplay.ts'
import { readDataset, type Dataset } from './dataset.ts'
import { measurement, profile, isMissing, sum } from './descriptive.ts'
import { mappingOperation, reviewDictionaries, type DictionaryReview } from './dictionaryReview.ts'
import { factorPlan, factorStudy, factorRequest } from './factorStudy.ts'
import { identities, type ValidationTrace } from './factorValidation.ts'
import { independentRisk } from './studyAnalysis.ts'
import type { Snapshot } from './resultSummary.ts'

type Score = {
  wins: number
  score: number
  supported: boolean
  retained: string[]
  gains: number[]
}
type Specification = { outcome: string; factors: string[] }
export type MappingRun = Specification & {
  version: 1
  reviewId: string
  reviewHash: string
  sources: DictionaryReview['sources']
  copies: string[]
  metric: 'Brier score' | 'RMSE'
  complete: number[]
  totals: number[]
  after: Score
  baseline: number
  before?: Score
  paired?: number[]
}
type Inputs = Parameters<typeof reviewDictionaries>[0]
const fmt = (v: number) => String(+v.toPrecision(5))
const permitted = ['Aligned', 'Convert', 'Recode']
export function applyIntent(text: string) {
  return (
    /^(?:(?:please|now|can you|could you) )?(?:apply|use|implement|accept|run|re-?run|repeat|validate|harmoni[sz]e)\b.*\b(?:mappings?|crosswalk|harmoni[sz](?:e|ed|ation)|reviewed conversions?)\b/i.test(
      text.trim(),
    ) ||
    /^(?:(?:please|now|can you|could you) )?(?:re-?run|repeat) (?:the )?(?:cross-cohort |external )?validation\b/i.test(
      text.trim(),
    ) ||
    /^(?:please )?harmoni[sz]e (?:them|the cohorts|these cohorts|the data)\b/i.test(text.trim())
  )
}

export function requestModel(
  text: string,
  review: DictionaryReview,
  turns: Turn[],
  table: Dataset,
): Specification {
  const goal = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(
      /[.?!]\s*(?:did|does|do|has|have|how|what|which)\b[^.?!]*\b(?:conclusions?|findings?|change\w*|hold up|differ\w*)$/i,
      '',
    )
  if (
    !applyIntent(goal) ||
    /\b(?:without|except|exclude|exclude[d]?|omit|only|not|don['’]t|private|no|instead|drop|skip|send|share|publish|upload|impute|subgroup|interaction|cox|survival|stratify)\b/i.test(
      goal,
    )
  )
    throw Error(
      'Specify the outcome and predictor names for a browser validation saved in chat. No files were changed.',
    )
  const suffix = goal
    .match(/\b(?:for|predicting|predict|outcome|predicts)\s+(.+)$/i)?.[1]
    ?.replace(/^(?:the )?outcome\s+/i, '')
    .replace(
      /[, ]+(?:and |then )?(?:tell me |see |check |assess |explain )?(?:if |whether |what |how ).*$/i,
      '',
    )
  const request = suffix ? factorRequest('What predicts ' + suffix) : undefined
  if ((suffix || /\b(?:using|with|based on)\b/i.test(goal)) && !request)
    throw Error('Name one outcome and optionally two to seven factors after “using”.')
  const prior = turns
    .slice()
    .reverse()
    .find((t) => {
      const run = t.attachment?.run
      return (
        t.status === 'complete' &&
        run?.input === review.sources[2].sha256 &&
        run.settings.kind === 'factors' &&
        run.settings.plan.external === review.sources[3].sha256 &&
        !run.settings.plan.transport &&
        (!request ||
          table.columns[run.settings.plan.outcome]?.toLowerCase() === request.outcome.toLowerCase())
      )
    })?.attachment?.run
  if (!request?.factors && prior?.settings.kind === 'factors') {
    const plan = prior.settings.plan
    return {
      outcome: table.columns[plan.outcome],
      factors: plan.predictors.map((i) => table.columns[i]),
    }
  }
  if (!request)
    throw Error(
      'Which outcome should I validate? Ask “Apply the mappings and rerun validation for [outcome] using [predictors]”. Reference fields include ' +
        review.rows
          .filter((r) => permitted.includes(r.decision))
          .map((r) => r.a)
          .slice(0, 10)
          .join(', ') +
        '.',
    )
  const plan = factorPlan(table, request)
  return {
    outcome: table.columns[plan.outcome],
    factors: plan.predictors.map((i) => table.columns[i]),
  }
}

function safeCell(s: string) {
  if (/[\p{Cc}\p{Cf}]/u.test(s) || (/^[=+@-]/.test(s) && measurement(s) === null))
    throw Error('Use spreadsheet-safe identifiers, headers and category codes in the source files.')
  return '"' + s.replaceAll('"', '""') + '"'
}
async function copy(name: string, columns: string[], rows: string[][]) {
  const csv = [columns, ...rows].map((r) => r.map(safeCell).join(',')).join('\r\n') + '\r\n'
  const table = await readDataset(new File([csv], name))
  if (!table.sha256) throw Error('Use HTTPS or localhost to verify analysis copies.')
  return { csv, table, hash: table.sha256 }
}
export function interval(raw: number[], adjusted: number[], root = false) {
  if (raw.length !== adjusted.length)
    throw Error('The two comparisons require identical observations.')
  const diff = raw.map((loss, i) => loss - adjusted[i])
  let seed = 871
  const means = Array.from({ length: 500 }, () => {
    let total = 0,
      before = 0,
      after = 0
    for (let i = 0; i < diff.length; i++) {
      seed = (seed * 16807) % 2147483647
      const k = seed % diff.length
      total += diff[k]
      if (root) {
        before += raw[k]
        after += adjusted[k]
      }
    }
    return root
      ? Math.sqrt(before / diff.length) - Math.sqrt(after / diff.length)
      : total / diff.length
  }).sort((a, b) => a - b)
  const change = root
    ? Math.sqrt(sum(raw) / diff.length) - Math.sqrt(sum(adjusted) / diff.length)
    : sum(diff) / diff.length
  return [change, means[12], means[487]]
}

function score(training: Dataset, validation: Dataset, metric: MappingRun['metric'], n: number) {
  const plan = {
    outcome: 1,
    predictors: Array.from({ length: n }, (_, j) => j + 2),
    automatic: false,
    external: validation.sha256!,
  }
  let trace: ValidationTrace | undefined
  const { report, snapshot } = factorStudy(training, plan, validation, undefined, (values) => {
    trace = values
  })
  if (!('diagnostics' in report) || !report.diagnostics || !trace?.errors.length)
    throw Error('External comparison failed.')
  const measure = (x: number) => (metric === 'RMSE' ? Math.sqrt(x) : x)
  const summary: Score = {
    wins: report.wins,
    score: measure(report.mse),
    supported: report.mse < report.nullMse && report.wins >= 488,
    retained: report.diagnostics.filter((r) => r.retained).map((r) => r.name),
    gains: report.diagnostics.map((r) => r.gain),
  }
  return {
    summary,
    baseline: measure(report.nullMse),
    complete: [report.nTraining, report.n],
    trace,
    plan,
    details: snapshot.text,
  }
}

export function interpret(run: MappingRun) {
  const { after, before, paired } = run
  const current = after.supported
    ? 'The model beat the training mean in external validation.'
    : after.score < run.baseline
      ? 'The aligned model had lower error than the training mean, but the advantage was uncertain (' +
        after.wins +
        '/500 paired resamples).'
      : 'The aligned model did not beat the training mean.'
  const support = after.retained.length
    ? 'Predictors passing both training and external checks include ' +
      after.retained.join(', ') +
      '.'
    : 'No individual predictor passed both sets of checks.'
  if (!before || !paired)
    return [
      'No valid paired comparison. ' + current,
      support,
      'The outcome required conversion or recoding, or the original predictor codes could not be scored on the reference scale. The size of the change is undetermined.',
    ]
  const added = after.retained.filter((p) => !before.retained.includes(p))
  const removed = before.retained.filter((p) => !after.retained.includes(p))
  const change = before.supported !== after.supported || added.length || removed.length
  const stability = change
    ? 'Harmonization changed the validation conclusion.'
    : 'The findings that met the validation criteria were unchanged.'
  const loss = paired.every((x) => x === 0)
    ? 'Mean squared error was unchanged.'
    : paired[1] > 0
      ? 'Squared error fell.'
      : paired[2] < 0
        ? 'Squared error rose.'
        : 'The direction of the error change is uncertain.'
  return [
    stability +
      ' ' +
      (before.score < run.baseline !== after.score < run.baseline
        ? 'The observed ranking against the training mean reversed. '
        : '') +
      current,
    [
      support,
      added.length ? 'Newly supported after alignment · ' + added.join(', ') + '.' : '',
      removed.length ? 'Support lost after alignment · ' + removed.join(', ') + '.' : '',
    ]
      .filter(Boolean)
      .join(' '),
    loss +
      ' Mean squared error before minus after was ' +
      fmt(paired[0]) +
      ' (paired 95% bootstrap interval ' +
      fmt(paired[1]) +
      ' to ' +
      fmt(paired[2]) +
      ').',
  ]
}

export async function applyMappings(
  inputs: Inputs,
  reviewId: string,
  expected: string,
  model: Specification,
) {
  const review = reviewDictionaries(inputs).dictionaryReview!
  if (
    review.sources.length !== 4 ||
    (await jsonFingerprint(review)) !== expected ||
    inputs.some((f, i) => f.pin.id !== review.sources[i].id)
  )
    throw Error(
      'The pinned review could not be reproduced. Check the original dictionaries and both cohort versions.',
    )
  const { outcome, factors } = model
  const names = [outcome, ...factors]
  if (factors.length < 2 || factors.length > 7 || new Set(names).size !== names.length)
    throw Error('Choose one distinct outcome and two to seven distinct predictors.')
  const books = inputs.slice(0, 2).map((f) => f.table)
  const data = inputs.slice(2).map((f) => f.table)
  const seen = new Set<string>()
  const ids = data.map((t) => {
    const risk = independentRisk(t, profile(t, 'common'))
    if (risk) throw Error(risk)
    return identities(t, seen)
  })
  const fields = names.map((name) => {
    const r = review.rows.find((r) => r.a === name)
    if (!r || !permitted.includes(r.decision))
      throw Error(
        'Cannot apply ' + name + '. ' + (r?.action ?? 'A reviewed one-to-one mapping is required.'),
      )
    const index = [data[0].columns.indexOf(r.a), data[1].columns.indexOf(r.b)]
    if (index.some((j, i) => j < 0 || j === ids[i]))
      throw Error('Identifiers cannot be used as measurements.')
    const op = mappingOperation(r, books)
    if (
      op.target &&
      (op.target.size !== 2 || [...op.target.keys()].some((v) => isMissing(v, 'common')))
    )
      throw Error('Use explicit binary levels distinct from missing markers for ' + name + '.')
    return { r, index, ...op }
  })
  const transform = (site: number, apply: boolean) =>
    data[site].rows.map((row) => [
      row[ids[site]],
      ...fields.map((f) => {
        const value = row[f.index[site]]
        if (!value || f.missing[site].has(value)) return ''
        if (f.target) {
          const result = site && apply ? f.recode.get(value) : value
          if (!result || !f.target.has(result))
            throw Error('Original category codes cannot be scored against the reference.')
          return result
        }
        const x = measurement(value)
        if (x === null) throw Error('Unexpected nonnumeric measurement.')
        const result = site && apply ? x * f.factor : x
        const s = String(+result.toPrecision(15))
        if (measurement(s) === null || (result === 0 && x !== 0))
          throw Error('A conversion exceeded the supported numeric range.')
        return s
      }),
    ])
  const columns = ['id', ...names]
  const a = await copy('training.csv', columns, transform(0, true))
  const b = await copy('validation.csv', columns, transform(1, true))
  const metric = fields[0].target ? 'Brier score' : 'RMSE'
  const profiles = profile(a.table, 'common')
  if (fields.some((f, i) => !f.target && profiles[i + 1].distinct < 5))
    throw Error(
      'Use five or more distinct training values for continuous fields. Document binary codes in both dictionaries.',
    )
  const aligned = score(a.table, b.table, metric, factors.length)
  let diagnostic: ReturnType<typeof score> | undefined
  let rawCsv: string | undefined
  if (
    fields[0].r.decision === 'Aligned' &&
    fields.every((f) => !f.target || [...f.recode.keys()].every((k) => f.target!.has(k)))
  ) {
    const original = await copy('diagnostic.csv', columns, transform(1, false))
    diagnostic = score(a.table, original.table, metric, factors.length)
    rawCsv = original.csv
  }
  const run: MappingRun = {
    version: 1,
    reviewId,
    reviewHash: expected,
    sources: review.sources,
    outcome,
    factors,
    copies: [a.hash, b.hash],
    metric,
    complete: aligned.complete,
    totals: data.map((t) => t.rows.length),
    after: aligned.summary,
    baseline: aligned.baseline,
    ...(diagnostic
      ? {
          before: diagnostic.summary,
          paired: interval(diagnostic.trace.errors, aligned.trace.errors),
        }
      : {}),
  }
  const operations = fields.map((f, j) => {
    const col = j + 1
    const changed = b.table.rows.filter((row, i) => {
      const original = data[1].rows[i][f.index[1]]
      return (
        row[col] &&
        (f.target
          ? row[col] !== original
          : f.factor !== 1 && measurement(original) !== Number(row[col]))
      )
    }).length
    return (
      f.r.b +
      ' → ' +
      f.r.a +
      ' · ' +
      f.r.decision +
      (f.r.decision === 'Convert' ? ' × ' + +f.factor.toPrecision(12) : '') +
      ' · ' +
      changed +
      ' values changed in B · missing A ' +
      profiles[col].missing +
      ', B ' +
      b.table.rows.filter((row) => !row[col]).length
    )
  })
  const text = [
    'Harmonized validation of ' + outcome,
    ...interpret(run),
    metric +
      ' after ' +
      fmt(run.after.score) +
      ', training mean benchmark ' +
      fmt(run.baseline) +
      (run.before ? ', uncorrected diagnostic ' + fmt(run.before.score) : '') +
      '.',
    'Complete rows in A and B · ' +
      run.complete.map((v, i) => v + '/' + run.totals[i]).join(', ') +
      '.',
    ...operations,
    'The uncorrected comparison, when available, is a sensitivity check with fixed training fits and eligible rows. A changed decision does not establish clinical importance or causation.',
  ].join('\n')
  if (text.length > 4000) throw Error('Shorten field names to fit the chat report.')
  const snapshot: Snapshot = {
    name: 'harmonized-validation.txt',
    mappingRun: run,
    text,
    chart: {
      title: 'Harmonized validation of ' + outcome,
      synthetic: false,
      axis: 'Error increase when omitted · % of external baseline MSE',
      rows: factors.map((label, i) => ({ label, value: run.after.gains[i] })),
    },
  }
  return {
    snapshot,
    review,
    rawCsv,
    // Only the local follow-up calculation gets access to row-level data.
    comparisonRows: diagnostic
      ? () => ({
          rows: b.table.rows,
          aligned: aligned.trace,
          original: diagnostic.trace,
        })
      : undefined,
    pairedScores: diagnostic
      ? () => interval(diagnostic.trace.errors, aligned.trace.errors, metric === 'RMSE')
      : undefined,
    training: a.csv,
    validation: b.csv,
    details: aligned.details,
    plan: aligned.plan,
  }
}
