import { endpointLabel } from './EndpointReport'
import { StreamReport, type StreamInfo } from './StreamReport'
import { SingleModelReport } from './SingleModelReport'
import { singleReferences } from './adjustedCohorts'
import { regressionInput, type RegressionPlan } from './regressionPlan'
import type { Dataset } from './dataset'
import { useEffect, useRef, useState } from 'react'
import { api, download, request, type Lab } from './api'
import { ModelInvestigation, Predictions, type Forecast, type Finding } from './ModelTrialReport'
import { trialLabel } from './modelTrials'
import { tests, type ModelChoice, type Trial, type Experiment } from './experiment'
import {
  ExperimentFigure,
  ComputationReport,
  FollowupProgress,
  RankFigure,
  WorkerUsage,
} from './ComputationReport'
import { ProjectSurvival } from './ProjectSurvival'
import { ExplorePlot } from './ExplorePlot'
import { exploreDetail, type ExploreOutput } from './exploration'
import type { Inventory } from './libraryInput'
import type { Pipeline } from './workflowPipeline'

export type Step = {
  cohort?: 'A' | 'B'
  parent?: number
  follow?: 'ranks' | 'lower' | 'upper' | Experiment
  experiment?: boolean
  round?: number
  test?: string
  range?: number[]
  sha256: string
  labels: string[]
  levels: string[]
  coding?: string[][]
  horizon?: number | null
  survival?: { unit: string; origin: string; endpoint: string; event: string; censored: string }
  selection: {
    robust?: boolean
    script: string
    reference?: number[][]
    transforms?: string[]
    method: 'groups' | 'curve' | 'adjusted' | 'survival'
    included: number
    excluded: number
  }
}
type Info = {
  name: string
  version: number
  plan: {
    execution?: import('./libraryWorkflow').Execution
    source_bytes?: number
    experiment?: ModelChoice & { model: string; provider: string; sha256: string }
    trial?: Trial
    iteration?: { limit: number; sha256: string }
    rounds?: Trial[]
    stream?: StreamInfo
    storage?: string
    oversized?: string[]
    single?: {
      rule: string
      models: string
      candidates: Record<string, unknown>
      skipped?: Record<string, string>
    }
    sequence?: {
      sha256: string
      candidates: Record<string, (object | null)[]>
      checks: number[][][]
    }
    predictions?: Forecast
    heldout?: string
    validation?: { protocol: Forecast; rule: string; digest: string; findings?: Finding[] }
    adjusted?: boolean
    planner?: { rule: string; sha256: string }
    adaptive?: { rule: string; sha256: string; cutoff: number }
    source: string
    confirmation?: {name:string;number:number;source:string;version:string}
    comparison?: {
      name: string
      number: number
      source: string
      version: string
    }
    steps: Step[]
    worker?: { alias: string; image: string; gpu: boolean; total?: number; delivered?: number }
    cancel_requested?: boolean
    remote_run?: string
    environment: {
      image: string
      r_version: string
      backend?: 'compufab' | 'solvio' | 'stream'
      images?: string[]
      gpu_min_rows?: number | null
      resources?: {
        cpus: number
        memory: string
        time_limit: string
        disk: string
      }
      server?: string
      project?: string
    }
  }
}
export type Run = Info & {
  id: string
  own: boolean
  origin?: string
  author: string
  state: string
  created: string
  updated: string
  note: string
  results: {
    remote_run?: string
    usage?: {
      alias: string
      image: string
      gpu: boolean
      seconds: number
      cpu_seconds: number
      max_process_kib: number
      bytes: number
      compressed: number
    }
    output: ExploreOutput & { checks?: number[]; independent?: number[] }
    finding?: import('./followupFindings').Finding
    decision?: {
      status: 'below' | 'refit' | 'negligible' | 'insufficient'
      row?: number
      score?: number
      model: string
    }
  }[]
  events: { at: string; step: number; attempt: number; note: string }[]
}
export type LabReview = {
  single?: ReturnType<typeof singleReferences>
  validationInput?: {
    origin: string
    version: string
    references: ReturnType<typeof import('./adjustedCohorts').validationReferences>
  }
  origin: string
  project: string
  thread: string
} & ({ run: Run } | (Info & { approval: string; codes: string[]; alternatives?: unknown }))

export async function reviewStorage(
  project: string,
  thread: string,
  origin: string,
  source: string,
  roles: string[],
  execution: import('./libraryWorkflow').Execution,
  stream?: string[],
): Promise<LabReview> {
  const preview = await api<LabReview>('compute/' + project, 'POST', { origin, execution })
  const { plan } = 'run' in preview ? preview.run : preview
  if (stream) {
    if (
      !plan.stream ||
      plan.source !== source ||
      plan.comparison?.source !== stream[1] ||
      plan.confirmation?.source !== stream[2] ||
      JSON.stringify(plan.stream.roles) !== JSON.stringify(roles)
    )
      throw Error('The streaming plan changed. Check the file versions and columns.')
    return { ...preview, project, thread, origin }
  }
  if (
    !plan.storage ||
    !plan.single ||
    plan.source !== source ||
    (execution === 'remote' && plan.environment.backend !== 'solvio') ||
    (execution === 'local' && plan.environment.backend) ||
    plan.steps[0].labels.length !== roles.length ||
    roles.some((label, i) => label.toLowerCase() !== plan.steps[0].labels[i].toLowerCase())
  )
    throw Error('The saved data, column selection or runner changed. Check the original request.')
  return { ...preview, project, thread, origin }
}

export async function reviewSingle(
  project: string,
  thread: string,
  origin: string,
  table: Dataset,
  settings: RegressionPlan,
  execution: import('./libraryWorkflow').Execution = 'auto',
): Promise<LabReview> {
  const single = singleReferences(table, settings)
  const preview = await api<LabReview>('compute/' + project, 'POST', { origin, execution, single })
  const { plan } = 'run' in preview ? preview.run : preview
  const first = plan.steps[0]
  const { selected } = regressionInput(table, settings)
  if (
    !plan.single ||
    plan.source !== table.sha256 ||
    (plan.execution !== execution && !(execution === 'auto' && 'run' in preview)) ||
    (execution === 'remote' && plan.environment.backend !== 'solvio') ||
    (execution === 'local' && plan.environment.backend) ||
    JSON.stringify(first.labels) !== JSON.stringify(selected.map((c) => c.name)) ||
    JSON.stringify(first.coding) !== JSON.stringify(selected.map((c) => c.levels ?? [])) ||
    JSON.stringify(first.selection.reference) !== JSON.stringify(single.checks.slice(0, 1))
  )
    throw Error(
      'The source, selected model or execution destination changed. Review the analysis again.',
    )
  return { ...preview, project, thread, origin, single }
}

export async function reviewSurvival(
  project: string,
  thread: string,
  origin: string,
  source: string,
): Promise<LabReview> {
  const review = await api<LabReview>('compute/' + project, 'POST', { origin })
  const plan = 'run' in review ? review.run.plan : review.plan
  if (
    plan.source !== source ||
    plan.steps.length !== 1 ||
    plan.steps[0].selection.method !== 'survival'
  )
    throw Error('The project survival plan changed. Review the original file.')
  return { ...review, project, thread, origin }
}

export async function reviewLab(
  project: string,
  thread: string,
  origin: string,
  source: string,
  pipeline: Pipeline,
  second?: string,
  requireAlternatives = false,
  experiment?: ModelChoice,
  execution: import('./libraryWorkflow').Execution = 'auto',
): Promise<LabReview> {
  const alternatives = requireAlternatives ? pipeline.models?.() : undefined
  const preview = await api<LabReview>('compute/' + project, 'POST', {
    origin,
    execution,
    adaptive: true,
    investigate: !pipeline.stages[0].adjusted,
    alternatives,
    experiment,
  })
  const { plan } = 'run' in preview ? preview.run : preview
  if (
    experiment &&
    (!plan.experiment ||
      !!plan.iteration !== !!experiment.iterate ||
      plan.experiment.version !== experiment.version ||
      plan.experiment.reasoning !== experiment.reasoning)
  )
    throw Error(
      'This saved workflow already has a different project run. Start a fresh exploration to request a model-selected experiment.',
    )
  if (alternatives && !plan.sequence)
    throw Error(
      'This result already has a project run. Start a new comparison to investigate competing explanations.',
    )
  if (
    (execution === 'local' && plan.environment.backend) ||
    (execution === 'remote' && plan.environment.backend !== 'solvio')
  )
    throw Error(
      'This check uses a different destination. Start a new workflow for the requested runner.',
    )
  const primary = plan.steps.filter((s) => s.parent === undefined)
  if (
    requireAlternatives &&
    !alternatives &&
    (!plan.planner || !primary.every((s) => s.selection.robust))
  )
    throw Error(
      'This project run lacks alternative checks. Use a new workflow with an updated R-enabled runner. No new run started.',
    )
  if (
    plan.source !== source ||
    plan.comparison?.source !== second ||
    primary.length !== pipeline.stages.length ||
    primary.some(({ labels, selection }, i) => {
      const stage = pipeline.stages[i]
      if (stage.adjusted)
        return (
          selection.method !== 'adjusted' ||
          stage.rows !== selection.included ||
          JSON.stringify(labels) !== JSON.stringify(stage.adjusted.labels) ||
          JSON.stringify(plan.sequence?.checks[i] ?? selection.reference) !==
            JSON.stringify(stage.adjusted.reference)
        )
      return (
        stage.rows !== selection.included ||
        stage.analysis.explore?.method !== selection.method ||
        JSON.stringify(labels) !== JSON.stringify(stage.analysis.explore.names)
      )
    })
  )
    throw Error(
      'The project file and browser analysis disagree. Review the selected columns and rows.',
    )
  return { ...preview, project, thread, origin, alternatives }
}

const active = (run: Run) => ['queued', 'running', 'waiting', 'cancelling'].includes(run.state)
function CopyInput({
  path,
  project,
  run,
  index,
}: {
  path: string
  project: string
  run: Run
  index: number
}) {
  const [reference, setReference] = useState('')
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  async function copy() {
    wait(true)
    fail('')
    try {
      const rows = await api<(number | null)[][]>(path + '/' + run.id + '/inputs/' + index)
      const step = run.plan.steps[index]
      if (
        rows.length !== step.selection.included ||
        rows.some(
          (row) =>
            row.length !== (run.plan.single ? step.labels.length : 2) ||
            !row.every((v, j) => Number.isFinite(v) || (run.plan.single && j >= 2 && v === null)),
        )
      )
        throw Error('The numeric input does not match the selected step.')
      const columns = run.plan.single
        ? step.labels.map((_, i) =>
            i === 0 ? 'outcome' : i === 1 ? 'exposure' : 'adjustment_' + (i - 1),
          )
        : ['measurement', step.selection.method === 'groups' ? 'group_code' : 'predictor']
      const csv = [columns.join(','), ...rows.map((row) => row.join(','))].join('\n') + '\n'
      const form = new FormData()
      const name = 'analysis-' + run.id.slice(0, 12) + '-step-' + (index + 1) + '.csv'
      form.set('project', project)
      form.set('file', new File([csv], name, { type: 'text/csv' }))
      const { files } = await api<Inventory>('files', 'POST', form)
      const saved = files.find((f) => f.project === project && f.name === name)
      if (!saved) throw Error('Check the project library for the saved file.')
      setReference(saved.mention + '#v1')
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return reference ? (
    <p role="status">
      Saved a separate CSV · <code>{reference}</code> ·{' '}
      {run.plan.single
        ? 'Columns in order (binary values use the displayed codes) · ' +
          run.plan.steps[index].labels.join(', ')
        : 'Ask about measurement by ' +
          (run.plan.steps[index].selection.method === 'groups' ? 'group_code' : 'predictor')}
      .
    </p>
  ) : (
    <>
      <button className="link" disabled={busy} onClick={copy}>
        Save step {index + 1} as project CSV
      </button>
      {error && <p role="alert">{error}</p>}
    </>
  )
}

function StepView({
  step,
  output,
  number,
}: {
  step: Step
  output?: ExploreOutput
  number?: number
}) {
  const [selected, select] = useState(0)
  const {
    labels,
    levels,
    selection: { method, included, excluded },
  } = step
  if (method === 'survival') return <ProjectSurvival step={step} output={output} interactive />
  if (method === 'adjusted')
    return (
      <div>
        <strong>
          {labels[0]} by {labels[1]} ·{' '}
          {labels.length > 2
            ? 'adjusted for ' + labels.slice(2).join(', ')
            : 'unadjusted on complete rows'}
        </strong>
        <p>
          {included} observed pairs · {excluded} excluded · {step.selection.reference?.[0][1]}{' '}
          complete rows
        </p>
        {step.coding?.map(
          (levels, i) =>
            levels.length > 0 && (
              <p key={i}>
                {labels[i]} · 0 = {levels[0]}, 1 = {levels[1]}
              </p>
            ),
        )}
        <p>
          {output ? 'R matched' : 'R will check'} ·{' '}
          {step.selection.reference
            ?.map(([term]) =>
              term === 0
                ? step.test === 'crude'
                  ? 'unadjusted model'
                  : 'adjusted model'
                : term === 1
                  ? 'curvature'
                  : term === 6
                    ? 'multiple imputation'
                    : 'interaction with ' + labels[term],
            )
            .join(', ')}
        </p>
      </div>
    )
  if (step.follow === 'ranks')
    return (
      <div>
        <strong>
          Step {number} · Pairwise ordering for step {step.parent! + 1}
        </strong>
        <p>
          {levels[0]} and {levels[1]} · {included} observations ranked together, ties averaged.
        </p>
        {output && <RankFigure output={output} levels={levels} />}
      </div>
    )
  const figure = output && { ...output, kind: 'exploration' as const, method, labels, levels }
  return (
    <div>
      <strong>
        {number && 'Step ' + number + ' · '}
        {step.parent !== undefined &&
          (step.follow
            ? (step.follow === 'lower' ? 'Lower' : 'Upper') + ' range of step '
            : 'Sensitivity check for step ') +
            (step.parent + 1) +
            ' · '}
        {method === 'groups' ? 'Welch comparisons' : 'Linear and quadratic fits'} ·{' '}
        {labels.join(' by ')}
      </strong>
      <p>
        {included} complete rows · {excluded} excluded
        {levels.length > 0 && ' · ' + levels.map((v, i) => i + ' = ' + v).join(', ')}
      </p>
      {figure && (
        <>
          <ExplorePlot figure={figure} index={selected} select={select} />
          <p>{exploreDetail(figure, selected)}</p>
          {method === 'curve' && (
            <p>
              Leave-one-out RMSE · Linear {+figure.metrics[0][6].toPrecision(4)} · Quadratic{' '}
              {+figure.metrics[0][7].toPrecision(4)}. Lower error favors prediction on similar
              observations.
            </p>
          )}
        </>
      )}
    </div>
  )
}

function StepInputs({ run, children }: { run: Run; children: React.ReactNode }) {
  if (!run.plan.sequence && !run.plan.single) return <>{children}</>
  return (
    <details>
      <summary>
        Steps and numeric inputs · {run.results.length} of {run.plan.steps.length} verified
      </summary>
      {children}
    </details>
  )
}

export function LabCompute({
  project,
  lab,
  review,
  clear,
  origins,
}: {
  project: string
  lab: Lab
  review?: LabReview
  clear: () => void
  origins: string[]
}) {
  const [runs, setRuns] = useState<Run[]>([])
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  const [revision, reload] = useState(0)
  const [selected, select] = useState('')
  const anchor = useRef<HTMLDivElement>(null)
  const path = 'compute/' + project
  useEffect(() => {
    let current = true
    let timer: number
    async function refresh() {
      try {
        const { runs } = await api<{ runs: Run[] }>(path)
        if (!current) return
        setRuns(runs)
        if (runs.some(active)) timer = window.setTimeout(refresh, 2500)
      } catch (e) {
        if (current) {
          setRuns([])
          fail((e as Error).message)
        }
      }
    }
    if (!busy) void refresh()
    return () => {
      current = false
      clearTimeout(timer)
    }
  }, [path, revision, busy])
  useEffect(() => {
    if (!review) return
    fail('')
    if ('run' in review) {
      select(review.run.id)
      reload((i) => i + 1)
    }
    anchor.current?.scrollIntoView({ block: 'nearest' })
  }, [review])
  async function perform(action: () => Promise<void>) {
    wait(true)
    fail('')
    try {
      await action()
      reload((i) => i + 1)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const focus = selected || runs.find((r) => r.origin && origins.includes(r.origin))?.id
  const current = runs.find((r) => r.id === focus)
  const draft = review && !('run' in review) && review
  const change = (action: string) =>
    current &&
    perform(async () => {
      await api(path + '/' + current.id, action === 'remove' ? 'DELETE' : 'POST', { action })
      if (action === 'remove') select('')
    })
  if (!runs.length && !review && !error) return null
  return (
    <div
      ref={anchor}
      className="task-plan lab-compute"
      role="region"
      aria-label="Project computations"
    >
      {error && (
        <p role="alert">
          {error}{' '}
          <button
            className="link"
            onClick={() => {
              fail('')
              reload((i) => i + 1)
            }}
          >
            Refresh runs
          </button>
        </p>
      )}
      {draft && (
        <>
          <strong>
            Run in this project · {draft.name} · v{draft.version}
            {draft.plan.comparison &&
              ' and ' + draft.plan.comparison.name + ' · v' + draft.plan.comparison.number}
            {draft.plan.confirmation && ' · Independent test on '+draft.plan.confirmation.name+' · v'+draft.plan.confirmation.number}
          </strong>
          {draft.plan.stream ? (
            <p>
              {draft.plan.stream.kind ? (
                <>
                  {'endpoints' in draft.plan.stream ? <>
                    {draft.plan.stream.endpoints.map((plans,i)=><span key={i}>
                      <br/><strong>{i ? draft.plan.comparison?.name : draft.name}</strong>
                      {plans.map(spec=><span key={spec.family}><br/>{spec.family==='trajectory'?'Random slopes and nonlinear change · '+spec.roles[0]+' over '+spec.roles[1]+' within '+spec.roles[2]+(spec.roles[3]?' by '+spec.roles[3]:'')+(spec.roles.length>4?', adjusted for '+spec.roles.slice(4).join(', '):''):endpointLabel(spec)}</span>)}
                    </span>)}
                    <br/>Check these columns before running.{' '}
                    {draft.plan.stream.endpoints.flat().some(s=>s.family==='binary'||s.family==='cox') && 'Use one row per person for participant outcomes. Code groups and indicators as 0 or 1, with 0 for censoring. '}
                    {draft.plan.stream.endpoints.flat().some(s=>s.family==='mixed'||s.family==='trajectory') && 'Sort visits by numeric participant ID and increasing time. Keep any 0/1 group and baseline covariates fixed per person. '}
                    Each endpoint uses its own complete records.{' '}
                  </> : <>
                  {draft.plan.stream.kind === 'binary' ?
                    'Binary outcome, arm and optional adjustments · ' :
                    draft.plan.stream.kind === 'survival' ?
                    'Follow-up time, event and optional arm · ' :
                    'Repeated outcome, visit time and participant ID · '}
                  <strong>{draft.plan.stream.roles.join(' · ')}</strong>.{' '}
                  {draft.plan.stream.kind === 'longitudinal'
                    ? 'Sort by integer participant ID and increasing time. Compare individual slopes with first-to-last changes.'
                    : draft.plan.stream.kind === 'survival'
                      ? 'Use 1 for events and 0 for right censoring. Arms must be coded 0 and 1. Estimate Kaplan–Meier survival.'
                      : 'Use 0 and 1 for both outcome and arm. Compare risks and odds on complete rows.'}{' '}
                  </>}
                  {draft.plan.stream.kind==='trajectory'||draft.plan.stream.kind==='trajectoryAuto'?<>
                    Solvio will compare linear, quadratic and natural spline trajectories with participant cross-validation. The coordinator will check sensitivity to missing visits using retained participants and multiple imputation of recorded outcomes. Fold summaries in the replay download may identify individuals.{' '}
                    {draft.plan.comparison && 'Confirm independent cohorts with matching units and coding. Models trained on the first file will predict the second. '}
                    {draft.plan.confirmation && <>If error rises, compare a constant offset and a time trend in the second file. Lock one correction before opening <strong>{draft.plan.confirmation.name}</strong>. Use the same headings and confirm separate participants. Require a 5% RMSE reduction and a paired 95% interval favoring improvement. </>}
                  </>:draft.plan.comparison && 'Files are analyzed separately. '}
                  {draft.plan.environment.backend === 'solvio'
                    ? 'Approved Solvio agents receive grouped counts or summary statistics. Small groups may identify individuals.'
                    : 'All stages run on the project coordinator.'}{' '}
                  Project members can view results. Use public, non-sensitive data only.
                </>
              ) : (<>
              Stream {draft.plan.stream.roles[0]} by {draft.plan.stream.roles[1]}
              {draft.plan.stream.roles.length > 2 &&
                ' adjusting for ' + draft.plan.stream.roles.slice(2).join(', ')}
              . The project coordinator will check missing values, correlation, linear slopes and
              possible curvature in batches. Use a continuous outcome and independent records with
              numeric columns.
              {draft.plan.comparison &&
                ' Files are analyzed separately. Confirm comparable units and independent cohorts.'}{' '}
              Project members can view batch summaries and results. No rows go to a model or remote
              agent.
              </>)}
            </p>
          ) : (
            <>
              <p>
                {draft.plan.storage
                  ? 'Solvio read the pinned version from project storage. R will independently check the server’s Python estimates and intervals. If adjustments are missing, eligible checks compare complete and available pairs. This path skips imputation.'
                  : draft.plan.single
                    ? 'R ' +
                      draft.plan.environment.r_version +
                      ' will check estimates and intervals against the browser calculations.'
                    : draft.plan.adjusted
                      ? 'R ' +
                        draft.plan.environment.r_version +
                        ' will check the listed estimates and 95% intervals. For spline predictions and validation, use Reproduce in R in the chat report.'
                      : 'Python and R ' +
                        draft.plan.environment.r_version +
                        ' will check each step.'}{' '}
                Project members can see your account name, results and numeric inputs. This shares
                no chat messages.
              </p>
              {!draft.plan.environment.backend && (
                <p>
                  <strong>Local project container</strong> ·{' '}
                  {draft.plan.execution === 'local'
                    ? 'You requested local verification.'
                    : (draft.plan.source_bytes ?? 0) > 1024 ** 2
                      ? 'No eligible remote slot was available for this input.'
                      : 'Small inputs stay on the project server when its runner is ready.'}{' '}
                  No remote agent receives the data.
                </p>
              )}
              {draft.plan.environment.backend === 'solvio' && (
                <p>
                  <strong>Solvio workers · Public data only</strong> ·{' '}
                  {draft.plan.execution === 'remote'
                    ? 'You requested remote verification.'
                    : draft.plan.steps[0].survival
                      ? 'Survival verification requires a remote worker.'
                      : (draft.plan.source_bytes ?? 0) > 1024 ** 2
                        ? 'These approved inputs exceed 1 MiB.'
                        : 'Local verification was unavailable for this project.'}{' '}
                  The next available approved worker receives compressed numeric rows. The job
                  excludes chat text, file names and column names. Each step can use one CPU and 768
                  MiB for up to two minutes.{' '}
                  {draft.plan.steps[0].survival &&
                    draft.plan.environment.gpu_min_rows &&
                    draft.plan.steps[0].selection.included >= draft.plan.environment.gpu_min_rows &&
                    'Solvio will use an available GPU for event counts or proceed on CPU.'}
                </p>
              )}
              {draft.plan.environment.backend === 'compufab' && (
                <p>
                  <strong>CompuFab · Public data only</strong> · {draft.plan.environment.server} ·
                  project {draft.plan.environment.project}. Each step sends numeric rows, including
                  follow-up analyses. The pool can retain these values in its job records. File
                  names, column labels and chat messages are excluded from the job.
                  {draft.plan.environment.resources && (
                    <>
                      {' '}
                      Each step requests {draft.plan.environment.resources.cpus} CPU,{' '}
                      {draft.plan.environment.resources.memory} memory and{' '}
                      {draft.plan.environment.resources.disk} disk with a{' '}
                      {draft.plan.environment.resources.time_limit} time limit.
                    </>
                  )}
                </p>
              )}
              {draft.plan.steps.some((s) => s.selection.robust) && (
                <p>
                  Solvio will compare the original results with{' '}
                  {draft.plan.steps.some((s) => s.selection.method === 'groups') &&
                    'group medians and trimmed means'}
                  {draft.plan.steps.some((s) => s.selection.method === 'curve') &&
                    (draft.plan.steps.some((s) => s.selection.method === 'groups')
                      ? ' and rank correlations'
                      : 'rank correlations')}
                  .{' '}
                  {draft.plan.steps.some((s) => s.selection.method === 'curve') &&
                    'If the quadratic reduces prediction error by more than 5%, Solvio will also check each side of the predictor median. '}
                  Python and R must agree before interpretation.
                </p>
              )}
              {draft.plan.adaptive && (
                <p>
                  Solvio will check how much one observation can change each result. If the largest
                  deviation reaches {draft.plan.adaptive.cutoff} within-group standard deviations or{' '}
                  {draft.plan.adaptive.cutoff} times the root mean square residual of the better
                  predictive fit, it will repeat that step once without that row when feasible. The
                  original analysis remains primary.
                </p>
              )}
              {draft.plan.validation && (
                <Predictions forecast={draft.plan.validation.protocol} locked />
              )}
              {draft.plan.oversized?.length && (
                <p>
                  Excluded from this plan because the numeric input exceeds 1.8 MB ·{' '}
                  {draft.plan.oversized
                    .map((k) => trialLabel(k, draft.plan.steps[0].labels))
                    .join(', ')}
                </p>
              )}
              {draft.plan.single && (
                <p>
                  <strong>Investigate the adjusted estimate</strong> · At most{' '}
                  {1 + Object.keys(draft.plan.single.candidates).length} steps on this file. Compare
                  adjustment on identical rows. A 20% shift on the fitted scale can trigger
                  individual omissions.{' '}
                  {!!draft.plan.single.candidates.central &&
                    'If adjustment shifts the estimate or curvature is detected, Python also checks sensitivity to excluding the outer 1% of exposures on either side, retaining ties. R verifies each new fit. '}
                  If a curvature or interaction interval excludes the null, check interactions with
                  curvature where estimable. Eligible checks include{' '}
                  {Object.keys(draft.plan.single.candidates)
                    .map((k) => trialLabel(k, draft.plan.steps[0].labels))
                    .join(', ')}
                  . Numeric inputs are saved at each step for recovery. No further model calls.
                </p>
              )}
              {draft.plan.sequence && (
                <p>
                  <strong>Test competing explanations</strong> · One approval covers up to{' '}
                  {Object.values(draft.plan.sequence.candidates).flat().filter(Boolean).length + 2}{' '}
                  R jobs on these two files. Compare adjustment on the same records, missing
                  measurements, interactions and curvature where estimable. A 20% shift can trigger
                  individual omissions. A pointwise interval excluding the null for an added term
                  can trigger a combined fit. Verified results determine the next check without
                  additional model calls.
                </p>
              )}
              {draft.plan.planner && (
                <>
                  <strong>Follow up unexpected findings</strong>
                  <p>
                    After checking the original estimates and any omissions, Solvio can run up to{' '}
                    {draft.plan.steps.reduce(
                      (count, s) => count + (s.selection.method === 'groups' ? 1 : 2),
                      0,
                    )}{' '}
                    additional analyses on these same inputs. No new columns or files will be used.
                  </p>
                  {draft.plan.experiment && (
                    <p>
                      <strong>
                        {draft.plan.iteration
                          ? 'Test competing explanations'
                          : 'Choose an additional experiment'}{' '}
                        · {draft.plan.experiment.model}
                      </strong>{' '}
                      {draft.plan.iteration
                        ? 'Up to ' +
                          draft.plan.iteration.limit +
                          ' rounds. After each verified result the model can stop or select a different check on the original observations. If a direction reverses, it can test the high and low ends separately.'
                        : 'After verification the model can stop or select one check.'}{' '}
                      Each round allows one model request and one R and Python analysis{' '}
                      {draft.plan.comparison ? 'per cohort' : ''}. Only diagnostic flags and
                      eligible checks go to the model. Outcomes can be capped at both tails (10%
                      each, within groups for comparisons).
                      {draft.plan.steps.some((s) => s.selection.method === 'curve') &&
                        ' Trends can be refitted over the central predictor range after trimming 10% at each end, keeping boundary ties.'}
                      {draft.plan.comparison &&
                        draft.plan.steps[0].selection.method === 'curve' &&
                        ' Cohorts can also be compared over their shared predictor range.'}
                    </p>
                  )}
                  <ul>
                    {draft.plan.steps.map((step, i) => (
                      <li key={i}>
                        {step.cohort && 'Cohort ' + step.cohort + ' · '}
                        {step.labels.join(' by ')}.{' '}
                        {step.selection.method === 'groups'
                          ? 'If a mean difference reverses against a median, trimmed mean, omission or other cohort, check how often observations in one group exceed the other. Use pooled ranks for the first conflicting pair in group order, prioritizing conflicts across cohorts. Require five observations per group and three distinct outcomes across the pair.'
                          : 'If the slope reverses against ranks, an omission or another cohort, or the quadratic lowers prediction error by more than 5%, refit both models below and above the median. Ties stay in the lower range. Each range needs 12 observations, five predictor values and three outcome values.'}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {draft.plan.steps.map((step, i) => (
                <div key={i}>
                  {!draft.plan.single && step.cohort && <strong>Cohort {step.cohort}</strong>}
                  <StepView step={step} />
                  <details>
                    <summary>Review Python and R · Step {i + 1}</summary>
                    <pre>{draft.codes[i]}</pre>
                  </details>
                </div>
              ))}
              <p>
                {draft.plan.adjusted
                  ? 'Inputs contain observed outcome and exposure pairs, including missing adjustment values.'
                  : 'Each step uses its own complete rows.'}{' '}
                {draft.plan.environment.backend
                  ? 'The pool waits if a worker disconnects.'
                  : 'The worker can retry interrupted steps twice.'}{' '}
                Use public, non-sensitive data only.
              </p>
            </>
          )}
          <button
            disabled={busy}
            onClick={() =>
              perform(async () => {
                const { run } = draft.validationInput
                  ? await api<{ run: Run }>(path + '/validate', 'POST', {
                      ...draft.validationInput,
                      approval: draft.approval,
                    })
                  : await api<{ run: Run }>(path, 'POST', {
                      origin: draft.origin,
                      approval: draft.approval,
                      execution: draft.plan.execution,
                      alternatives: draft.alternatives,
                      single: draft.single,
                      adaptive: !!draft.plan.adaptive,
                      investigate: !!draft.plan.planner,
                      experiment: draft.plan.experiment && {
                        route: draft.plan.experiment.route,
                        version: draft.plan.experiment.version,
                        reasoning: draft.plan.experiment.reasoning,
                        ...(draft.plan.iteration ? { iterate: true } : {}),
                      },
                    })
                select(run.id)
                setRuns((old) => [run, ...old.filter((r) => r.id !== run.id)])
                clear()
              })
            }
          >
            Approve and run in project
          </button>{' '}
          <button className="link" disabled={busy} onClick={clear}>
            Cancel
          </button>
        </>
      )}
      {!draft && current && (
        <>
          <strong>
            {current.name} · v{current.version} · {current.state}
          </strong>
          <p role="status">
            {current.plan.worker ? (
              <>
                {current.plan.worker.alias} · {current.plan.worker.gpu ? 'GPU' : 'CPU'} ·{' '}
              </>
            ) : (
              current.plan.remote_run && <>CompuFab run {current.plan.remote_run} · </>
            )}
            {current.plan.worker?.total &&
              (current.plan.worker.delivered ?? 0) < current.plan.worker.total && (
                <>
                  Transferring numeric input ·{' '}
                  {Math.floor(
                    ((current.plan.worker.delivered ?? 0) * 100) / current.plan.worker.total,
                  )}
                  % · resumes after interruption ·{' '}
                </>
              )}
            {current.note}{' '}
            {current.plan.steps.length > 0 && (
              <>
                {current.results.length} of {current.plan.steps.length} steps verified.
              </>
            )}
          </p>
          {active(current) && Date.now() - Date.parse(current.updated) > 60000 && (
            <p role="alert">
              No worker update for a minute. Ask the operator to check the lab worker. This run will
              reconnect automatically.
            </p>
          )}
          {((current.own && lab.role !== 'reader') || lab.role === 'owner') &&
            (active(current) && current.state !== 'cancelling' ? (
              <button disabled={busy} className="link" onClick={() => change('pause')}>
                Pause pipeline
              </button>
            ) : (
              ['paused', 'blocked'].includes(current.state) && (
                <button disabled={busy} onClick={() => change('resume')}>
                  Resume pipeline
                </button>
              )
            ))}
          {(current.plan.environment.backend === 'solvio' || current.plan.stream) &&
            !current.plan.cancel_requested &&
            ((current.own && lab.role !== 'reader') || lab.role === 'owner') &&
            (active(current) || ['paused', 'blocked'].includes(current.state)) && (
              <button disabled={busy} className="link" onClick={() => change('cancel')}>
                Cancel computation
              </button>
            )}
          {current.plan.single && current.state !== 'complete' && current.results.length > 0 && (
            <SingleModelReport key={current.id} run={current} />
          )}
          {current.plan.sequence && current.state !== 'complete' && (
            <ModelInvestigation run={current} />
          )}
          {current.plan.planner && current.state !== 'complete' && (
            <FollowupProgress run={current} />
          )}
          {current.plan.stream ? (
            <StreamReport
              key={current.id}
              run={current}
              path={path + '/' + current.id}
              writable={lab.role !== 'reader'}
            />
          ) : (
            current.state === 'complete' && (
              <ComputationReport key={current.id} path={path + '/' + current.id} run={current} />
            )
          )}
          <StepInputs run={current}>
            {current.plan.steps.map((step, i) => (
              <div key={current.id + i}>
                {!current.plan.single && step.cohort && <strong>Cohort {step.cohort}</strong>}
                {step.test ? (
                  <strong>
                    {' '}
                    · Step {i + 1} · {trialLabel(step.test, current.plan.steps[0].labels)} ·{' '}
                    {current.results[i] ? 'Verified' : 'Pending'}
                  </strong>
                ) : step.experiment ? (
                  <>
                    <strong>
                      Step {i + 1} · {tests[step.follow as Experiment]} · {step.labels.join(' by ')}
                    </strong>
                    {current.results[i] && <ExperimentFigure run={current} index={i} />}
                  </>
                ) : (
                  <StepView number={i + 1} step={step} output={current.results[i]?.output} />
                )}
                <button
                  className="link"
                  disabled={busy}
                  onClick={() =>
                    perform(async () => {
                      const response = await request(path + '/' + current.id + '/inputs/' + i)
                      download('step-' + (i + 1) + '.json', await response.blob())
                    })
                  }
                >
                  Download numeric input · Step {i + 1}
                </button>{' '}
                {(!current.plan.adjusted || current.plan.single) &&
                  !step.survival &&
                  step.follow !== 'ranks' &&
                  !step.experiment &&
                  lab.role !== 'reader' && (
                    <CopyInput project={project} path={path} run={current} index={i} />
                  )}
              </div>
            ))}
          </StepInputs>

          {current.results.some((r) => r.usage) && <WorkerUsage run={current} />}
          <details>
            <summary>Execution history · {current.author}</summary>
            <ol>
              {current.events.map((event, i) => (
                <li key={i}>
                  {new Date(event.at).toLocaleString()} · Step {event.step} · Attempt{' '}
                  {event.attempt} · {event.note}
                </li>
              ))}
            </ol>
            <button
              className="link"
              onClick={() =>
                download(
                  'run-' + current.id + '.json',
                  JSON.stringify(current, null, 2),
                  'application/json',
                )
              }
            >
              Download run record
            </button>
            {!current.plan.validation &&
              lab.role === 'owner' &&
              ['complete', 'failed', 'unknown', 'cancelled'].includes(current.state) && (
                <details>
                  <summary>Remove project run</summary>
                  <button disabled={busy} onClick={() => change('remove')}>
                    Permanently delete results and numeric inputs
                    {current.plan.heldout ? ' for both this investigation and its linked test' : ''}
                  </button>
                </details>
              )}
          </details>
        </>
      )}
      {!!runs.length && (
        <details>
          <summary>Project runs · {runs.length}</summary>
          {runs.map((run) => (
            <div key={run.id}>
              <button
                className="link"
                disabled={busy || !!draft}
                onClick={() => {
                  clear()
                  select(run.id)
                }}
              >
                {run.name} · v{run.version} · {run.state} · {new Date(run.created).toLocaleString()}{' '}
                · {run.author}
              </button>
            </div>
          ))}
          <button className="link" onClick={() => reload((i) => i + 1)}>
            Refresh runs
          </button>
        </details>
      )}
    </div>
  )
}