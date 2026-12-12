import type { Dataset } from './dataset'
import { analyze, profile, isMissing, type MissingRule } from './descriptive.ts'
import { compare, groupProblem } from './comparison.ts'
import { correlate } from './correlation.ts'
import type { ResearchModel } from './api'

export const operations = {
  summary: 'Numeric summary',
  counts: 'Category counts',
  groups: 'Group comparison',
  scatter: 'Scatter plot & correlation',
}
type Operation = keyof typeof operations
export type Plan = {
  operation: Operation
  x: string
  y: string | null
  missing: MissingRule
  unit: string
  yUnit: string
}
export type Revision = { question: string; plan: Plan; parent: number | null; source: string }
export type Field = { id: string; label: string; kind: 'number' | 'label' | 'empty' }
export const id = (index: number) => 'c' + (index + 1)
export const index = (key: string) => Number(key.slice(1)) - 1
export const paired = (op: Operation) => op === 'groups' || op === 'scatter'

export function columnKind(c: ReturnType<typeof profile>[number]): Field['kind'] {
  return !c.distinct ? 'empty' : c.invalid || c.leadingZero ? 'label' : 'number'
}

export function schema(data: Dataset): Field[] {
  return profile(data, 'common').map((c) => ({
    id: id(c.index),
    label: c.name,
    kind: columnKind(c),
  }))
}

// Only these fields may cross the browser boundary. Never spread a Dataset or a profile here.
export function projection(
  question: string,
  cols: Field[],
  model: ResearchModel,
  reasoning: string,
) {
  return {
    question,
    columns: cols.map(({ id, label, kind }) => ({ id, label, kind })),
    route: model.id,
    provider: model.provider,
    model: model.model,
    reasoning,
  }
}

export function modelPlan(raw: unknown, fields: Field[]): Plan {
  const invalid = () =>
    Error('The proposal did not match the selected columns. Adjust the settings here.')
  if (!raw || typeof raw !== 'object') throw invalid()
  const { operation, x, y, missing } = raw as Plan
  if (
    typeof operation !== 'string' ||
    !Object.hasOwn(operations, operation) ||
    !['blank', 'common'].includes(missing) ||
    Object.keys(raw).some((k) => !['operation', 'x', 'y', 'missing'].includes(k))
  )
    throw invalid()
  const a = fields.find((f) => f.id === x),
    b = fields.find((f) => f.id === y)
  if (
    !a ||
    (operation !== 'counts' && a.kind !== 'number') ||
    (paired(operation) ? !b || x === y : y !== null) ||
    (operation === 'scatter' && b?.kind !== 'number')
  )
    throw invalid()
  return { operation, x, y, missing, unit: '', yUnit: '' }
}

function words(text: string) {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
}

// Conservative, in-tab hints. Ambiguous fields remain unset for explicit review.
export function localPlan(
  question: string,
  fields: Field[],
  previous?: Plan,
): { plan: Plan; notice: string } {
  const text = ' ' + words(question) + ' '
  const names = fields.map((f) => words(f.label.replace(/\s*\([^()]+\)\s*$/, '')))
  const mentions = fields
    .map((field, i) => {
      const exact = text.indexOf(' ' + names[i] + ' ')
      const hits = names[i]
        .split(' ')
        .filter(
          (w) =>
            w.length >= 3 && !names.some((other, j) => j !== i && other.split(' ').includes(w)),
        )
        .map((w) => text.search(new RegExp(' ' + w + 's? ')))
        .filter((k) => k >= 0)
      return { field, at: exact >= 0 ? exact : hits.length ? Math.min(...hits) : -1 }
    })
    .filter((m) => m.at >= 0)
    .sort((a, b) => a.at - b.at)
  const numbers = mentions.filter((m) => m.field.kind === 'number')
  const categories = mentions.filter((m) => m.field.kind === 'label')
  const common = / (na|n a|null) /.test(text) && / (missing|exclude|ignore|drop|omit) /.test(text)
  const missing = / blanks? only /.test(text)
    ? 'blank'
    : common
      ? 'common'
      : (previous?.missing ?? 'blank')
  const scatter =
    / (scatter\w*|correlat\w*|association|relat\w*|pearson|spearman|versus|vs|against) /.test(
      text,
    ) ||
    (numbers.length === 2 && / (plot|graph) /.test(text) && !/ (by|across) /.test(text))
  const groups = / (by|across|compare|split|boxplot|box plot) /.test(text)
  const counts = / (count\w*|frequenc\w*|categor\w*) /.test(text)
  const summary = / (summar\w*|mean|median|distribution|histogram|descriptive) /.test(text)
  const unsupported =
    /[<>=]/.test(question) ||
    / (regression|predict\w*|adjust\w*|causal|p value|significance|anova|t test|survival|filter|stratifi\w*|excluding|where|only include|greater than|less than|above|below|between groups|confidence interval|log scale) /.test(
      text,
    )
  const op: Operation = scatter
    ? 'scatter'
    : counts
      ? 'counts'
      : groups
        ? 'groups'
        : summary
          ? 'summary'
          : (previous?.operation ?? 'summary')
  const reuse = / (same|it|that|this|them|again) /.test(text)
  const shortGroupRequest =
    categories.length === 1 &&
    /^(?:please )?(?:compare|split|group|box ?plot) (?:by|across) $/.test(
      text.slice(1, categories[0].at + 1),
    )
  const measure = previous?.operation === 'scatter' ? previous.y : previous?.x
  let x =
    numbers[0]?.field.id ?? (reuse || (op === 'groups' && shortGroupRequest) ? measure : null) ?? ''
  let y: string | null = null
  if (op === 'counts')
    x = categories[0]?.field.id ?? mentions[0]?.field.id ?? (reuse ? previous?.x : null) ?? ''
  if (op === 'groups')
    y =
      categories[0]?.field.id ??
      numbers[1]?.field.id ??
      (reuse && previous?.operation === op ? previous.y : null)
  if (op === 'scatter') {
    if (reuse && !numbers.length && previous?.operation === op) x = previous.x
    y = numbers[1]?.field.id ?? (reuse && previous?.operation === op ? previous.y : null)
    if (
      y &&
      numbers.length === 2 &&
      / (vs|versus|against) /.test(text.slice(numbers[0].at, numbers[1].at + 1))
    )
      [x, y] = [y, x]
  }
  const unitFor = (field: string | null) =>
    field && previous?.x === field
      ? previous.unit
      : field && previous?.y === field
        ? previous.yUnit
        : ''
  const ambiguous =
    mentions.some((m, i) => i > 0 && m.at === mentions[i - 1].at) ||
    mentions.length > (paired(op) ? 2 : 1)
  const unknown =
    unsupported ||
    (!scatter && !groups && !counts && !summary) ||
    (scatter && groups && categories.length > 0)
  if (ambiguous || unknown) {
    x = ''
    y = null
  }
  const notice = unknown
    ? 'This request may need a different method. Choose a supported analysis or revise the question.'
    : ambiguous || !x || (paired(op) && !y)
      ? 'Choose the intended columns before running.'
      : ''
  return {
    plan: {
      operation: op,
      x,
      y,
      missing,
      unit: op === 'counts' ? '' : unitFor(x),
      yUnit: op === 'scatter' ? unitFor(y) : '',
    },
    notice,
  }
}

export function checkPlan(table: Dataset, plan: Plan, columns = profile(table, plan.missing)) {
  const { operation, x, y } = plan
  const a = columns[index(x)],
    b = y ? columns[index(y)] : undefined
  if (!a || id(a.index) !== x || (paired(operation) && (!b || id(b.index) !== y)))
    return 'Choose the required columns.'
  if (paired(operation) && x === y) return 'Choose different columns.'
  const bad =
    operation !== 'counts' && a.invalid ? a : operation === 'scatter' && b?.invalid ? b : null
  if (bad)
    return (
      'Check ' +
      bad.name +
      ' in data row ' +
      bad.invalidRows[0] +
      '. Review the missing-value rule or choose a numeric column.'
    )
  if (operation !== 'scatter' && !a.distinct) return 'Choose a column with observed values.'
  if (operation === 'counts' && a.distinct > 30) return 'Choose at most 30 categories.'
  if (operation === 'groups' && b) return groupProblem(b.distinct)
  return ''
}

export function calculate(table: Dataset, plan: Plan) {
  const { operation, x, y, missing, unit, yUnit } = plan
  const i = index(x)
  if (operation === 'scatter' && y) return correlate(table, i, index(y), missing, unit, yUnit)
  if (operation === 'groups' && y) return compare(table, i, index(y), missing, unit)
  if (operation === 'summary' || operation === 'counts')
    return analyze(table, i, operation === 'summary' ? 'numeric' : 'categorical', missing, unit)
  throw Error('Choose a valid analysis.')
}

export function coverage(table: Dataset, plan: Plan) {
  const { x, y, missing, operation } = plan
  const count = table.rows.filter(
    (row) =>
      !isMissing(row[index(x)], missing) &&
      (operation !== 'scatter' || !y || !isMissing(row[index(y)], missing)),
  ).length
  return (
    count +
    ' of ' +
    table.rows.length +
    (operation === 'scatter' ? ' complete pairs' : ' observed rows')
  )
}
