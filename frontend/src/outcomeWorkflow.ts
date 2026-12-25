import type { Dataset } from './dataset.ts'
import { id, index, columnKind, type Plan } from './dataPlans.ts'
import { isMissing, profile } from './descriptive.ts'
import { privateColumn, inspectTable } from './tableGuide.ts'
import { independentRisk } from './studyAnalysis.ts'
import type { WorkflowPlan, WorkflowResults } from './tableWorkflow.ts'

export function outcomeRequest(text: string) {
  if (
    text.length > 600 ||
    /\b(?:only|without|among|where|filter|excluding|adjust\w*|predict\w*|model|caus\w*|private|sensitive|server|storage|podman|container|python|versus|vs|by|and|with|for|between|not|never|avoid)\b/i.test(
      text,
    )
  )
    return
  const question = text
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/[.!?]+$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
  const start = /^(?:in|using) this table,? /i
  const end = / (?:in|from|on) this table$/i
  if (!start.test(question) && !end.test(question)) return
  return /^(?:what (?:stands out about|stands out in|can (?:we|i|you) learn about|patterns do you see in)|explore|investigate|look into|analy[sz]e|tell me about) ([\p{L}\d][\p{L}\d ._-]{0,99})$/iu.exec(
    question.replace(start, '').replace(end, ''),
  )?.[1]
}

const normal = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .replace(/[ ._-]+/g, ' ')
const grouping =
  /^(?:(?:treatment|study|exposure) )?(?:arm|group|treatment|sex|species|site|cohort|class|stage|subtype|condition|region|island|genotype|dose group)$/
const design =
  /\b(?:index|row|number|code|key|zip|batch|visit|status|event|death|time|date|year|month|day|timepoint|followup|outcome date|rank|weighting|postcode|longitude|latitude)\b/

// Freeze column roles before estimating associations. Prefer complete overlap,
// breaking ties in source order. No effect sizes, p-values or model scores.
export function outcomePlan(table: Dataset, name: string): WorkflowPlan {
  const cols = profile(table, 'common')
  const risk = independentRisk(table, cols)
  if (risk) throw Error(risk)
  const info = inspectTable(table, undefined, undefined, cols)
  if (info.options.some((o) => 'skill' in o))
    throw Error(
      'This looks like a specialized study table. Check the study design before exploring independent measurements.',
    )
  const continuous = (c: (typeof cols)[number]) =>
    !privateColumn(c.name) &&
    !grouping.test(normal(c.name)) &&
    !design.test(normal(c.name)) &&
    columnKind(c) === 'number' &&
    c.distinct >= 5 &&
    c.name.length <= 100
  const outcomes = cols.filter((c) => normal(c.name) === normal(name))
  const [target] = outcomes
  if (
    outcomes.length !== 1 ||
    !continuous(target) ||
    new Set(
      table.rows
        .filter((r) => !isMissing(r[target.index], 'common'))
        .map((r) => Number(r[target.index])),
    ).size < 5
  ) {
    const candidates = cols
      .filter(continuous)
      .slice(0, 6)
      .map((c) => c.name)
    throw Error(
      'Name one continuous measurement with at least five distinct values.' +
        (candidates.length
          ? ' Possible columns include ' + candidates.join(', ') + '.'
          : ' Check identifiers, group codes and missing values.'),
    )
  }
  const observed = table.rows.filter((row) => !isMissing(row[target.index], 'common'))
  const eligible = cols
    .flatMap((c) => {
      if (c === target || privateColumn(c.name) || c.name.length > 100) return []
      const group = grouping.test(normal(c.name))
      if (group ? c.distinct < 2 || c.distinct > 8 : !continuous(c)) return []
      const pairs = observed.filter((row) => !isMissing(row[c.index], 'common'))
      if (pairs.length < 6) return []
      const levels = new Map<string, number>()
      for (const row of pairs) {
        const value = row[c.index]
        levels.set(value, (levels.get(value) ?? 0) + 1)
      }
      if (group) {
        if (
          levels.size !== c.distinct ||
          [...levels].some(([v, n]) => n < 2 || v.length > 50 || /[\p{Cc}\p{Cf}]/u.test(v))
        )
          return []
      } else if (
        new Set(pairs.map((r) => Number(r[c.index]))).size < 5 ||
        new Set(pairs.map((r) => Number(r[target.index]))).size < 3
      )
        return []
      return [{ group, at: c.index, n: pairs.length }]
    })
    .sort((a, b) => b.n - a.n || a.at - b.at)
  const group = eligible.find((x) => x.group)
  const measure = eligible.find((x) => !x.group)
  if (!group && !measure)
    throw Error(
      'No eligible comparison with six complete rows. Ask for a summary of ' +
        target.name +
        ' or name a specific comparison.',
    )
  const step = (operation: Plan['operation'], x: number, y?: number): Plan => ({
    operation,
    x: id(x),
    y: y === undefined ? null : id(y),
    missing: 'common',
    unit: '',
    yUnit: '',
  })
  const steps = [step('summary', target.index)]
  if (group) steps.push(step('counts', group.at), step('groups', target.index, group.at))
  if (measure) {
    if (!group) steps.push(step('summary', measure.at))
    steps.push(step('scatter', measure.at, target.index))
  }
  // A grouped plot avoids storing individual numeric pairs when both are available.
  return { steps, focus: group ? 2 : measure!.n <= 3000 ? 2 : 0 }
}

export function outcomeNotes(table: Dataset, plan: WorkflowPlan, results: WorkflowResults) {
  const name = table.columns[index(plan.steps[0].x)]
  const expected = outcomePlan(table, name)
  if (
    plan.focus !== expected.focus ||
    plan.steps.length !== expected.steps.length ||
    expected.steps.some((s, i) =>
      Object.keys(s).some((key) => s[key as keyof Plan] !== plan.steps[i][key as keyof Plan]),
    )
  )
    throw Error('The selected workflow no longer matches the outcome and available rows.')
  const fmt = (n: number) => String(+n.toPrecision(4))
  const findings: string[] = []
  for (const { report: r } of results) {
    if ('groups' in r) {
      const groups = r.groups.filter((g) => g.value !== null && g.statistics)
      const means = groups.map((g) => g.statistics!.mean)
      const low = groups[means.indexOf(Math.min(...means))]
      const high = groups[means.indexOf(Math.max(...means))]
      const gap = high.statistics!.mean - low.statistics!.mean
      findings.push(
        gap === 0
          ? 'Observed group means were equal.'
          : 'Across ' +
              r.groupBy.name +
              ', the observed mean was highest in ' +
              high.value +
              ' and lowest in ' +
              low.value +
              ' (spread ' +
              fmt(gap) +
              ').',
      )
      if (r.groups.some((g) => g.value === null))
        findings.push('Missing group labels were excluded from that comparison.')
    }
    if ('pearson' in r && r.pearson !== null && r.spearman !== null) {
      const conflict = r.pearson * r.spearman < 0
      findings.push(
        'For ' +
          r.column.name +
          ' and ' +
          name +
          ', Pearson r = ' +
          fmt(r.pearson) +
          ' and Spearman ρ = ' +
          fmt(r.spearman) +
          ' across ' +
          r.observed +
          ' pairs.' +
          (conflict
            ? ' The directions disagree. Inspect the scatter plot before interpreting a trend.'
            : ''),
      )
    }
  }
  return [
    'Exploring ' + name + ' · ' + findings.join(' '),
    'I selected up to one recognized grouping field and one numeric comparison by overlap with observed ' +
      name +
      ' values, breaking ties in file order. These are unadjusted descriptions. Check independence, units and potential confounding.',
  ].join('\n')
}
