import { csvCell } from './csv.ts'
import { measurement } from './descriptive.ts'
import type { Dataset } from './dataset.ts'
import type { Snapshot } from './resultSummary.ts'
import type { Attachment } from './api.ts'

export const dictionaryGoal = (goal: string) =>
  /\b(?:data[ -]?dictionar(?:y|ies)|dictionaries|code[ -]?books?|harmoni[sz](?:e|ing|ation)|measurement compatibility|(?:measurements?|units?) (?:are |look )?(?:compatible|comparable|incompatible|consistent|match|differ)|incompatible (?:measurements|units)|(?:check|compare|align|match) (?:the )?(?:measurements|units|field mappings))\b/i.test(
    goal,
  )
export function namedDictionaries(goal: string, names: string[]) {
  return (
    names.filter((n) =>
      /(?:^|[._ -])(?:code[ _-]?book|(?:data[ _-]?)?dict(?:ionary)?)(?:[._ -]|$)/i.test(n),
    ).length === 2 &&
    /\b(?:compare|match|map|align|compatible|comparable|pool|combine|merge|differences?|incompatible)\b/i.test(
      goal,
    )
  )
}
export function reviewRequest(goal: string, inputs: { name: string }[]) {
  return (
    dictionaryGoal(goal) ||
    checkMappings(goal) ||
    namedDictionaries(
      goal,
      inputs.map((f) => f.name),
    )
  )
}
export const checkMappings = (goal: string) =>
  /\b(?:check|test|validate|verify|apply)\b.*\b(?:these|those|the|our|this) (?:field )?(?:mappings?|crosswalk|harmoni[sz]ation plan)\b/i.test(
    goal,
  )

type Pin = NonNullable<Attachment['inspection']>
const decisions = ['Keep separate', 'Review', 'Convert', 'Recode', 'Aligned', 'Unmatched'] as const
type Decision = (typeof decisions)[number]
export type Mapping = {
  a: string
  b: string
  unitA: string
  unitB: string
  basis: string
  decision: Decision
  action: string
  checks: string
}
export type DictionaryReview = {
  version: 1
  sources: Pin[]
  rows: Mapping[]
  coverage: string
}
const headers = {
  field: [
    'field',
    'variable',
    'variable name',
    'field name',
    'column name',
    'column',
    'name',
    'variable field name',
  ],
  concept: ['concept', 'concept id', 'concept code', 'standard code'],
  label: ['label', 'field label', 'variable label'],
  definition: ['definition', 'description', 'variable definition', 'variable description'],
  unit: ['unit', 'units', 'measurement unit'],
  kind: ['type', 'data type', 'field type', 'variable type'],
  time: ['time', 'timepoint', 'time point', 'visit', 'timing', 'window'],
  method: ['method', 'assay', 'instrument', 'ascertainment', 'measurement method'],
  specimen: ['specimen', 'sample type', 'matrix'],
  coding: ['coding', 'codes', 'categories', 'value labels', 'values'],
  missing: ['missing', 'missing codes', 'missing code', 'missing values', 'missing value'],
  transform: ['scale', 'transformation', 'transform'],
}
type Key = keyof typeof headers
type Field = Record<Key, string>
const norm = (s: string) =>
  s
    .toLowerCase()
    .replace(/[\s_/-]+/g, ' ')
    .trim()
const keys = Object.keys(headers) as Key[]
export { schema as dictionarySchema }
function schema(table: Pick<Dataset, 'columns'>) {
  const names = table.columns.map(norm)
  const columns = keys.map((k) => names.flatMap((s, i) => (headers[k].includes(s) ? [i] : [])))
  // A patient table with name, time or visit columns is not a codebook.
  if (
    !columns[0].length ||
    !(['concept', 'label', 'definition', 'unit', 'kind', 'coding'] as Key[]).some(
      (k) => columns[keys.indexOf(k)].length,
    )
  )
    return
  if (
    names[columns[0][0]] === 'name' &&
    !(['unit', 'definition', 'concept', 'coding'] as Key[]).some(
      (k) => columns[keys.indexOf(k)].length,
    )
  )
    return
  const ambiguous = columns.findIndex((c) => c.length > 1)
  if (ambiguous >= 0)
    throw Error(
      'Use one ' +
        keys[ambiguous] +
        ' column per dictionary. Combine all relevant definitions or methods in that column.',
    )
  return {
    indices: columns.map((c) => c[0]),
    extra: names.length !== columns.flat().length,
  }
}
export function dictionary(table: Dataset, indices: number[]) {
  if (table.rows.length > 100)
    throw Error('Choose up to 100 fields per dictionary for this review.')
  const seen = new Set<string>()
  return table.rows.map((row, i) => {
    const f = Object.fromEntries(keys.map((k, j) => [k, row[indices[j]] ?? ''])) as Field
    if (!f.field || seen.has(norm(f.field)))
      throw Error('Use one row per distinct field. Check dictionary row ' + (i + 2) + '.')
    if (
      Object.values(f).some((v) => v.length > 240 || /[\p{Cc}\p{Cf}]/u.test(v)) ||
      f.field.length > 120 ||
      f.unit.length > 32
    )
      throw Error(
        'Use single-line dictionary entries up to 240 characters, field names up to 120 and units up to 32. Check row ' +
          (i + 2) +
          '.',
      )
    seen.add(norm(f.field))
    return f
  })
}

// Exact, case-sensitive scales only. Never derive a conversion from the sample distributions.
export function scale(unit: string): [string, number] | undefined {
  const u = unit.replaceAll('μ', 'µ')
  const concentration =
    /^(kg|g|mg|µg|ug|ng|pg|mol|mmol|µmol|umol|nmol)(?:\/(L|dL|mL|µL|uL))?$/.exec(u)
  if (concentration) {
    const [, quantity, volume] = concentration
    const prefix: Record<string, number> = {
      k: 3,
      '': 0,
      m: -3,
      µ: -6,
      u: -6,
      n: -9,
      p: -12,
    }
    const liters: Record<string, number> = {
      L: 0,
      dL: -1,
      mL: -3,
      µL: -6,
      uL: -6,
    }
    return [
      (quantity.endsWith('mol') ? 'amount' : 'mass') + (volume ? ' per volume' : ''),
      10 ** (prefix[quantity.replace(/(?:mol|g)$/, '')] - (volume ? liters[volume] : 0)),
    ]
  }
  const groups: Record<string, Record<string, number>> = {
    length: { m: 1, cm: 0.01, mm: 0.001 },
    time: {
      s: 1,
      seconds: 1,
      min: 60,
      minutes: 60,
      h: 3600,
      hours: 3600,
      d: 86400,
      days: 86400,
      weeks: 604800,
    },
    rate: { 'beats/min': 1, 'beats/s': 60, bpm: 1 },
    volume: { L: 1, dL: 0.1, mL: 0.001, µL: 0.000001, uL: 0.000001 },
  }
  for (const [dimension, units] of Object.entries(groups))
    if (Object.hasOwn(units, u)) return [dimension, units[u]]
}
const known = (s: string) =>
  !!s && !/^(?:\?|unknown|unspecified|not recorded|n\/?a|null|missing|none|-+)$/i.test(s)
const kind = (f: Field) =>
  /^(?:numeric|number|integer|continuous|float|double|decimal|quantitative)$/i.test(f.kind)
    ? 'numeric'
    : /^(?:categorical|category|binary|nominal|factor|boolean)$/i.test(f.kind)
      ? 'category'
      : ''
function codes(f: Field) {
  const map = new Map<string, string>()
  for (const pair of f.coding.split(/[;|]/)) {
    const parts = pair.split(/[=:]/).map((s) => s.trim())
    if (
      parts.length !== 2 ||
      parts.some((s) => !s) ||
      map.has(parts[0]) ||
      [...map.values()].includes(parts[1])
    )
      return
    map.set(parts[0], parts[1])
  }
  return map.size > 1 ? map : undefined
}
const missing = (f: Field) =>
  new Set(
    f.missing
      .split(/[;|]/)
      .map((s) => s.trim())
      .filter(Boolean),
  )
function inspect(f: Field, table: Dataset) {
  const col = table.columns.indexOf(f.field)
  if (col < 0) return { issue: true, summary: 'column absent' }
  const skip = missing(f),
    map = codes(f)
  let absent = 0,
    invalid = 0
  for (const row of table.rows) {
    const value = row[col]
    if (!value || skip.has(value)) absent++
    else if (kind(f) === 'numeric' ? measurement(value) === null : map && !map.has(value)) invalid++
  }
  return {
    issue: !!invalid || absent === table.rows.length,
    summary:
      absent + '/' + table.rows.length + ' missing' + (invalid ? ', ' + invalid + ' invalid' : ''),
  }
}
const display = (f: Field) => f.field + (f.unit ? ' (' + f.unit + ')' : '')
function compare(a: Field, b: Field, data: Dataset[], extra: boolean): Mapping {
  const checks = data.map((table, i) => inspect(i ? b : a, table))
  const result = (decision: Decision, action: string): Mapping => ({
    a: a.field,
    b: b.field,
    unitA: a.unit,
    unitB: b.unit,
    basis: [
      known(a.concept) && a.concept === b.concept
        ? 'Concept ' + a.concept
        : known(a.definition) && a.definition === b.definition
          ? 'Shared definition'
          : known(a.label) && a.label === b.label
            ? 'Label ' + a.label
            : 'Field name only',
      ...(['time', 'method', 'specimen', 'transform'] as const).flatMap((key) =>
        known(a[key]) && a[key] === b[key] ? [a[key]] : [],
      ),
    ].join(' · '),
    decision,
    action,
    checks: checks.map((c, i) => (i ? 'B ' : 'A ') + c.summary).join(' · '),
  })
  const reasons: string[] = [],
    review: string[] = []
  if (a.concept && b.concept && a.concept !== b.concept) reasons.push('Different concept IDs')
  if (!known(a.concept) || !known(b.concept)) {
    if (!known(a.definition) || a.definition !== b.definition)
      review.push('Confirm a shared concept ID or identical definition')
  }
  for (const [key, name] of [
    ['definition', 'definition'],
    ['time', 'timing'],
    ['specimen', 'specimen'],
    ['method', 'method'],
    ['transform', 'scale'],
  ] as const) {
    const x = a[key],
      y = b[key]
    if (known(x) && known(y) && x !== y)
      reasons.push('Different ' + name + ' (' + x + ' vs ' + y + ')')
    else if ((!known(x) || !known(y)) && (x || y || key === 'time' || key === 'method'))
      review.push('Confirm ' + name + ' in both studies')
  }
  if (a.label && b.label && a.label !== b.label) review.push('Check differing labels')
  if (!kind(a) || !kind(b)) review.push('Specify numeric or categorical type')
  else if (kind(a) !== kind(b)) reasons.push('Different variable types')
  if (checks.some((c) => c.issue))
    review.push('Resolve absent columns, missing-only fields or invalid values')
  if (extra) review.push('Check unrecognized metadata columns for additional restrictions')
  if (a.missing !== b.missing)
    review.push(
      'Treat each site’s missing codes separately (A ' +
        (a.missing || 'blanks only') +
        ', B ' +
        (b.missing || 'blanks only') +
        ') before any transformation',
    )
  if ([a, b].some((f) => f.missing.includes(','))) review.push('List missing codes separated by |')
  if ([a, b].some((f) => [...missing(f)].some((code) => codes(f)?.has(code))))
    reasons.push('A category is also a missing code')
  let decision: Decision = 'Aligned',
    action = 'Retain the documented coding and units.'
  if (kind(a) === 'category' && kind(b) === 'category') {
    const left = codes(a),
      right = codes(b)
    if (a.unit !== b.unit) reasons.push('Different category units')
    if (!left || !right) review.push('Supply unique code=label pairs separated by |')
    else {
      const target = new Map([...left].map(([k, v]) => [v, k]))
      if (left.size !== right.size || [...right.values()].some((v) => !target.has(v)))
        reasons.push(
          'Category labels differ. Define a shared outcome or retain site-specific estimates',
        )
      else if ([...right].some(([k, v]) => target.get(v) !== k)) {
        decision = 'Recode'
        action =
          'Remap B in one step by label. ' +
          [...right].map(([k, v]) => k + ' → ' + target.get(v) + ' (' + v + ')').join(', ') +
          '.'
      }
    }
  } else {
    const x = scale(a.unit),
      y = scale(b.unit)
    if ([x, y].some((s) => s?.[0].endsWith('per volume')) && !a.specimen && !b.specimen)
      review.push('Confirm both specimen types')
    for (const f of [a, b]) {
      const embedded = f.field.match(/(?:\[([^\]]+)\]|\(([^)]+)\)|_([A-Za-zµμ]+))$/)
      const stated = embedded?.slice(1).find(Boolean)
      if (stated && scale(stated) && f.unit && stated !== f.unit)
        reasons.push('Field name suggests ' + stated + ' but the dictionary lists ' + f.unit)
    }
    if (a.coding || b.coding) review.push('Verify numeric coding and any reserved values')
    if ([a, b].some((f) => [...missing(f)].some((v) => measurement(v) !== null)))
      review.push('Replace numeric missing codes with blanks in analysis copies')
    if (!known(a.unit) || !known(b.unit)) review.push('Document both units')
    else if (a.unit !== b.unit) {
      if (!x || !y) review.push('No supported conversion. Obtain a validated crosswalk')
      else if (x[0] !== y[0])
        reasons.push('Incompatible dimensions. Require a measure-specific reference')
      else if (
        [a, b].some((f) => f.transform && !/^(?:raw|linear|untransformed)$/i.test(f.transform))
      )
        review.push('Resolve transformed scales before conversion')
      else {
        decision = 'Convert'
        const factor = +(y[1] / x[1]).toPrecision(12)
        const inverse = +(x[1] / y[1]).toPrecision(12)
        action =
          'Multiply observed B values by ' +
          (Number.isInteger(inverse) && inverse > 1 ? '1/' + inverse : factor) +
          ' to express in ' +
          a.unit +
          '. Check the range after conversion.'
      }
    }
  }
  if (reasons.length) {
    const strategies: string[] = []
    if (a.time !== b.time) strategies.push('Restrict to a common visit window if available')
    if (a.method !== b.method || a.specimen !== b.specimen)
      strategies.push('Require paired measurements or validated agreement before pooling')
    if (!strategies.length) strategies.push('Use separate estimates until resolved')
    return result('Keep separate', [...reasons, ...strategies].join('. ') + '.')
  }
  if (review.length) return result('Review', review.join('. ') + '.')
  return result(decision, action)
}

function match(a: Field, b: Field) {
  return (
    (known(a.concept) && a.concept === b.concept) ||
    norm(a.field) === norm(b.field) ||
    (known(a.label) && a.label === b.label) ||
    (known(a.definition) && a.definition === b.definition)
  )
}
// Rebuild the operation from the pinned codebooks. No executable values
// are extracted from the review prose or from model output.
export function mappingOperation(pair: Mapping, books: Dataset[]) {
  const [a, b] = books.map((table, i) =>
    dictionary(table, schema(table)!.indices).find((f) => f.field === (i ? pair.b : pair.a))!,
  )
  if (!a || !b || !['Aligned', 'Convert', 'Recode'].includes(pair.decision))
    throw Error('Resolve the field mapping before analysis.')
  const factor = pair.decision === 'Convert' ? scale(b.unit)![1] / scale(a.unit)![1] : 1
  const target = codes(a),
    source = codes(b)
  const recode = new Map<string, string>()
  if (target && source) {
    const index = new Map([...target].map(([code, label]) => [label, code]))
    for (const [code, label] of source) recode.set(code, index.get(label)!)
  }
  return { factor, recode, target, missing: [missing(a), missing(b)] }
}

function mappings(a: Field[], b: Field[], data: Dataset[], extra: boolean) {
  const candidates = a.map((f) => b.filter((g) => match(f, g)))
  const counts = new Map<Field, number>()
  for (const group of candidates) for (const f of group) counts.set(f, (counts.get(f) ?? 0) + 1)
  const rows = a.map((f, i): Mapping => {
    const group = candidates[i]
    if (group.length === 1 && counts.get(group[0]) === 1) return compare(f, group[0], data, extra)
    return {
      a: f.field,
      b: '',
      unitA: f.unit,
      unitB: '',
      basis: '',
      decision: group.length ? 'Review' : 'Unmatched',
      action: group.length
        ? 'Ambiguous match. Resolve competing fields in B including ' +
          group.slice(0, 3).map(display).join(', ') +
          '.'
        : 'Find a documented counterpart in B or omit from joint analyses.',
      checks: '',
    }
  })
  for (const f of b)
    if (!counts.has(f))
      rows.push({
        a: '',
        b: f.field,
        unitA: '',
        unitB: f.unit,
        basis: '',
        decision: 'Unmatched',
        action: 'Find a documented counterpart in A or omit from joint analyses.',
        checks: '',
      })
  return rows
}

export function reviewDictionaries(files: { pin: Pin; table: Dataset }[]): Snapshot {
  if (
    ![2, 4].includes(files.length) ||
    new Set(files.map((f) => f.pin.id)).size !== files.length ||
    files.some(({ pin, table }) => !table.sha256 || table.sha256 !== pin.sha256)
  )
    throw Error(
      'Check file versions. Use two distinct dictionaries and optionally two cohort tables.',
    )
  const parsed = files.map((f) => ({ ...f, schema: schema(f.table) }))
  const dict = parsed.filter((f) => f.schema),
    data = parsed.filter((f) => !f.schema)
  if (dict.length !== 2)
    throw Error(
      'Provide two dictionaries with a variable or field column and metadata such as unit, type or definition. Optionally include two cohort tables in the same order.',
    )
  const [a, b] = dict.map((f) => dictionary(f.table, f.schema!.indices))
  const extra = dict.some((f) => f.schema!.extra)
  const rows = mappings(
    a,
    b,
    data.map((f) => f.table),
    extra,
  )
  const coverage = data.length
    ? data
        .map(({ table }, i) => {
          const fields = (i ? b : a).map((f) => f.field)
          const matched = table.columns.filter((name) => fields.includes(name)).length
          if (!matched)
            throw Error(
              'No exact dictionary headers matched cohort ' +
                (i ? 'B' : 'A') +
                '. Check the file order and variable names.',
            )
          return (
            (i ? 'B ' : 'A ') +
            matched +
            '/' +
            fields.length +
            ' documented fields found, ' +
            (table.columns.length - matched) +
            ' undocumented columns'
          )
        })
        .join(' · ')
    : 'Dictionary review only. Include both cohort tables to check columns, missingness and invalid values.'
  if (rows.reduce((n, r) => n + JSON.stringify(r).length, 0) > 55000)
    throw Error('Review fewer variables at a time to keep the report within the chat limit.')
  const dictionaryReview: DictionaryReview = {
    version: 1,
    sources: [...dict, ...data].map((f) => f.pin),
    rows,
    coverage,
  }
  const chart = {
    synthetic: false,
    title: 'Cohort harmonization',
    axis: 'Proposed field mappings',
    rows: decisions.map((label) => ({
      label,
      value: rows.filter((r) => r.decision === label).length,
    })),
  }
  const notes = [
    chart.title + ' · B to A · proposals only. No data changed.',
    coverage,
    chart.rows.map((r) => r.label + ' ' + r.value).join(' · '),
  ]
  const sorted = rows
    .slice()
    .sort((x, y) => decisions.indexOf(x.decision) - decisions.indexOf(y.decision))
  for (const r of sorted) {
    const line = [mappingLabel(r), r.decision, r.action, r.basis, r.checks]
      .filter(Boolean)
      .join(' · ')
    if (notes.join('\n').length + line.length > 3900) {
      notes.push('Additional mappings are in the saved review.')
      break
    }
    notes.push(line)
  }
  return {
    chart,
    text: notes.join('\n'),
    name: 'harmonization.txt',
    dictionaryReview,
  }
}
export function mappingLabel(r: Mapping) {
  return [
    r.b + (r.unitB ? ' (' + r.unitB + ')' : '') || '—',
    r.a + (r.unitA ? ' (' + r.unitA + ')' : '') || '—',
  ].join(' → ')
}
export function mappingCsv(report: DictionaryReview, testFields?: string[]) {
  return [
    [
      'Reference A',
      'Unit A',
      testFields ? 'Source C (dictionary B)' : 'Source B',
      'Unit B',
      'Decision',
      testFields ? 'Reviewed rule (B dictionary)' : 'Proposal only',
      'Basis',
      testFields ? 'Data checks (A and C)' : 'Data checks',
      ...report.sources.map(
        (_, i) =>
          ['Dictionary A', 'Dictionary B', 'Cohort A', testFields ? 'Cohort C' : 'Cohort B'][i] +
          ' SHA-256',
      ),
    ],
    ...report.rows
      .filter((r) => !testFields || testFields.includes(r.a))
      .map((r) => [
        r.a,
        r.unitA,
        r.b,
        r.unitB,
        r.decision,
        r.action,
        r.basis,
        testFields ? r.checks.replace(' · B ', ' · C ') : r.checks,
        ...report.sources.map((s) => s.sha256),
      ]),
  ]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}

// Screen only the exact data pairs reviewed in this chat. A newer review can
// supersede an earlier one, but a metadata-only review cannot clear a conflict.
export function checkReviewedFactors(
  reviews: (DictionaryReview | undefined)[],
  training: Dataset,
  plan: { outcome: number; predictors: number[]; external?: string; transport?: string },
) {
  if (!training.sha256 || !plan.external) return
  const inputs = [training.sha256, plan.external, ...(plan.transport ? [plan.transport] : [])]
  const seen = new Set<string>()
  for (const review of reviews.slice().reverse()) {
    if (!review || review.sources.length !== 4) continue
    const pair = review.sources
      .slice(2)
      .map((s) => s.sha256)
      .sort()
    if (!pair.every((d) => inputs.includes(d)) || seen.has(pair.join())) continue
    seen.add(pair.join())
    for (const index of [plan.outcome, ...plan.predictors]) {
      const field = training.columns[index].trim().toLowerCase()
      const matches = review.rows.filter((r) =>
        [r.a, r.b].some((s) => s.trim().toLowerCase() === field),
      )
      if (
        matches.length !== 1 ||
        matches[0].decision !== 'Aligned' ||
        matches[0].a.toLowerCase() !== matches[0].b.toLowerCase()
      ) {
        const why =
          matches.length === 1
            ? matches[0].action
            : 'Confirm a single shared definition and coding.'
        throw Error(
          'Scoring paused for ' +
            training.columns[index] +
            '. ' +
            why +
            ' Review the dictionaries with the analysis files after resolving the mapping.',
        )
      }
    }
  }
}
