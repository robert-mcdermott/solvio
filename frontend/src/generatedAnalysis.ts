import {
  exploreGoal,
  prepareExplore,
  exploreSummary,
  type ExploreGoal,
  type ExploreOutput,
} from './exploration.ts'
import { checkFit } from './checkFit.ts'
import { hash } from './visits.ts'
import { index, schema, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import { linearModel } from './linearModel.ts'
import { numericColumn } from './measurementColumns.ts'
import { intervalText, type RegressionFigure } from './regression.ts'
import { isSample, snapshot } from './resultSummary.ts'
import { independentRisk } from './studyAnalysis.ts'
import { privateColumn } from './tableGuide.ts'

const transformations = {
  raw: (x: number) => x,
  ln: Math.log,
  log2: Math.log2,
  log10: Math.log10,
  sqrt: Math.sqrt,
}
type Transform = keyof typeof transformations
type Term = { name: string; transform: Transform }
export type GeneratedGoal = {
  verifyR?: true
  explore?: ExploreGoal
  terms: Term[]
  engine?: 'docker' | 'podman'
}
const normalize = (s: string) => s.trim().toLowerCase().replace(/[ _]+/g, ' ')

// Match requests for a language, without treating fields such as Solar.R as code.
export const requestsR = (text: string) =>
  /\b(?:in|using|use|with|via|run) (?:base )?r\b|\bpython and r\b/i.test(text)

// Parse the complete model, including every adjustment. Never interpolate these
// names into Python or silently reduce a complex request to a smaller model.
export function generatedGoal(text: string, attached = false): GeneratedGoal | undefined {
  if (
    text.length > 2000 ||
    /[=<>;]|\b(?:not|never|without|avoid|only|if|where|among|filter|excluding|subset|instead|weighted|logistic|mixed|clustered|random effects|slurm|nextflow|interactions?|papers?|published|literature|don['’]t)\b/i.test(
      text,
    )
  )
    return
  let q = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/[.?!]+$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/, '')
    .replace(
      /^(?:using|from|in) (?:my|this|the|our) (?:attached |uploaded )?(?:csv|tsv|table|dataset|data),? /,
      '',
    )
  const verifyR = requestsR(q)
  if (verifyR) {
    q = q
      .replace(/\b(?:python and r|r and python|base r)\b/g, 'r')
      .replace(
        /(?:[.?!,] |,? and )(?:verify|check|confirm|replicate)(?: (?:it|the results?|the estimates?))? (?:in|using|with) r$/,
        '',
      )
      .replace(/^(?:run )?r (?:to |: )/, '')
      .replace(/^(?:use|using|in|with) r(?: to |, |: )/, '')
  }
  const podman = /\bpodman\b/.test(q),
    docker = /\bdocker\b/.test(q)
  if (podman && docker) return
  q = q
    .replace(
      /^(?:use |in |using )(?:a |the )?(?:podman|docker|python|container)(?: container)?(?: to |, |: )/,
      '',
    )
    .replace(/^(?:generate|create|write|run) (?:and run )?(?:a )?python script to /, '')
  for (let i = 0; i < 3; i++) {
    q = q
      .replace(
        / (?:in|using|via|on) (?:a |the )?(?:podman|docker|container|python|background|r)(?: container)?$/,
        '',
      )
      .replace(
        /(?:[.,] |,? and )(?:show|include|draw|make|create|give me) (?:a |the )?(?:coefficient |sensitivity )?(?:plot|figure)$/,
        '',
      )
      .replace(/ (?:in|using|from) (?:my|our|the|this) (?:csv|tsv|table|dataset|data)$/, '')
  }
  if (/\b(?:python|podman|docker|container|background)\b/.test(q)) return
  if (requestsR(q)) return
  const explicit = verifyR || /\b(?:python|docker|container|podman|background)\b/i.test(text)
  // A request for a report has no predictor named “prepare a report”.
  if (
    /^analy[sz]e (?:my |our |this |the )?(?:dataset|data|table|csv|tsv) and (?:prepare|write|make|create) a report$/.test(
      q,
    )
  )
    return
  const explore = exploreGoal(
    q,
    explicit || /\b(?:diagnostic|diagnostics|pairwise|welch)\b/i.test(text),
  )
  if (
    explore &&
    (!verifyR || explore.method === 'groups' || explore.method === 'curve') &&
    (explicit ||
      attached ||
      explore.method === 'profile' ||
      /\b(?:csv|tsv|dataset|table|my data|our data|non[- ]?linear|quadratic|diagnostic|diagnostics)\b/i.test(
        text,
      ))
  ) {
    return {
      explore,
      terms: [],
      ...(verifyR ? { verifyR: true as const } : {}),
      engine: podman ? 'podman' : docker ? 'docker' : undefined,
    }
  }
  if (!explicit && !/\b(?:log2|log10|log|ln|sqrt)\(/i.test(text)) return
  const parts =
    /^(?:regress|(?:run|fit|perform) (?:a )?(?:linear regression|ols)(?: of| for)?) (.+?) (?:on|against|~) (.+)$/.exec(
      q,
    ) ?? /^is (.+?) (?:associated with|related to) (.+)$/.exec(q)
  if (!parts) return
  const predictors = parts[2]
    .replace(/,? (?:after )?(?:adjusting for|adjusted for|controlling for|with covariates) /, ', ')
    .split(/\s*,\s*(?:and )?|\s+(?:plus|and)\s+|\s*\+\s*/)
  if (predictors.length > 5) return
  const terms: Term[] = []
  for (const token of [parts[1], ...predictors]) {
    const match = /^(ln|log|log2|log10|sqrt)\(([^()]+)\)$/.exec(token)
    const name = (match?.[2] ?? token).trim()
    if (!/^[\p{L}\p{N}][\p{L}\p{N} ._-]{0,109}$/u.test(name)) return
    const transform = (match?.[1] === 'log' ? 'ln' : (match?.[1] ?? 'raw')) as Transform
    terms.push({ name, transform })
  }
  return {
    terms,
    ...(verifyR ? { verifyR: true as const } : {}),
    engine: podman ? 'podman' : docker ? 'docker' : undefined,
  }
}

type Bounds = [number, number, number]
export type GeneratedOutput = {
  n: number
  r_values?: number[] | null
  slopes: number[]
  intervals: Bounds[]
  attempts?: number
}
export function rAgreement(output: GeneratedOutput, expected: GeneratedOutput) {
  const values = output.r_values
  const target = [expected.n, ...expected.slopes, ...expected.intervals.flat()]
  return (
    Array.isArray(values) &&
    values[0] === expected.n &&
    values.length === target.length &&
    target.every(
      (v, i) =>
        Number.isFinite(values[i]) &&
        Math.abs(values[i] - v) <=
          Math.max(1e-12, 1e-8 * Math.max(Math.abs(values[i]), Math.abs(v))),
    )
  )
}

export function prepareAnalysis(goal: GeneratedGoal, fields: Field[], table: Dataset) {
  if (goal.explore) return prepareExplore(goal.explore, fields, table, goal.verifyR)
  if (!table.sha256) throw Error('Reattach the original table to verify its fingerprint.')
  const risk = independentRisk(table, profile(table, 'common'))
  if (risk) throw Error(risk)
  const columns = goal.terms.map(({ name }) => {
    const candidates = fields.filter((f) => normalize(f.label) === normalize(name))
    if (
      candidates.length !== 1 ||
      candidates[0].kind !== 'number' ||
      privateColumn(candidates[0].label)
    )
      throw Error(
        'Choose one unambiguous numeric measurement for “' +
          name +
          '”. Check the header and its values.',
      )
    return index(candidates[0].id)
  })
  if (new Set(columns).size !== columns.length) throw Error('Use different columns for each role.')
  const names = columns.map((c) => table.columns[c])
  const transforms = goal.terms.map((t) => t.transform)
  const labels = names.map((s, i) => (transforms[i] === 'raw' ? s : transforms[i] + '(' + s + ')'))
  if (labels.some((s) => s.length > 120) || new Set(labels).size !== labels.length)
    throw Error('Use distinct short labels.')
  const vectors = names.map((s) => numericColumn(table, s, 10000))
  const matrix: number[][] = []
  for (let i = 0; i < table.rows.length; i++) {
    const row = vectors.map((v) => v[i])
    if (row.every((x) => x !== null)) matrix.push(row)
  }
  const included = matrix.length,
    excluded = table.rows.length - included
  if (included < columns.length + 4)
    throw Error('Too few complete observations. Check missing values and the number of predictors.')
  const data = JSON.stringify(matrix)
  if (data.length > 240000)
    throw Error('The complete numeric projection exceeds 240,000 characters. No rows were sampled.')
  const [y, ...xs] = transforms.map((op, i) =>
    matrix.map((row) => {
      const x = transformations[op](row[i])
      if (!Number.isFinite(x))
        throw Error(
          labels[i] +
            ' is undefined for at least one complete row. Check its range or choose another transformation. No rows were silently excluded.',
        )
      return x
    }),
  )
  if (new Set(y).size < 3)
    throw Error('Use a continuous outcome. For binary outcomes ask for logistic regression.')
  const model = linearModel(y, xs)
  checkFit(y, xs, model.terms, model)
  const terms = model.terms
  const expected: GeneratedOutput = {
    n: included,
    slopes: terms.map((t) => t.estimate),
    intervals: [],
  }
  const checks: string[] = []
  function add(label: string, t: { estimate: number; lower: number; upper: number }) {
    checks.push(label)
    expected.intervals.push([t.estimate, t.lower, t.upper])
  }
  const adjusted = xs.length > 1
  add(adjusted ? 'Adjusted' : 'Unadjusted', terms[0])
  if (adjusted) add('Unadjusted', linearModel(y, [xs[0]]).terms[0])
  add(adjusted ? 'Adjusted · HC3' : 'Unadjusted · HC3', terms[0].hc3)
  for (let j = 1; j < xs.length; j++)
    add(
      'Omit ' + labels[j + 1],
      linearModel(
        y,
        xs.filter((_, i) => i !== j),
      ).terms[0],
    )
  return {
    labels,
    checks,
    method: undefined,
    levels: undefined,
    data,
    expected,
    synthetic: isSample(table),
    selection: {
      table: table.sha256,
      columns,
      transforms,
      included,
      excluded,
      ...(goal.verifyR ? { verify_r: true } : {}),
    },
  }
}
export type Prepared = ReturnType<typeof prepareAnalysis>

export function matchesProjection(selection: Prepared['selection'], local: Prepared['selection']) {
  return (
    ('method' in selection ? selection.method : undefined) ===
      ('method' in local ? local.method : undefined) &&
    ('verify_r' in selection && !!selection.verify_r) ===
      ('verify_r' in local && !!local.verify_r) &&
    selection.table === local.table &&
    selection.included === local.included &&
    selection.excluded === local.excluded &&
    JSON.stringify(selection.columns) === JSON.stringify(local.columns) &&
    JSON.stringify(selection.transforms) === JSON.stringify(local.transforms)
  )
}

// Recreate the exact reviewed matrix from the authorized version. Never parse
// the chat prompt a second time or reuse a newer file with similar headings.
export async function replayMatrix(
  table: Dataset,
  job: {
    selection: Prepared['selection']
    sha256: string
    output: GeneratedOutput | ExploreOutput
  },
  labels: string[],
  levels?: string[],
) {
  const s = job.selection
  if (!table.sha256 || table.sha256 !== s.table) throw Error('File fingerprint changed.')
  const names = s.columns.map((i) => table.columns[i])
  const goal: GeneratedGoal = {
    ...('method' in s
      ? { explore: { method: s.method, names }, terms: [] }
      : { terms: names.map((name, i) => ({ name, transform: s.transforms[i] })) }),
    ...(s.verify_r ? { verifyR: true } : {}),
  }
  const plan = prepareAnalysis(goal, schema(table), table)
  if (
    !matchesProjection(s, plan.selection) ||
    JSON.stringify(plan.labels) !== JSON.stringify(labels) ||
    JSON.stringify(plan.levels) !== JSON.stringify(levels) ||
    (await hash(plan.data)) !== job.sha256
  )
    throw Error('The original mapping or numeric input could not be reproduced.')
  verifiedAnalysis(plan, job.output, '')
  return plan.data
}

export function verifiedAnalysis(
  plan: Prepared,
  output: GeneratedOutput | ExploreOutput,
  provenance: string,
) {
  if ('method' in plan && plan.method && 'series' in output)
    return exploreSummary(plan, output, provenance)
  if (plan.method || 'series' in output) throw Error('Unexpected result type. Results withheld.')
  const { expected, checks, labels, selection } = plan
  const matches = (values: number[], ref: number[]) =>
    Array.isArray(values) &&
    values.length === ref.length &&
    ref.every(
      (v, i) =>
        Number.isFinite(values[i]) &&
        Math.abs(v - values[i]) <= 1e-8 * Math.max(Math.abs(v), Math.abs(values[i]), 1e-6),
    )
  if (
    output.n !== expected.n ||
    !matches(output.slopes, expected.slopes) ||
    !Array.isArray(output.intervals) ||
    output.intervals.length !== checks.length ||
    !expected.intervals.every((bounds, i) => matches(output.intervals[i], bounds))
  )
    throw Error(
      'The independent fit disagreed with the container. Results withheld. Check the data scale and predictor overlap.',
    )
  if (selection.verify_r) {
    if (!rAgreement(output, expected))
      throw Error('The independent R check is missing or disagrees. Results withheld.')
  } else if (output.r_values != null) {
    throw Error('Unexpected R result. Results withheld.')
  }
  const intervals = output.intervals.map(([estimate, lower, upper], i) => ({
    estimate,
    lower,
    upper,
    label: checks[i],
  }))
  const [outcome, exposure, ...adjust] = labels
  const figure: RegressionFigure = { kind: 'regression', exposure, outcome, n: output.n, intervals }
  const main = intervals[0]
  return {
    ...snapshot(
      'Linear regression sensitivity analysis',
      'Change in ' + outcome,
      intervals.map((t) => ({ label: t.label, value: t.estimate })),
      [
        'Results',
        outcome + ' per unit of ' + exposure + ' · ' + intervalText(main) + '.',
        adjust.length ? 'Adjusted for ' + adjust.join(', ') + '.' : 'Unadjusted linear model.',
        'Sensitivity',
        ...intervals.slice(1).map((t) => t.label + ' · ' + intervalText(t)),
        'Methods',
        output.n +
          ' independent rows assumed · ' +
          selection.excluded +
          ' excluded. All fits use the same complete rows.',
        'Ordinary least squares with an intercept and 95% t intervals. HC3 checks sensitivity to unequal variance. Associations do not establish causality.',
        provenance,
      ],
      plan.synthetic,
    ),
    figure,
  }
}
