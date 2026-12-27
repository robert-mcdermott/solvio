import { outcomeNotes } from './outcomeWorkflow.ts'
import { coverageNote } from './requestMatch.ts'
import { workflowFields, type Alias } from './workflowColumns.ts'
import {adjustedCohorts,type AdjustedPlan} from './adjustedCohorts.ts'
import { compareWorkflows, type ComparisonPlan } from './workflowComparison.ts'
import { factorStudy, type FactorPlan } from './factorStudy.ts'
import { validateSurvival, type SurvivalValidationPlan } from './survivalValidation.ts'
import { runMixed, type MixedPlan } from './mixed.ts'
import type { InquiryPlan } from './exploratoryGoal.ts'
import { investigateTable } from './exploratoryStudy.ts'
import { runRegression } from './regression.ts'
import type { RegressionPlan } from './regressionPlan.ts'
import { runStudy, type StudyMethod } from './studyAnalysis.ts'
import { expressionPathways, installedPathways } from './expressionPathways.ts'
import { cohortReview, cohortSummary, isCohortExample, type CohortPlan } from './cohort.ts'
import type { Diagnostic } from './adaptiveAnalysis.ts'
import { sensitivity, sensitivityNote } from './workflowSensitivity.ts'
import { runWorkflow, workflowSummary, workflowFigure, type WorkflowPlan } from './tableWorkflow.ts'
import { readDataset, type Dataset } from './dataset.ts'
import { calculate, checkPlan, type Plan as TablePlan } from './dataPlans.ts'
import {
  analyzeExpression,
  validFilters,
  type Filters,
  type Plan as ExpressionPlan,
} from './expression.ts'
import { included, isStudyExample, reportFor, reviewStudies, type ForestPlan } from './forest.ts'
import { runSurvival } from './survivalRunner.ts'
import { survivalReport, type SurvivalPlan } from './survival.ts'
import {
  expressionSummary,
  tableSummary,
  isSample,
  forestSummary,
  survivalSummary,
  type Snapshot,
} from './resultSummary.ts'
import {
  forestData,
  volcanoData,
  tableFigure,
  survivalData,
  type ChatFigure,
} from './chatFigures.ts'

export type Settings =
  | { kind: 'adjustedCohorts'; plan: AdjustedPlan }
  | { kind: 'workflowComparison'; plan: ComparisonPlan; aliases?: Alias[] }
  | { kind: 'factors'; plan: FactorPlan }
  | { kind: 'survivalValidation'; plan: SurvivalValidationPlan }
  | { kind: 'mixed'; plan: MixedPlan }
  | { kind: 'exploratory'; plan: InquiryPlan }
  | { kind: 'regression'; plan: RegressionPlan }
  | { kind: 'cohort'; plan: CohortPlan }
  | { kind: 'workflow'; plan: WorkflowPlan; screen?: 'coverage-v1'; aliases?: Alias[]; checks?: Diagnostic[]; rowCoverage?: boolean; sharedRows?: boolean }
  | { kind: 'table'; plan: TablePlan; method?: StudyMethod }
  | { kind: 'expression'; plan: ExpressionPlan; filters: Filters; selected: number }
  | { kind: 'forest'; plan: ForestPlan; omitted: number[] }
  | { kind: 'survival'; plan: SurvivalPlan; time: number | null }

export type FilePin = { id: string; number: number; format: 'csv' | 'tsv' }
export type AnalysisRecord = {
  planning?: import('./computationalPlan').ComputationTrace
  // Words of the question that the researcher agreed to leave out.
  uncovered?: string[]
  files?: FilePin[]
  template?: { id: string; number: number; sha256: string }
  pythonCheck?: {
    input: string
    output: string
    fileVersion: number
    secondInput?: string
    secondFileVersion?: number
    python: string
    runtime: string
    scriptSha256: string
    resultSha256: string
  }
  version: 'solvio.chat-run.v1'
  input: string
  output: string
  settings: Settings
}
export type RunSource = { input: string | null; settings: Settings; report: unknown }

// JSON fields can return in a different key order on PostgreSQL. Retain input and
// settings exactly. Normalize derived floating-point values for browser math differences.
function canonical(data: unknown, derived = false) {
  return JSON.stringify(data, (_, value) => {
    if (derived && typeof value === 'number' && !Number.isInteger(value))
      return +value.toPrecision(10)
    if (!value || typeof value !== 'object' || Array.isArray(value)) return value
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((k) => [k, value[k]]),
    )
  })
}
export function sameDerived(a: unknown, b: unknown) {
  return canonical(a, true) === canonical(b, true)
}
async function fingerprint(text: string) {
  if (!globalThis.crypto?.subtle) throw Error('Use HTTPS or localhost to create fingerprints.')
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), (n) => n.toString(16).padStart(2, '0')).join('')
}

export function jsonFingerprint(value: unknown) {
  return fingerprint(canonical(value))
}

export async function makeRecord({ input, settings, report }: RunSource): Promise<AnalysisRecord> {
  if (!input || !globalThis.crypto?.subtle)
    throw Error('Use HTTPS or localhost to create fingerprints.')
  const output = await fingerprint(canonical(settings) + '\n' + canonical(report, true))
  return { version: 'solvio.chat-run.v1', input, output, settings }
}

export function recalculate(
  table: Dataset,
  settings: Settings,
  interactive: boolean,
  fitted?: ReturnType<typeof survivalReport>,
  validation?: Dataset,
  test?: Dataset,
) {
  const kind = settings.kind
  switch (kind) {
    case 'adjustedCohorts':
      return {kind,plan:settings.plan,...adjustedCohorts(table,settings.plan,validation,test)}
    case 'workflowComparison':
      return { kind, plan: settings.plan, ...compareWorkflows(table, settings.plan, validation, settings.aliases) }
    case 'factors':
      return { kind, plan:settings.plan, ...factorStudy(table, settings.plan, validation, test) }
    case 'survivalValidation':
      return { kind, plan: settings.plan, ...validateSurvival(table, settings.plan, validation) }
    case 'mixed':
      return {kind, plan:settings.plan, ...runMixed(table,settings.plan,validation)}
    case 'exploratory': {
      const result = investigateTable(table, settings.plan)
      return { kind, plan: settings.plan, ...result, figure: interactive ? result.figure : undefined }
    }
    case 'regression': {
      const { report, snapshot, figure } = runRegression(table, settings.plan, validation, test)
      return {
        kind,
        plan: settings.plan,
        report,
        snapshot,
        figure: interactive ? figure : undefined,
      }
    }
    case 'cohort': {
      const report = cohortReview(table, settings.plan)
      return {
        kind,
        plan: settings.plan,
        report,
        snapshot: cohortSummary(report, isCohortExample(table)),
        figure: interactive ? report : undefined,
      }
    }
    case 'expression': {
      const { filters, selected } = settings
      if (!validFilters(filters)) throw Error('Invalid display cutoffs.')
      const report = analyzeExpression(table, settings.plan)
      const gene = report.genes[selected]
      if (!gene) throw Error('The original gene is missing.')
      const snapshot = expressionSummary(report, filters, gene)
      const figure = interactive ? volcanoData(report, filters, gene) : undefined
      return { kind, report, filters, selected, snapshot, figure }
    }
    case 'forest': {
      const report = reportFor(
        reviewStudies(table, settings.plan, isStudyExample(table)),
        settings.omitted,
      )
      if (!included(report).length) throw Error('No studies included.')
      return {
        kind,
        report,
        snapshot: forestSummary(report),
        figure: interactive ? forestData(report) : undefined,
      }
    }
    case 'survival': {
      const report = fitted ?? survivalReport(table, settings.plan)
      const time = settings.time ?? undefined
      if (time === undefined && !report.inference) throw Error('Missing comparison settings.')
      return {
        kind,
        report,
        time,
        snapshot: survivalSummary(report, time),
        figure: interactive && time !== undefined ? survivalData(report, time) : undefined,
      }
    }
    case 'workflow': {
      const plan = settings.plan
      if (settings.aliases) workflowFields(table, plan, settings.aliases, 'A')
      const results = runWorkflow(table, plan)
      const shared = settings.sharedRows ? sensitivity(table, results) : null
      const snapshot = workflowSummary(
        table, results, plan.focus, settings.checks, settings.rowCoverage, settings.sharedRows,
      )
      if (settings.screen) {
        snapshot.text = outcomeNotes(table, plan, results) + '\n\n' + snapshot.text
        if (snapshot.text.length > 4000) throw Error('Use shorter measurement and group labels for this investigation.')
      }
      const note = sensitivityNote(results, shared, 4000 - snapshot.text.length - 2)
      if (note) snapshot.text += '\n\n' + note
      return {
        kind,
        plan,
        results,
        report: results.map((r, i) => shared
          ? { ...r.report, shared: { rows: shared.rows, estimate: shared.estimates[i] } }
          : r.report),
        checks: settings.checks,
        snapshot,
        figure: interactive ? workflowFigure(results, plan.focus) : undefined,
      }
    }
    case 'table': {
      if (settings.method) {
        const study = runStudy(table, settings.plan, settings.method)
        return {
          kind,
          plan: settings.plan,
          method: settings.method,
          ...study,
          figure: interactive ? tableFigure(study.result, 'effect' in study.report ? study.report.effect : null) : undefined,
        }
      }
      const issue = checkPlan(table, settings.plan)
      if (issue) throw Error(issue)
      const result = calculate(table, settings.plan)
      return {
        kind,
        plan: settings.plan,
        method: undefined,
        result,
        report: result.report,
        snapshot: tableSummary(result, isSample(table)),
        figure: interactive ? tableFigure(result) : undefined,
      }
    }
  }
}
export type Recalculated = ReturnType<typeof recalculate>
export type ReopenedRun = { source: string; table: Dataset; calculation: Recalculated }

export async function matchInput(file: File, run: AnalysisRecord) {
  if (run.version !== 'solvio.chat-run.v1') throw Error('Unsupported run version.')
  const input = await readDataset(file, run.settings.kind === 'expression' || run.settings.kind === 'survival' || run.settings.kind === 'workflow')
  if (!input.sha256 || input.sha256 !== run.input)
    throw Error('File fingerprint differs or is unavailable. Choose the unchanged original file.')
  return input
}

export async function addPathways(result: Recalculated, digest?: string) {
  if (result.kind !== 'expression' || !result.figure) throw Error('Choose a volcano plot.')
  const { library, sets } = await installedPathways()
  if (digest && digest !== library.sha256)
    throw Error('The installed pathway library changed. Start a new analysis to use this version.')
  const { report, filters, selected } = result
  const pathways = expressionPathways(report, filters, library, sets)
  result.figure = volcanoData(report, filters, report.genes[selected], pathways.summary)
  return pathways
}

export async function reproduce(table: Dataset, saved: Snapshot, validation?: Dataset, test?: Dataset): Promise<Recalculated> {
  return (await replayCalculation(table, saved, validation, test)).rebuilt
}

export async function replayCalculation(
  table: Dataset,
  saved: Pick<Snapshot, 'run' | 'figure' | 'chart' | 'text'>,
  validation?: Dataset,
  test?: Dataset,
) {
  const run = saved.run
  if (!run || run.version !== 'solvio.chat-run.v1' || table.sha256 !== run.input)
    throw Error('Check the run version and original file.')
  const fitted =
    run.settings.kind === 'survival' ? await runSurvival(table, run.settings.plan) : undefined
  const rebuilt = recalculate(table, run.settings, !!saved.figure, fitted, validation, test)
  // Earlier saved curves include risk sets but no structured hazard summaries.
  if (saved.figure?.kind === 'survival' && !saved.figure.hazards && rebuilt.figure?.kind === 'survival')
    delete rebuilt.figure.hazards
  // Older Welch charts contained box summaries alone.
  if(saved.figure?.kind==='grouped' && !saved.figure.welch && rebuilt.figure?.kind==='grouped')delete rebuilt.figure.welch
  const pathways =
    saved.figure?.kind === 'volcano' && saved.figure.pathways
      ? await addPathways(rebuilt, saved.figure.pathways.library.sha256)
      : undefined
  const check = await makeRecord({
    input: table.sha256,
    settings: run.settings,
    report: rebuilt.report,
  })
  // Earlier reviewed Welch runs recorded the independent-rows checkbox in
  // prose. Keep their numeric, chart, method and figure verification intact.
  const recorded = run.settings.kind === 'table' && run.settings.method === 'welch'
    ? { ...saved, text: saved.text.replace(
        'Independent observations confirmed by the researcher. Separate sample variances',
        'This test assumes independent observations. Check the sampling unit. Separate sample variances',
      ) }
    : saved
  const values = (s: Pick<Snapshot, 'chart' | 'text'>, figure?: ChatFigure) =>
    canonical({ chart: s.chart, text: s.text, figure }, true)
  if (
    check.output !== run.output ||
    values(
      { ...rebuilt.snapshot, text: coverageNote(run.uncovered) + rebuilt.snapshot.text },
      rebuilt.figure,
    ) !== values(recorded, saved.figure)
  )
    throw Error(
      'The calculation differs from the saved result. Check the settings and Solvio version. The original is unchanged.',
    )
  return { rebuilt, pathways }
}

export function changes(before: Settings, after: Settings) {
  if (before.kind === 'table' && after.kind === 'workflow' && after.checks?.length)
    return [
      'Added ' +
        after.checks.length +
        ' diagnostic ' +
        (after.checks.length === 1 ? 'check' : 'checks'),
    ]
  if (before.kind !== after.kind) return ['Analysis type']
  if (before.kind === 'workflow' && after.kind === 'workflow') {
    const { steps, focus } = before.plan
    const next = after.plan
    const differences =
      focus !== next.focus ? ['Chart step ' + (focus + 1) + ' → ' + (next.focus + 1)] : []
    if (steps.length !== next.steps.length)
      differences.push('Steps ' + steps.length + ' → ' + next.steps.length)
    steps.forEach((plan, i) => {
      if (next.steps[i])
        for (const field of changes(
          { kind: 'table', plan },
          { kind: 'table', plan: next.steps[i] },
        ))
          differences.push('Step ' + (i + 1) + ' · ' + field)
    })
    return differences
  }
  const fields = (s: Settings) => {
    const { plan, kind, ...rest } = s
    if (s.kind === 'expression')
      return {
        ...plan,
        'Adjusted p cutoff': s.filters.alpha,
        '|log₂ FC| cutoff': s.filters.minimum,
        'Selected gene index': s.selected,
      } as Record<string, unknown>
    return { ...plan, ...rest } as Record<string, unknown>
  }
  const a = fields(before),
    b = fields(after)
  const labels: Record<string, string> = {
    delta: 'Missing final outcome shift',
    time: 'Follow-up time',
    omitted: 'Excluded study rows',
    x: 'First column',
    y: 'Second column',
    missing: 'Missing value rule',
    columns: 'Column mapping',
    comparison: 'Comparison',
    method: 'Method',
    adjust: 'Adjustment variables',
    patterns: 'Exploratory checks',
    refine: 'Joint validation',
    external: 'Second cohort',
    transport: 'Third cohort',
    pool: 'Pool estimates after multiple imputation',
    predictive:'Ridge and multiple imputation',
    strategies: 'Compare alternative models and missing predictor strategies',
    exposure: 'Primary predictor',
    correction: 'Correction',
  }
  const display = (v: unknown) =>
    v == null || v === '' ? 'none' : Array.isArray(v) ? v.join(', ') || 'none' : String(v)
  return Array.from(new Set([...Object.keys(a), ...Object.keys(b)]))
    .filter((k) => canonical(a[k]) !== canonical(b[k]))
    .map((k) => {
      const label = labels[k] ?? k
      const values = [a[k], b[k]]
      if (values.some((v) => v && typeof v === 'object' && !Array.isArray(v))) return label
      const valueChange = values.map(display).join(' → ')
      return valueChange.length > 96 ? label : label + ' ' + valueChange
    })
}
