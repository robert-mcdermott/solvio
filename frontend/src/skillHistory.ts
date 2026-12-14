import { makeRecord } from './chatReplay.ts'
import { id, index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { direction, type ExpressionReport, type Filters, type Plan } from './expression.ts'
import { kmKeys, type SurvivalReport, type SurvivalPlan } from './survival.ts'
import {
  validateMapping,
  type Mapping,
  type SavedWorkflow,
  type WorkflowRecord,
} from './workflowHistory.ts'

type Common = { input: string; output: string; synthetic: boolean; rows: number; labels: Mapping }
export type ExpressionRecord = Common & {
  schemaVersion: 'solvio.expression-workflow.v1'
  plan: Plan
  filters: Filters
  tested: number
  skipped: number
  higher: number
  lower: number
}
export type SurvivalRecord = Common & {
  schemaVersion: 'solvio.survival-workflow.v1'
  plan: SurvivalPlan
  cohorts: { name: string; n: number; events: number; median: number | null }[]
  logRankP: number | null
  coxP: number | null
  ratios: { hr: number; lower: number; upper: number }[]
}
export type SkillRecord = ExpressionRecord | SurvivalRecord
export type ProjectRecord = WorkflowRecord | SkillRecord
export type ReusedSkill =
  | { kind: 'expression'; base: SavedWorkflow<ExpressionRecord>; plan: Plan }
  | { kind: 'survival'; base: SavedWorkflow<SurvivalRecord>; plan: SurvivalPlan }

export function workflowTitle(record: ProjectRecord) {
  if ('tested' in record) return 'Differential expression'
  if ('cohorts' in record) return 'Kaplan–Meier survival'
  return 'Table workflow'
}

function metadata(table: Dataset, fields: number[]) {
  if (!table.sha256) throw Error('Use HTTPS or localhost to save workflow settings.')
  return {
    input: table.sha256,
    rows: table.rows.length,
    labels: Object.fromEntries(fields.filter((i) => i >= 0).map((i) => [id(i), table.columns[i]])),
  }
}

// Ignore stale assignments left after switching between imported results and matrix mode.
// Individual sample headers, measurements and gene names never enter the saved object.
export async function expressionRecord(
  table: Dataset,
  report: ExpressionReport,
  filters: Filters,
): Promise<ExpressionRecord> {
  const p = report.plan
  const plan =
    p.method === 'import' ? { ...p, reference: [], comparison: [] } : { ...p, p: -1, effect: -1 }
  const common = metadata(table, [plan.gene, plan.effect, plan.p])
  const { output } = await makeRecord({
    input: common.input,
    settings: { kind: 'expression', plan, filters, selected: 0 },
    report: { ...report, plan },
  })
  let higher = 0,
    lower = 0
  for (const gene of report.genes) {
    const change = direction(gene, filters)
    if (change === 'Higher') higher++
    if (change === 'Lower') lower++
  }
  return {
    ...common,
    schemaVersion: 'solvio.expression-workflow.v1',
    plan,
    filters,
    output,
    synthetic: report.synthetic,
    tested: report.genes.length,
    skipped: report.skipped.length,
    higher,
    lower,
  }
}

export async function survivalRecord(
  table: Dataset,
  report: SurvivalReport,
): Promise<SurvivalRecord> {
  // Normalize the optional comparison for round trips through JSON and the server schema.
  const plan = { ...report.plan, comparison: report.plan.comparison ?? undefined }
  const common = metadata(table, [
    ...Object.values(plan.columns),
    ...(plan.comparison?.covariates ?? []),
  ])
  const { output } = await makeRecord({
    input: common.input,
    settings: { kind: 'survival', plan, time: null },
    report: { ...report, plan },
  })
  return {
    ...common,
    schemaVersion: 'solvio.survival-workflow.v1',
    plan,
    output,
    synthetic: report.synthetic,
    cohorts: report.curves.map(({ name, n, events, median }) => ({ name, n, events, median })),
    logRankP: report.inference?.logRank?.result?.p ?? null,
    ratios:
      report.inference?.cox?.result?.coefficients.map(({ hr, lower, upper }) => ({
        hr,
        lower,
        upper,
      })) ?? [],
    coxP: report.inference?.cox?.result?.likelihoodRatio.p ?? null,
  }
}

export function remapSkill(
  saved: SavedWorkflow<SkillRecord>,
  table: Dataset,
  bindings: Mapping,
): ReusedSkill {
  const { snapshot } = saved
  validateMapping(snapshot, table, bindings)
  const col = (i: number) => (i < 0 ? -1 : index(bindings[id(i)]))
  if ('tested' in snapshot) {
    const p = snapshot.plan
    const same = table.sha256 === snapshot.input
    return {
      kind: 'expression',
      base: { ...saved, snapshot },
      plan: {
        ...p,
        gene: col(p.gene),
        effect: col(p.effect),
        p: col(p.p),
        reference: same ? p.reference : [],
        comparison: same ? p.comparison : [],
      },
    }
  }
  const { columns, comparison } = snapshot.plan
  return {
    kind: 'survival',
    base: { ...saved, snapshot },
    plan: {
      ...snapshot.plan,
      columns: Object.fromEntries(
        kmKeys.map((k) => [k, col(columns[k])]),
      ) as SurvivalPlan['columns'],
      comparison: comparison
        ? { ...comparison, covariates: comparison.covariates.map(col) }
        : undefined,
    },
  }
}

export async function verifySkill(previous: SkillRecord, current: SkillRecord) {
  if (previous.schemaVersion !== current.schemaVersion) throw Error('Check the workflow type.')
  if (previous.input !== current.input) {
    if ('cohorts' in previous && previous.plan.comparison && 'cohorts' in current) {
      const names = (r: SurvivalRecord) => JSON.stringify(r.cohorts.map((c) => c.name).sort())
      if (names(previous) !== names(current))
        throw Error('Cohorts changed. Start a separate workflow for this comparison.')
    }
    return false
  }
  const digest = (s: SkillRecord) =>
    makeRecord({
      input: s.input,
      settings:
        'tested' in s
          ? { kind: 'expression', plan: s.plan, filters: s.filters, selected: 0 }
          : {
              kind: 'survival',
              plan: { ...s.plan, comparison: s.plan.comparison ?? undefined },
              time: null,
            },
      report: { ...s, plan: undefined },
    })
  if ((await digest(previous)).output !== (await digest(current)).output)
    throw Error(
      'The same input produced different results. Check the saved workflow and software version.',
    )
  return true
}

export function skillMeasures(s: SkillRecord) {
  const rows = new Map<string, string | number>()
  if ('tested' in s) {
    if (s.plan.method !== 'import') {
      rows.set('Reference samples', s.plan.reference.length)
      rows.set('Comparison samples', s.plan.comparison.length)
    }
    rows.set('Genes tested', s.tested)
    rows.set('Skipped', s.skipped)
    rows.set('Higher', s.higher)
    rows.set('Lower', s.lower)
  } else {
    for (const c of s.cohorts) {
      const prefix = JSON.stringify(c.name) + ' · '
      rows.set(prefix + 'participants', c.n)
      rows.set(prefix + 'events', c.events)
      rows.set(prefix + 'censored', c.n - c.events)
      rows.set(prefix + 'median (' + s.plan.unit + ')', c.median ?? 'Not reached')
    }
    if (s.plan.comparison?.logRank) rows.set('Global log-rank p', s.logRankP ?? 'Unavailable')
    const spec = s.plan.comparison
    if (spec?.cox) {
      // Match contrasts by cohort label even when input row order changes.
      // Show renamed covariates separately so a mapping cannot imply equivalent units.
      const terms = [
        ...s.cohorts
          .filter((c) => s.cohorts.length > 1 && c.name !== spec.reference)
          .map((c) => JSON.stringify(c.name) + ' vs ' + JSON.stringify(spec.reference)),
        ...spec.covariates.map((i) => JSON.stringify(s.labels[id(i)]) + ' per unit'),
      ]
      terms.forEach((term, i) => {
        const ratio = s.ratios[i]
        const fmt = (v: number) => String(+v.toPrecision(4))
        rows.set(
          'HR (95% CI) · ' + term,
          ratio
            ? fmt(ratio.hr) + ' (' + fmt(ratio.lower) + '–' + fmt(ratio.upper) + ')'
            : 'Unavailable',
        )
      })
      rows.set('Cox likelihood ratio p', s.coxP ?? 'Unavailable')
    }
  }
  return rows
}
