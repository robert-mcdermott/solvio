import type { Attachment } from './api'
import type { Entry, Inventory } from './libraryInput'
import type { Source, StoragePlan, Fit } from './storageSummary'
import { storageSnapshot } from './storageSummary.ts'
import type { submitStorage } from './LibraryTask'

export type StudyRule = {
  type: string
  unit: string
  required: boolean
  min?: string
  max?: string
  missing: string[]
  coding: Record<string, string>
}
export type Checks = {
  rows: number
  fields: {
    field: string
    required?: number
    invalid?: number
    outside?: number
    unknown?: number
    missing?: number
    encode?: number
    blank?: number
  }[]
}
export type PreparationAudit = {
  engine: string
  created: string
  source: Source
  output: Source
  recipe?: Source
  dictionary?: Source
  rows: number
  outputRows: number
  steps: {
    field: string | null
    kind: Rule['kind']
    matched: number
    changed: number
    sourceRows: number[]
  }[]
  study?: Record<string, StudyRule>
  before?: Checks
  after?: Checks
}
export type Rule = {
  column: number | null
  kind: 'blank' | 'encode' | 'duplicates' | 'binary' | 'missing' | '-999' | '-9999' | '-99999'
  count: number
}
export type Review = {
  columns: string[]
  rows: number
  conflicts: number
  review: string
  rules: Rule[]
  study?: Record<string, StudyRule>
  validation?: Checks
  violations?: number
}

// Bindings can assign structural roles to unfamiliar column names.
export function availableRules(review: Review, source: number, plan?: Attachment['storedPlan']) {
  const protectedNames = new Set([plan?.key, plan?.participant, plan?.visit, plan?.site])
  for (const binding of plan?.bindings ?? []) {
    if (binding.source !== source) continue
    if (protectedNames.has(binding.field)) protectedNames.add(binding.column)
    if (binding.unitColumn) protectedNames.add(binding.unitColumn)
  }
  // Retain the server's original indices when excluding protected columns.
  return review.rules
    .map((rule, i) => ({ rule, i }))
    .filter(({ rule }) => rule.column == null || !protectedNames.has(review.columns[rule.column]))
}

export function changeLabel(r: Rule, review: Pick<Review, 'columns' | 'study'>) {
  const name = r.column == null ? '' : review.columns[r.column] + ' · '
  const rule = r.column == null ? undefined : review.study?.[review.columns[r.column]]
  const change =
    r.kind === 'blank' && rule
      ? 'Replace ' + rule.missing.map((x) => JSON.stringify(x)).join(', ') + ' with empty cells'
      : r.kind === 'encode' && rule
        ? 'Encode ' +
          Object.entries(rule.coding)
            .map(([code, label]) => label + ' → ' + code)
            .join(', ')
        : r.kind === 'duplicates'
          ? 'Keep the first of identical records sharing an ID and any detected visit key'
          : r.kind === 'binary'
            ? 'Code yes/true as 1 and no/false as 0'
            : r.kind === 'missing'
              ? 'Replace recognized missing tokens with empty cells'
              : 'Treat ' + r.kind + ' as missing'
  return name + change + ' (' + r.count + ')'
}

export function pinOf(file: Entry): Source {
  const { id, sha256, number } = file.versions[0]
  return { id, sha256, number, name: file.name }
}

export function preparationInputs(data: Inventory, source: Attachment, project?: string) {
  const pins = [
    source.inspection!,
    ...(source.joinedSource ? [source.joinedSource] : []),
    ...(source.additionalSources ?? []),
  ]
  if (!data.write) throw Error('Preparing copies requires write access to this library.')
  return pins.map((pin) => {
    const entry = data.files.find(
      (f) =>
        f.name === pin.name &&
        f.project === (project ?? null) &&
        f.versions.some((v) => v.id === pin.id),
    )
    const version = entry?.versions.find(
      (v) => v.id === pin.id && v.sha256 === pin.sha256 && v.number === pin.number,
    )
    if (!entry || !version)
      throw Error(
        'Open the original workspace and check that all source versions are still available.',
      )
    return { ...entry, versions: [version] }
  })
}

export function comparePreparation(before: Fit, after: Fit, plan: StoragePlan, updated = false) {
  const a = before.terms[0],
    b = after.terms[0]
  if (
    !before.investigation ||
    !after.investigation ||
    a.label !== b.label ||
    JSON.stringify(before.investigation.coding) !== JSON.stringify(after.investigation.coding)
  )
    throw Error(
      'The model contrast or group coding changed. I cannot compare these estimates directly.',
    )
  const ratio = plan.family === 'cox' || plan.family === 'logistic'
  const reference = ratio ? 1 : 0
  const metric =
    plan.family === 'cox'
      ? 'hazard ratio'
      : plan.family === 'logistic'
        ? 'odds ratio'
        : plan.family === 'repeated'
          ? 'marginal coefficient'
          : 'coefficient'
  const fmt = (v: number) => String(+v.toPrecision(5))
  const originalMixed = before.investigation.longitudinal?.effect
  const revisedMixed = after.investigation.longitudinal?.effect
  const describe = (t: Pick<typeof a, 'value' | 'low' | 'high'>, n?: number) =>
    fmt(t.value) +
    ' (95% CI ' +
    fmt(t.low) +
    ' to ' +
    fmt(t.high) +
    (n == null ? '' : ', n = ' + n) +
    ')'
  const mixed =
    originalMixed && revisedMixed
      ? ' The linear random-intercept estimate changed from ' +
        describe(originalMixed) +
        ' to ' +
        describe(revisedMixed) +
        '.'
      : originalMixed || revisedMixed
        ? ' The random-intercept fit was unavailable for one version.'
        : ''
  const includes = (t: typeof a) => t.low <= reference && t.high >= reference
  const direction =
    (a.value - reference) * (b.value - reference) < 0
      ? 'The point estimate reverses direction.'
      : a.value === b.value
        ? 'The point estimate is unchanged.'
        : a.value === reference || b.value === reference
          ? 'One point estimate is at the null.'
          : 'The point estimates have the same direction.'
  const inference =
    includes(a) === includes(b)
      ? includes(b)
        ? 'Both intervals include '
        : 'Both intervals exclude '
      : includes(b)
        ? 'Only the revised interval includes '
        : 'Only the original interval includes '
  return (
    (updated ? 'Earlier and latest study versions for ' : 'Before and after preparation for ') +
    a.label +
    ' (' +
    metric +
    '). Original ' +
    describe(a, before.used) +
    (updated ? '. Latest ' : '. Prepared ') +
    describe(b, after.used) +
    '. ' +
    direction +
    ' ' +
    inference +
    reference +
    '.' +
    mixed +
    ' This descriptive comparison does not test the difference between estimates.' +
    (after.used !== before.used ? ' The records contributing to the analysis changed.' : '')
  )
}

// Keep the original design fixed, including the visit clock, mappings and factor choices.
// Prior-only columns used to compare adjustment sets are not part of the current design.
export async function compareCopies(
  inputs: Entry[],
  revised: Entry[],
  attachment: Attachment,
  reason: string,
  submit: typeof submitStorage,
  active: () => boolean,
  refresh = false,
) {
  const old = attachment.storedPlan!
  const plan: StoragePlan = {
    format: old.format,
    field: old.field,
    method: 'investigation',
    family: old.family ?? undefined,
    predictors: old.predictors,
    categorical: old.categorical,
    bindings: old.bindings,
    sheet: old.sheet ?? undefined,
    otherSheet: old.other?.sheet ?? undefined,
    key: old.key ?? undefined,
    visit: old.visit ?? undefined,
    unit: old.unit ?? undefined,
    window: old.window ?? undefined,
    event: old.event ?? undefined,
    participant: old.participant ?? undefined,
    site: old.site ?? undefined,
    subgroup: old.subgroup ?? undefined,
  }
  async function fit(files: Entry[]) {
    const [entry, ...others] = files
    const pin = pinOf(entry),
      size = entry.versions[0].size
    const linked = others.map((f) => ({ source: pinOf(f), size: f.versions[0].size }))
    const partner = linked.length ? { ...linked[0], additional: linked.slice(1) } : undefined
    const report = await submit(pin, partner, plan)
    const snapshot = storageSnapshot(report, pin, size, plan, partner)
    return { pin, size, partner, report, fit: snapshot.storedFit! }
  }
  const original = await fit(inputs)
  if (!active()) return
  const updated = await fit(revised)
  if (!active()) return
  if (
    original.report.image !== updated.report.image ||
    original.report.environment.script !== updated.report.environment.script
  )
    throw Error('The analysis environment changed between fits. Retry the comparison.')
  const summary = comparePreparation(original.fit, updated.fit, plan, refresh)
  return storageSnapshot(
    updated.report,
    updated.pin,
    updated.size,
    plan,
    updated.partner,
    reason,
    undefined,
    summary,
  )
}
