import { identifier } from './adaptiveAnalysis.ts'
import { suggestColumns } from './association.ts'
import { groupProblem } from './comparison.ts'
import {
  baselineLabel,
  checkPlan,
  columnKind,
  id,
  index,
  type Field,
  type Plan,
} from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile } from './descriptive.ts'
import { initialExpression } from './expression.ts'
import { initialPlan } from './forest.ts'
import { initialSurvival } from './survival.ts'
import type { TableSkill } from './skillCatalog.ts'
import type { WorkflowPlan } from './tableWorkflow.ts'

export type Advice = { title: string; reason: string } & (
  { skill: Exclude<TableSkill, 'paired_outcomes'> } | { plan: Plan } | { workflow: WorkflowPlan }
)

export function privateColumn(name: string) {
  return (
    identifier(name) ||
    /^(?:record|participant|subject|sample|patient|study|person|donor|case|row)(?:id|number|key|code)?$/i.test(
      name.replace(/[ _-]/g, ''),
    )
  )
}

const keyName = (name: string) =>
  /^(?:id|(?:participant|subject|patient|person|donor)(?:id|key|number)?)$/i.test(
    name.replace(/[ _-]/g, ''),
  )
const groupName = (name: string) =>
  /^(?:group|arm|treatment|treatment group|study arm|site|cohort|condition|sex|subtype|exposure group)$/i.test(
    name.replaceAll('_', ' '),
  )
const design = (name: string) =>
  /^(?:index|row|visit|year|day|month|date|status|event|death|batch|zip|zip code|timepoint|visit number)$/i.test(
    name.replaceAll('_', ' '),
  )

// Use structure and coverage only. Never select variables by effect size or significance.
export function inspectTable(
  table: Dataset,
  primary?: number,
  secondary?: number,
  cols = profile(table, 'common'),
) {
  const n = table.rows.length
  const missing = cols.reduce((sum, c) => sum + c.missing, 0)
  const warnings: string[] = []
  const keys = cols.filter((c) => keyName(c.name))
  const repeated = keys.find((c) => c.distinct + c.missing < n)
  const numeric = cols.filter((c) => columnKind(c) === 'number')
  const candidates = numeric.filter(
    (c) => !privateColumn(c.name) && !groupName(c.name) && !design(c.name) && c.distinct >= 3,
  )
  const groups = cols.filter(
    (c) =>
      !privateColumn(c.name) &&
      !design(c.name) &&
      !groupProblem(c.distinct) &&
      c.distinct < n - c.missing &&
      (groupName(c.name) || (c.invalid === n - c.missing && !c.leadingZero)),
  )
  const options: Advice[] = []
  const focusable: { index: number; name: string; missing: number }[] = []
  const info = { missing, warnings, options, focusable }
  if (repeated)
    warnings.push(
      'Repeated values in ' +
        repeated.name +
        '. Check the unit of observation before treating rows as independent.',
    )
  if (keys.some((c) => c.missing))
    warnings.push('Some ID values are missing. Verify which rows belong to the same participant.')
  const km = initialSurvival(table).columns
  if (km.time >= 0 && km.status >= 0) {
    if (km.id < 0) warnings.push('Survival analysis requires a unique participant ID column.')
    else if (cols[km.status].distinct > 3)
      warnings.push(
        'More than three status codes. Check for competing events before choosing a survival method.',
      )
    else if (
      !repeated &&
      cols[km.id].distinct === n &&
      !cols[km.id].missing &&
      !cols[km.status].missing &&
      !cols[km.time].missing &&
      table.rows.every((r) => Number(r[km.time]) >= 0) &&
      table.rows.some((r) => Number(r[km.time]) > 0) &&
      cols[km.status].distinct &&
      numeric.some((c) => c.index === km.time)
    ) {
      options.push({
        title:
          cols[km.status].distinct === 3 ? 'Review competing events' : 'Review survival analysis',
        skill: 'kaplan_meier',
        reason:
          cols[km.status].distinct === 3
            ? 'Three status codes found. Verify that they describe a target event, a competing event and censoring.'
            : 'Elapsed time and event status are available. Confirm the time origin, units and censoring codes before estimating Kaplan–Meier curves.',
      })
    } else if (!warnings.length)
      warnings.push(
        'Check for unique IDs, nonnegative follow-up times and a status code on every row.',
      )
    return info
  }
  const gwas = suggestColumns(table)
  if (gwas.chr >= 0 && gwas.bp >= 0 && gwas.p >= 0) {
    options.push({
      title: 'Review variant associations',
      skill: 'association',
      reason:
        'Chromosome, position and p-value columns can support Manhattan and Q–Q plots. Confirm the genome build and whether this is a regional extract.',
    })
    return info
  }
  const study = initialPlan(table).columns
  if ([study.study, study.estimate, study.lower, study.upper].every((i) => i >= 0)) {
    options.push({
      title: 'Review a forest plot',
      skill: 'forest_plot',
      reason:
        'Study estimates have interval bounds. Check effect scales, confidence levels and source populations before comparing studies.',
    })
    return info
  }
  const de = initialExpression(table)
  if (de.gene >= 0 && de.effect >= 0) {
    if (de.p < 0)
      warnings.push('A volcano plot requires raw p-values. Do not substitute adjusted values.')
    else
      options.push({
        title: 'Review a volcano plot',
        skill: 'differential_expression',
        reason:
          'Gene identifiers, log fold changes and p-values are present. Confirm the contrast, log₂ scale and complete test family before adjustment.',
      })
    return info
  }
  const proteins = cols.find((c) =>
    /^(?:protein(?:s|id|ids|accession)?|uniprot(?:id)?)$/i.test(c.name.replace(/[ _-]/g, '')),
  )
  const genes = de.gene >= 0 && /gene|ensembl|symbol/i.test(cols[de.gene].name)
  if (proteins || genes) {
    const samples = numeric.filter((c) => c.index !== (proteins?.index ?? de.gene))
    if (samples.length < (proteins ? 4 : 6) || de.p >= 0) {
      warnings.push(
        'Check whether columns are sample measurements or imported test results before choosing an analysis.',
      )
    } else {
      options.push({
        title: proteins ? 'Review protein abundance' : 'Review differential expression',
        skill: proteins ? 'proteomics' : 'differential_expression',
        reason:
          'Possible sample matrix. Confirm normalized log₂ measurements and independent biological samples in two groups. Raw counts and technical replicates need different preparation.',
      })
    }
    return info
  }
  if (repeated || keys.some((c) => c.missing)) return info
  const plan = (operation: Plan['operation'], x: number, y?: number): Plan => ({
    operation,
    x: id(x),
    y: y === undefined ? null : id(y),
    missing: 'common',
    unit: '',
    yUnit: '',
  })
  // For wider tables, ask which measurement matters before picking a comparison.
  let measures = candidates
  if (candidates.length > 2) {
    focusable.push(...candidates.map(({ index, name, missing }) => ({ index, name, missing })))
    const first = candidates.find((c) => c.index === primary)
    if (!first) return info
    const second = candidates.find((c) => c.index === secondary && c !== first)
    measures = second ? [first, second] : [first]
  }
  const [a, b] = measures
  if (measures.length === 2) {
    const [x, y] = baselineLabel(b.name) && !baselineLabel(a.name) ? [b, a] : [a, b]
    const pairs = table.rows.filter(
      (r) => !isMissing(r[x.index], 'common') && !isMissing(r[y.index], 'common'),
    )
    const variable = [x, y].every((c) => new Set(pairs.map((r) => Number(r[c.index]))).size >= 2)
    const visits =
      baselineLabel(x.name) &&
      /\b(?:follow[ -]?up|post|week|month|day|visit)\b/i.test(y.name.replaceAll('_', ' '))
    if (visits && y.missing && x.missing < n && pairs.length && pairs.length < n - x.missing)
      options.push({
        title: 'Check missing follow-up',
        plan: plan('followup', x.index, y.index),
        reason:
          y.missing +
          ' rows lack ' +
          y.name +
          '. Compare ' +
          x.name +
          ' by follow-up availability. Check that each row represents one participant.',
      })
    if (pairs.length >= 3 && variable) {
      options.push({
        title: 'Summarize and plot both measurements',
        reason:
          x.name +
          ' and ' +
          y.name +
          ' have ' +
          pairs.length +
          ' of ' +
          n +
          ' complete pairs. Review distributions, then Pearson and Spearman correlations. ' +
          (visits ? 'Correlation does not measure change.' : 'Check independence and outliers.'),
        workflow: {
          steps: [
            plan('summary', x.index),
            plan('summary', y.index),
            plan('scatter', x.index, y.index),
          ],
          focus: 2,
        },
      })
    } else
      warnings.push(
        'Too few complete pairs or no variation within complete pairs. Inspect the measurements separately.',
      )
  }
  if (measures.length === 1 && groups.length === 1) {
    const group = groups[0]
    options.push({
      title: 'Compare ' + a.name + ' by ' + group.name,
      plan: plan('groups', a.index, group.index),
      reason:
        group.distinct +
        ' groups detected. Review distributions, missing counts and available comparison methods.',
    })
  }
  if (measures.length === 1)
    options.push({
      title: 'Summarize ' + a.name,
      plan: plan('summary', a.index),
      reason:
        n - a.missing + ' of ' + n + ' rows have measurements. Check units and the distribution.',
    })
  if (!options.length && groups.length === 1)
    options.push({
      title: 'Count categories in ' + groups[0].name,
      plan: plan('counts', groups[0].index),
      reason: 'Review group sizes and missing labels before comparing outcomes.',
    })
  return info
}

export function asksForGuidance(question: string) {
  return /^(?:(?:could|can|would) you )?(?:please )?(?:(?:analy[sz]e|explore|inspect|review|make sense of|look at) (?:this|my|our|the)(?: (?:uploaded |attached )?(?:data|dataset|table|file|csv|tsv))?|what (?:can|could|should) (?:i|we|you) (?:do|learn|analy[sz]e|explore) (?:with|from|in) (?:this|my|our|the)(?: (?:data|dataset|table|file|csv|tsv))?|(?:suggest|recommend) (?:an? )?(?:analysis|method|workflow))[.?!]*$/i.test(
    question.trim(),
  )
}

// Offer a reversible change only when it resolves the validation error.
// Never coerce an unrecognized value, change the method or run the calculation.
export function missingRepair(table: Dataset, plan: Plan, common = profile(table, 'common')) {
  if (plan.missing !== 'blank' || checkPlan(table, { ...plan, missing: 'common' }, common)) return
  const indices = [index(plan.x), ...(plan.y ? [index(plan.y)] : [])]
  const markers = new Set<string>()
  let count = 0
  for (const row of table.rows) {
    for (const i of indices) {
      if (row[i] && isMissing(row[i], 'common')) {
        markers.add(row[i].toUpperCase())
        count++
      }
    }
  }
  if (!count) return
  return (
    'Treat ' +
    [...markers].join(', ') +
    ' as missing (' +
    count +
    (count === 1 ? ' cell)' : ' cells)')
  )
}

// Clarify the missing field using shared words (e.g. baseline vs follow-up
// activity). Keep the full selectors available for corrections and synonyms.
export function clarificationChoices(fields: Field[], plan: Plan, question: string) {
  if (plan.operation !== 'scatter' || !plan.x || plan.y) return []
  const candidates = fields.filter(
    (f) =>
      f.kind === 'number' &&
      f.id !== plan.x &&
      !privateColumn(f.label) &&
      !design(f.label) &&
      !groupName(f.label),
  )
  const tokens = (s: string) =>
    s
      .toLowerCase()
      .split(/[^\p{L}\p{N}]+/u)
      .filter((w) => w.length >= 3)
  const asked = new Set(tokens(question))
  const related = candidates.filter((f) => tokens(f.label).some((w) => asked.has(w)))
  const options = related.length ? related : candidates
  return options.length <= 5 ? options : []
}
