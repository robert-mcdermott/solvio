import type { Dataset } from './dataset.ts'
import type { Field, Plan } from './dataPlans.ts'
import { baselineLabel, calculate, checkPlan, id, index } from './dataPlans.ts'
import { profile } from './descriptive.ts'
import type { WorkflowResults } from './tableWorkflow.ts'

export const signals = {
  baseline_coverage: 'Missing follow-up',
  incomplete_pairs: 'Incomplete pairs',
  undefined_correlation: 'Correlation unavailable',
  missing_measure: 'Missing measurements',
  group_totals: 'Missing values within groups',
}
export type Diagnostic = {
  basis: number
  signal: keyof typeof signals
  source: 'browser' | 'model'
}
type Option = Omit<Diagnostic, 'source'> & {
  measure: string
  group: string | null
  observed: number
}
export type CheckScope = {
  labels: Field[]
  validate: (step: Plan, previous: Plan[], columns: ReturnType<typeof profile>) => string
}
export type Candidate = {
  option: Option
  step: Plan
  title: string
  reason: string
}

export function identifier(label: string) {
  return /\b(?:id|identifier|mrn|email|name|phone|address|dob|subject|participant|patient|accession)\b/i.test(
    label.replaceAll('_', ' '),
  )
}

// Only propose checks tied to an observed limitation. No search over associations.
export function nextChecks(
  table: Dataset,
  steps: Plan[],
  results: WorkflowResults,
  scope?: CheckScope,
) {
  const options: Candidate[] = []
  if (!steps.length || steps.length >= 4 || results.length !== steps.length) return options
  if (!results.some(({ report: r }) => r.missing || ('reason' in r && r.reason))) return options
  const missing = steps[0].missing
  const columns = profile(table, missing)
  const blank = { missing, unit: '', yUnit: '', y: null }
  function offer(
    i: number,
    signal: Diagnostic['signal'],
    step: Plan,
    title: string,
    reason: string,
  ) {
    if (options.length >= 8) return
    const r = results[i].report
    const measureId = signal === 'group_totals' ? steps[i].x : step.x
    const groupId = step.operation === 'counts' ? step.x : step.y
    const label = (id: string) =>
      scope ? scope.labels.find((f) => f.id === id)?.label : table.columns[index(id)]
    const measure = label(measureId)
    const group = groupId ? label(groupId) : null
    if (!measure || (groupId && !group) || identifier(measure) || (group && identifier(group)))
      return
    if (scope ? scope.validate(step, steps, columns) : checkPlan(table, step, columns)) return
    const same = (old: Plan) =>
      old.operation === step.operation && old.x === step.x && old.y === step.y
    if (steps.some(same) || options.some((c) => same(c.step))) return
    options.push({
      step,
      title,
      reason,
      option: { basis: i + 1, signal, observed: r.observed, measure, group: group ?? null },
    })
  }
  function baselineCheck(i: number, x: string, y: string, unit: string) {
    offer(
      i,
      'baseline_coverage',
      { ...blank, operation: 'followup', x, y, unit },
      'Compare ' + table.columns[index(x)] + ' by availability of ' + table.columns[index(y)],
      'Check that each row is one participant, the first measure is baseline and the second is follow-up. A missing score alone cannot establish dropout.',
    )
  }
  // Prioritize downstream checks from the most recent result.
  for (let i = steps.length - 1; i >= 0; i--) {
    const s = steps[i],
      r = results[i].report
    if ('pearson' in r && s.y && (r.missing || r.reason)) {
      for (const x of [s.x, s.y]) {
        const isX = x === s.x
        const extra = isX ? r.missingYOnly : r.missingXOnly
        if (!extra && !r.reason) continue
        const label = table.columns[index(x)]
        offer(
          i,
          r.reason ? 'undefined_correlation' : 'incomplete_pairs',
          { ...blank, operation: 'summary', x, unit: isX ? s.unit : s.yUnit },
          'Summarize ' + label,
          r.reason
            ? r.reason + ' Inspect the distribution across all available rows.'
            : extra +
                ' additional ' +
                (extra === 1 ? 'row has' : 'rows have') +
                ' this measure without a complete pair. Check how the available count differs from the paired count.',
        )
      }
      if (r.observed && baselineLabel(r.column.name) !== baselineLabel(r.yColumn.name)) {
        const first = baselineLabel(r.column.name)
        if (first ? r.missingYOnly : r.missingXOnly)
          baselineCheck(i, first ? s.x : s.y, first ? s.y : s.x, first ? s.unit : s.yUnit)
      }
    } else if (s.operation === 'groups' && 'groups' in r && r.missing && s.y) {
      offer(
        i,
        'group_totals',
        { ...blank, operation: 'counts', x: s.y },
        'Count rows by ' + r.groupBy.name,
        'Check group sizes before excluding missing ' +
          r.column.name +
          ' measurements. Rows without a group label are reported separately.',
      )
    } else if (s.operation === 'summary' && r.missing) {
      for (const col of columns) {
        if (!col.invalid || col.leadingZero || col.distinct >= table.rows.length - col.missing)
          continue
        offer(
          i,
          'missing_measure',
          { ...blank, operation: 'groups', x: s.x, y: id(col.index), unit: s.unit },
          'Compare ' + r.column.name + ' by ' + col.name,
          'Check how many measurements are available in each group. Unequal coverage can affect a comparison.',
        )
      }
      if (
        !baselineLabel(r.column.name) &&
        /\b(?:week|month|day|visit|follow[ -]?up|post[ -]?treatment)\b/i.test(
          r.column.name.replaceAll('_', ' '),
        )
      ) {
        for (const col of columns) {
          if (baselineLabel(col.name) && !col.leadingZero) baselineCheck(i, id(col.index), s.x, '')
        }
      }
    }
  }
  return options
}

// Explicit projection: no table, category values, row indexes, estimates, units or earlier prompts.
export function checkPayload(
  question: string,
  total: number,
  missing: Plan['missing'],
  choices: Candidate[],
) {
  return {
    question: question.trim(),
    total,
    missing,
    options: choices.map(({ option: { basis, signal, observed, measure, group } }) => ({
      basis,
      signal,
      observed,
      measure,
      group,
    })),
  }
}

export function selectedCheck(raw: unknown, choices: Candidate[]) {
  if (
    !raw ||
    typeof raw !== 'object' ||
    Object.keys(raw).length !== 1 ||
    !('choice' in raw) ||
    typeof raw.choice !== 'number' ||
    !Number.isInteger(raw.choice) ||
    raw.choice < 0 ||
    raw.choice > choices.length
  )
    throw Error('No valid choice was returned. Review the checks locally.')
  return raw.choice === 0 ? null : choices[raw.choice - 1]
}

export function extend(
  table: Dataset,
  steps: Plan[],
  results: WorkflowResults,
  checks: Diagnostic[],
  candidate: Candidate,
  source: Diagnostic['source'],
  scope?: CheckScope,
) {
  const current = nextChecks(table, steps, results, scope).find(
    (c) =>
      c.option.basis === candidate.option.basis &&
      c.option.signal === candidate.option.signal &&
      c.step.x === candidate.step.x &&
      c.step.y === candidate.step.y,
  )
  if (!current) throw Error('This check is no longer available. Review the results again.')
  const { basis, signal } = current.option
  return {
    plan: { steps: [...steps, current.step], focus: steps.length },
    results: [...results, calculate(table, current.step)],
    checks: [...checks, { basis, signal, source }],
  }
}

export function checkNotes(results: WorkflowResults, checks: Diagnostic[]) {
  return checks.map(({ basis, signal, source }, i) => {
    const pos = results.length - checks.length + i
    const earlier = results[basis - 1].report
    const current = results[pos].report
    const total = earlier.input.rows
    let detail = ''
    if (signal === 'baseline_coverage' && 'groups' in current) {
      detail = current.groups
        .map((g) => g.value + ' · baseline available ' + g.observed + '/' + g.count)
        .join(', ')
    } else if (signal === 'missing_measure' && 'groups' in current) {
      const observed = current.groups
        .slice(0, 8)
        .map((g) => (g.value ?? 'Missing group') + ' ' + g.observed + '/' + g.count)
      detail =
        'Observed by group · ' +
        observed.join(', ') +
        (current.groups.length > 8 ? ' (first 8 groups)' : '')
    } else if (signal === 'group_totals') {
      detail =
        'Counts include rows missing the measurement. ' +
        current.missing +
        ' rows lack a group label.'
    } else if ('pearson' in earlier) {
      detail =
        (earlier.reason ? earlier.reason + ' ' : '') +
        current.observed +
        ' available measurements, ' +
        (current.observed - earlier.observed) +
        ' outside complete pairs.'
    }
    return (
      'Step ' +
      (pos + 1) +
      ' · ' +
      (source === 'model' ? 'Model suggestion' : 'Browser check') +
      ' after step ' +
      basis +
      ' · ' +
      signals[signal] +
      ' (' +
      earlier.observed +
      '/' +
      total +
      ' observed). ' +
      detail
    )
  })
}
