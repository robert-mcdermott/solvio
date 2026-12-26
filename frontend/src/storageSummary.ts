import { explainPipeline, label, type StoredPipeline } from './storedPipeline.ts'
import { investigationSections } from './storedInvestigation.ts'
import type { Attachment } from './api'
import type { Snapshot } from './resultSummary'
import { formatOf, worksheet } from './storedQuestions.ts'
import { summaryField } from './fileScan.ts'

export type Source = NonNullable<Attachment['inspection']>
export type PreviousModel = {
  predictors: string[]
  categorical: string[]
  subgroup?: string | null
}
export type StoragePlan = {
  // Browser-only constraint during discovery. Never part of a submitted fit.
  clinicalLink?: import('./clinicalDiscovery').ClinicalLink
  reviewed?: { key: string; fields: string[]; labels: string[] }
  bindings?: import('./clinicalMapping').FieldBinding[]
  window?: { exposure: string; days: number }
  longitudinal?: boolean
  unit?: 'visit' | 'baseline' | 'updated'
  visit?: string
  objective?: string
  relationshipOnly?: boolean
  direct?: boolean
  previous?: PreviousModel
  format: string
  field: string | null
  sheet?: string
  otherSheet?: string
  discover?: 'explore' | 'resolve' | 'association'
  method?: 'pipeline' | 'groups' | 'correlation' | 'regression' | 'investigation'
  family?: 'logistic' | 'cox' | 'repeated'
  event?: string
  site?: string
  compareSites?: boolean
  participant?: string
  subgroup?: string
  simpleAssociation?: boolean
  suggestGroup?: boolean
  suggestAdjust?: boolean
  categorical?: string[]
  predictors?: string[]
  key?: string
}
type Coverage = { n: number; mean: number | null; sd: number | null }
export type Fit = {
  panel?: (import('./storedDiscovery').Panel & { origins: number[] }) | null
  linkage?: { field: string; source: 0 | 1; matched: Coverage; unmatched: Coverage }[] | null
  investigation?: import('./storedInvestigation').Investigation | null
  used: number
  missing: number
  left_only: number
  right_only: number
  groups: { label: string; mean: number; count: number }[]
  terms: { label: string; value: number; low: number; high: number }[]
  r2: number | null
  intercept: number | null
}
export const methodName = {
  pipeline: 'Adaptive R and Python analysis',
  groups: 'Welch two-group comparison',
  correlation: 'Pearson correlation',
  regression: 'Linear regression',
  investigation: 'Association investigation',
}
type PinnedInput = { source: Source; size: number }
export type Partner = PinnedInput & { additional?: PinnedInput[] }
type FileSpec = { sha256: string; size: number; sheet?: string | null; format: string }
export type StorageReport = {
  image: string
  environment: { script: string; lock: string; numpy: string; h5py: string; pyarrow: string }
  result: {
    discovery?: import('./storedDiscovery').Discovery | null
    plan: Omit<StoragePlan, 'discover'> & { discover?: boolean } & FileSpec & {
        other?: FileSpec | null
        additional?: FileSpec[]
      }
    pipeline?: StoredPipeline | null
    fit?: Fit | null
    fields: { name: string; shape: number[]; kind: string }[]
    stats: {
      observed: number
      missing: number
      zeros: number
      mean: number
      sd: number | null
      edges: number[]
      bins: number[]
    } | null
  }
}

export function storagePlan(
  name: string,
  size: number,
  goal: string,
  available: boolean,
): StoragePlan | undefined {
  const format = formatOf(name)
  const { question: clean, sheet } =
    format === 'xlsx' ? worksheet(goal) : { question: goal, sheet: undefined }
  goal = clean
  if (!format || /\b(docker|nextflow|slurm|python)\b/i.test(goal)) return
  const explicit =
    /\b(?:podman|runner|from storage|on the server|without downloading|no download)\b/i.test(goal)
  if (/\b(?:in (?:the |my )?browser|browser only)\b/i.test(goal)) {
    if (explicit || format === 'parquet' || format === 'xlsx')
      throw Error('This request cannot run in the browser. No file was downloaded.')
    return
  }
  if (format === 'hdf5' && /\b(?:header|signature)\b/i.test(goal) && !explicit) return
  const binary = format === 'hdf5' || format === 'parquet' || format === 'xlsx'
  if (!binary && !explicit && (size <= 1024 ** 2 || !available)) return
  if (!available) {
    if (
      !explicit &&
      format === 'hdf5' &&
      size <= 1024 ** 2 &&
      /^(?:inspect )?this table[.?!]*$/i.test(goal)
    )
      return
    throw Error(
      'Analyzing this file from storage needs the personal Podman inspection runner. No file was downloaded.',
    )
  }
  const question = goal
    .replace(/[.?!]+$/, '')
    .replace(/^(?:(?:please|can you|could you) )?/i, '')
    .replace(/^show me /i, 'show ')
    .replace(/^(?:use|using|in) (?:the )?(?:podman|runner)(?: to |[,:]? )/i, '')
    .replace(
      /(?: (?:in podman|with podman|using podman|from storage|on the server|no download|without downloading(?: it)?))+$/i,
      '',
    )
    .replace(/^(?:in|using|from) this table,? /i, '')
    .replace(/^(?:what is|what's) (?:inside|in) this table$/i, 'inspect this table')
  if (
    /^(?:(?:inspect|describe|summari[sz]e|profile|inventory) )?this table$|^(?:(?:what|which) |(?:show|list) (?:the )?)?(?:columns|fields|datasets|dimensions|schema|worksheets|sheets)(?: are (?:there )?)? ?(?:of|in|does) this table(?: have)?$|^how many (?:rows|columns|records|datasets)(?: are (?:there )?)? ?(?:in|does) this table(?: have)?$/i.test(
      question,
    )
  )
    return { format, field: null, sheet }
  const field = summaryField(question)
    ?.replace(/^(?:dataset|column) /i, '')
    .replace(/^["'\x60]|["'\x60]$/g, '')
  if (!field || field === 'this table' || !/^[\p{L}\p{N}_ .()+%:/-]{1,100}$/u.test(field))
    throw Error(
      'Ask to inspect this file, summarize one exact field, compare an outcome by group, correlate two fields or regress an outcome on numeric predictors.',
    )
  return { format, field, sheet }
}

function samePrior(a?: PreviousModel, b?: PreviousModel) {
  return (
    (a?.subgroup ?? null) === (b?.subgroup ?? null) &&
    JSON.stringify(a?.predictors) === JSON.stringify(b?.predictors) &&
    JSON.stringify(a?.categorical) === JSON.stringify(b?.categorical)
  )
}

function sameBindings(a: StoragePlan['bindings'] = [], b: StoragePlan['bindings'] = []) {
  return (
    a.length === b.length &&
    a.every((v, i) =>
      v.source === b[i].source &&
      v.column === b[i].column &&
      v.field === b[i].field &&
      v.unit === b[i].unit &&
      v.target === b[i].target &&
      v.unitColumn === b[i].unitColumn
    )
  )
}

export function verifyStorage(
  report: StorageReport,
  source: Source,
  size: number,
  target: StoragePlan,
  partner?: Partner,
  discover = false,
) {
  const {
    result: { plan, fields, stats },
    environment: env,
    image,
  } = report
  const invalid = new Error(
    'The returned file, field or totals did not match this request. No result saved.',
  )
  if (
    plan.size !== size ||
    plan.sha256 !== source.sha256 ||
    plan.field !== target.field ||
    plan.format !== target.format ||
    (plan.method ?? undefined) !== target.method ||
    !samePrior(plan.previous, target.previous) ||
    !samePrior(report.result.fit?.investigation?.comparison?.previous, target.previous) ||
    (plan.family ?? undefined) !== target.family ||
    (plan.event ?? undefined) !== target.event ||
    (plan.participant ?? undefined) !== target.participant ||
    (report.result.fit?.investigation?.diagnostics?.family ?? undefined) !== target.family ||
    (plan.site ?? undefined) !== target.site ||
    !!report.result.fit?.investigation?.sites !== !!target.site ||
    (plan.subgroup ?? undefined) !== target.subgroup ||
    JSON.stringify(plan.categorical ?? []) !== JSON.stringify(target.categorical ?? []) ||
    Boolean(report.result.fit?.investigation) !== (target.method === 'investigation') ||
    (plan.key ?? undefined) !== target.key ||
    (plan.sheet ?? undefined) !== (target.format === 'xlsx' ? target.sheet : undefined) ||
    JSON.stringify(plan.predictors ?? []) !== JSON.stringify(target.predictors ?? []) ||
    !sameBindings(plan.bindings, target.bindings) ||
    plan.window?.days !== target.window?.days ||
    plan.window?.exposure !== target.window?.exposure ||
    (plan.unit ?? undefined) !== target.unit ||
    (plan.visit ?? undefined) !== target.visit ||
    (target.unit === 'updated') !== !!report.result.fit?.investigation?.updated ||
    !!target.unit !== !!report.result.fit?.panel ||
    (plan.additional?.length ?? 0) !== (partner?.additional?.length ?? 0) ||
    plan.additional?.some((spec, i) => {
      const input = partner!.additional![i]
      return (
        spec.sha256 !== input.source.sha256 ||
        spec.size !== input.size ||
        spec.format !== formatOf(input.source.name) ||
        !!spec.sheet
      )
    }) ||
    !!partner !== !!plan.other ||
    (partner &&
      (plan.other?.sha256 !== partner.source.sha256 ||
        plan.other?.size !== partner.size ||
        plan.other?.format !== formatOf(partner.source.name) ||
        (plan.other?.sheet ?? undefined) !==
          (plan.other?.format === 'xlsx' ? (target.otherSheet ?? target.sheet) : undefined))) ||
    !!report.result.pipeline !== (target.method === 'pipeline') ||
    !!report.result.fit !== (!!target.method && target.method !== 'pipeline') ||
    ![image, env.script, env.lock].every((x) => /^[a-f0-9]{64}$/.test(x)) ||
    Boolean(plan.discover) !== discover ||
    Boolean(report.result.discovery) !== discover ||
    (!discover && !fields.length) ||
    fields.length > 64 ||
    (plan.field === null || !!target.method) !== (stats === null)
  )
    throw invalid
  return { fields, stats, env, image, invalid, plan }
}

export function storageSnapshot(
  report: StorageReport,
  source: Source,
  size: number,
  target: StoragePlan,
  partner?: Partner,
  reasoning?: string,
  labels?: string[],
  preparation?: string,
): Snapshot {
  const { fields, stats, env, image, invalid, plan } = verifyStorage(
    report,
    source,
    size,
    target,
    partner,
  )
  const title = target.format.toUpperCase() + (target.sheet ? ' · ' + target.sheet : '')
  const proof =
    'Local Podman · NumPy ' +
    env.numpy +
    ' · h5py ' +
    env.h5py +
    ' · PyArrow ' +
    env.pyarrow +
    '\nImage ' +
    image +
    '\nReader ' +
    env.script +
    '\nDependency lock ' +
    env.lock
  const base = { name: 'stored-summary.txt', inspection: source }
  const fit = report.result.fit
  const p = report.result.pipeline
  if (p) {
    if (
      p.source !== source.sha256 ||
      p.outcome !== target.field ||
      p.predictor !== target.predictors?.[0] ||
      fields.length !== 2 ||
      fields.some((f, i) => f.name !== [p.outcome, p.predictor][i] || f.shape[0] !== p.used + p.missing) ||
      !p.points.length ||
      p.points.reduce((n, row) => n + row[1], 0) !== p.used ||
      p.fits.length !== (p.signal >= 0.05 ? 2 : 1) ||
      p.selected !== (p.fits.length === 2 && p.fits[1].rmse <= 0.95 * p.fits[0].rmse ? 2 : 1)
    ) throw invalid
    return {
      ...base,
      storedPipeline: p,
      chart: {
        title: methodName.pipeline,
        axis: 'Leave-one-out RMSE',
        synthetic: false,
        rows: p.fits.map(f => ({ label: label(f.degree), value: f.rmse })),
      },
      text: [
        ...explainPipeline(p), proof, 'R ' + p.fits[0].r, 'Complete pairs ' + p.pairs,
        ...p.fits.map(f => label(f.degree) + ' diagnostics ' + f.diagnostics),
      ].join('\n'),
    }
  }
  if (target.method && fit) {
    const method = target.method
    if (
      fit.used < 4 ||
      fit.terms.length !== target.predictors?.length ||
      fit.terms.some(
        (t) => !Number.isFinite(t.value) || !(t.low <= t.value && t.value <= t.high),
      ) ||
      fields.some((c) => c.shape[0] !== fit.used + fit.missing)
    )
      throw invalid
    const rows = fit.terms.map((t) => ({ label: t.label, value: t.value }))
    const fmt = (v: number) => String(+v.toPrecision(6))
    const counts =
      (preparation ? preparation + ' ' : '') +
      fit.used +
      ' complete rows · ' +
      fit.missing +
      ' excluded for missing values.' +
      (fit.panel
        ? target.unit === 'visit'
          ? target.window
            ? ' Latest lab on or before each outcome visit within ' +
              target.window.days +
              ' days for the same participant.'
            : ' Visit-level outcome. Matched on ' + target.key + ' and ' + target.visit + '.'
          : target.unit === 'updated'
            ? ' One outcome per participant. Time-updated exposure compared with baseline in the same cohort.'
            : ' One outcome per participant. Linked on ' +
              target.key +
              ' at ' +
              target.visit +
              ' 0.'
        : partner
          ? ' Matched on ' +
            target.key +
            ' · ' +
            fit.left_only +
            ' unmatched in file 1 · ' +
            fit.right_only +
            ' unmatched in file 2.'
          : '')
    const detail =
      target.family === 'logistic'
        ? 'Logistic regression with Wald 95% intervals. Odds ratios are per unit increase or the coded contrast.'
        : target.family === 'cox'
          ? 'Cox proportional hazards regression with right censoring, Breslow ties and Wald 95% intervals. Hazard ratios are per unit increase or the coded contrast.'
          : target.family === 'repeated'
            ? 'Marginal linear regression with participant-clustered CR1 standard errors and t intervals using the number of participants minus one degree of freedom.'
            : method === 'regression' || method === 'investigation'
              ? 'Ordinary least squares with an intercept of ' +
                fmt(fit.intercept!) +
                ' · R² ' +
                fmt(fit.r2!) +
                '. Slopes use original units and classical t intervals assuming independent errors of equal variance.'
              : method === 'groups'
                ? 'Difference of independent means with a Welch t interval. ' +
                  fit.groups
                    .map((g) => g.label + ' mean ' + fmt(g.mean) + ' (n = ' + g.count + ')')
                    .join(' · ') +
                  '.'
                : 'Pearson r with a Fisher z interval for independent pairs. Association alone does not establish causation.'
    const withUnit = (field: string) => {
      const unit = target.bindings?.find(b => b.field === field)?.target
      return unit ? field + ' (' + unit + ')' : field
    }
    const note =
      (labels?.[1] ?? withUnit(target.field!)) +
      ' · ' +
      (labels ? [labels[0], ...labels.slice(2)] : target.predictors.map(withUnit)).join(', ') +
      ' · ' +
      counts +
      ' ' +
      detail +
      (target.sheet ? ' Sheet ' + target.sheet + '.' : '') +
      (target.otherSheet ? ' Second sheet ' + target.otherSheet + '.' : '') +
      (reasoning ? ' ' + reasoning : '')
    // Full sections are regenerated from structured results in chat and exports.
    // Keep the model-facing summary within the existing attachment limit.
    const sections = investigationSections(fit)
    const details = sections.flatMap((s) => [s.title, ...s.lines])
    const estimates = fit.terms.map(
      (t) => t.label + ' ' + fmt(t.value) + ' (95% CI ' + fmt(t.low) + ' to ' + fmt(t.high) + ')',
    )
    const text = [note, ...estimates, ...details, proof].join('\n')
    const compact = [
      note,
      ...estimates,
      ...sections.flatMap((s) =>
        s.title === 'Why did the direction change?' ||
        s.title === 'Model comparison' ||
        s.title === 'Selected trajectory' ||
        s.title === 'Time-updated exposure' ||
        s.title === 'Mixed-effects analysis' ||
        s.title === 'How robust is the finding?' ||
        s.title === 'Across institutions'
          ? s.lines
          : [s.lines[0]],
      ),
    ]
    while (compact.length > 1 && [...compact, proof].join('\n').length > 3900) compact.pop()
    return {
      ...base,
      joinedSource: partner?.source,
      additionalSources: partner?.additional?.map((p) => p.source),
      storedFit: fit,
      storedPlan: fit.investigation ? plan : undefined,
      chart: {
        title:
          target.family === 'logistic'
            ? 'Logistic regression'
            : target.family === 'cox'
              ? target.unit === 'updated'
                ? 'Time-dependent Cox analysis'
                : 'Cox survival analysis'
              : target.family === 'repeated'
                ? fit.investigation?.longitudinal?.effect
                  ? 'Repeated measurements and mixed effects'
                  : 'Repeated measurements'
                : methodName[method],
        axis: 'Estimate and 95% CI',
        synthetic: false,
        rows,
      },
      text:
        text.length <= 4000
          ? text
          : [
              ...compact,
              'See the saved report for full diagnostics and sensitivity checks.',
              proof,
            ].join('\n'),
    }
  }
  if (!stats) {
    const names = fields.map(
      (f) =>
        f.name +
        ' · ' +
        (f.shape.join(' × ') || (f.kind === 'sheet' ? '—' : 'scalar or null')) +
        ' · ' +
        f.kind,
    )
    const rows = fields
      .slice(0, 8)
      .map((f) => ({ label: f.name, value: f.shape.length ? f.shape[0] : 0 }))
    const note =
      fields[0].kind === 'sheet'
        ? 'Multiple visible worksheets. Include “on sheet” and the worksheet name in your next question.'
        : fields.length +
          ' ' +
          (plan.format === 'hdf5' ? 'datasets' : 'columns') +
          ' · To plot a distribution, ask to summarize an exact name from this list in the same file.'
    return {
      ...base,
      chart: { title: title + ' inventory', axis: 'First dimension', synthetic: false, rows },
      text: [note, ...names, proof].join('\n'),
    }
  }
  const { bins, edges, observed, missing, zeros, mean, sd } = stats
  const field = fields[0]
  if (
    fields.length !== 1 ||
    field.name !== target.field ||
    field.kind !== 'numeric' ||
    field.shape.reduce((n, d) => n * d, 1) !== observed + missing ||
    bins.reduce((a, b) => a + b, 0) !== observed ||
    ![1, 8].includes(bins.length) ||
    edges.length !== bins.length + 1 ||
    zeros > observed ||
    !Number.isFinite(mean) ||
    (sd !== null && !Number.isFinite(sd))
  )
    throw invalid
  const rows = bins.map((value, i) => ({
    label:
      bins.length === 1
        ? String(edges[0])
        : i + 1 + '. [' + edges[i] + ', ' + edges[i + 1] + (i === bins.length - 1 ? ']' : ')'),
    value,
  }))
  const note =
    title +
    ' · ' +
    field.shape.join(' × ') +
    ' · Observed ' +
    observed +
    ' · Missing ' +
    missing +
    ' · Zeros ' +
    zeros +
    ' · Mean ' +
    Number(mean.toPrecision(8)) +
    ' · Sample SD ' +
    (sd === null ? 'undefined' : Number(sd.toPrecision(8))) +
    ' · Range ' +
    edges[0] +
    ' to ' +
    edges.at(-1) +
    '. ' +
    (field.shape.length === 2 ? 'All matrix entries pooled. ' : '') +
    (plan.format === 'hdf5'
      ? 'NaNs count as missing. Numeric fill values are included.'
      : plan.format === 'xlsx'
        ? 'Blank rows are skipped. Blanks, NA, N/A, null, NaN and a single dot count as missing.'
        : plan.format === 'parquet'
          ? 'Nulls and NaNs count as missing.'
          : 'Blanks, NA, N/A, null, NaN and a single dot count as missing.')
  return {
    ...base,
    chart: {
      title: 'Distribution of ' + field.name,
      axis: 'Histogram · records',
      rows,
      synthetic: false,
    },
    text: [note, 'Field ' + field.name, ...rows.map((r) => r.label + ': ' + r.value), proof].join(
      '\n',
    ),
  }
}
