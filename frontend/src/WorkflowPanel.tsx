import { coverageFigure, coverageSummary } from './workflowCoverage'
import { ManifestReport, verifyManifestRun } from './WorkflowManifest'
import { NextCheck } from './NextCheck'
import type { ResearchModel } from './api'
import { explanations } from './investigationPlan'
import { checkNotes, type CheckScope, type Diagnostic } from './adaptiveAnalysis'
import { SaveAnalysis, type SaveOptions } from './ProjectArtifacts'
import { WorkflowEstimates, WorkflowReview } from './WorkflowReview'
import {
  verifyRepeat,
  workflowRecord,
  type WorkflowRecord,
  type ReusedWorkflow,
  type SavedWorkflow,
} from './workflowHistory'
import { useEffect, useMemo, useRef, useState } from 'react'
import { ChevronLeft, ListChecks, Plus, Trash2 } from 'lucide-react'
import { coverage, index, operations, paired, type Field, type Plan } from './dataPlans'
import {
  blankStep,
  runWorkflow,
  workflowIssues,
  workflowCoverage,
  workflowSummary,
  workflowFigure,
  type WorkflowDraft,
  type WorkflowResults,
} from './tableWorkflow'
import type { Dataset } from './dataset'
import { AnalysisResults } from './AnalysisResults'
import { BringToChat, ResultBridge } from './ChatResult'
import './workflow.css'

export function PlanControls({
  fields,
  plan,
  change,
  workflow = false,
}: {
  fields: Field[]
  plan: Plan
  change: (patch: Partial<Plan>) => void
  workflow?: boolean
}) {
  const pair = paired(plan.operation)
  return (
    <>
      <div className="analysis-options">
        <label>
          Analysis
          <select
            value={plan.operation}
            onChange={(e) =>
              change({
                operation: e.target.value as Plan['operation'],
                y: null,
                unit: '',
                yUnit: '',
              })
            }
          >
            {Object.entries(operations).map(([key, value]) => (
              <option key={key} value={key}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <label>
          {workflow ? 'Missing values · all steps' : 'Missing values'}
          <select
            value={plan.missing}
            onChange={(e) => change({ missing: e.target.value as Plan['missing'] })}
          >
            <option value="blank">Blanks only</option>
            <option value="common">Blanks, NA, N/A and NULL</option>
          </select>
        </label>
      </div>
      <div className="analysis-options">
        <label>
          {plan.operation === 'followup'
            ? 'Baseline measurement'
            : plan.operation === 'scatter'
              ? 'X axis'
              : 'Column'}
          <select value={plan.x} onChange={(e) => change({ x: e.target.value, unit: '' })}>
            <option value="">Choose a column</option>
            {fields.map((f) => (
              <option value={f.id} key={f.id}>
                {f.label}
              </option>
            ))}
          </select>
        </label>
        {pair && (
          <label>
            {plan.operation === 'followup'
              ? 'Follow-up measurement'
              : plan.operation === 'scatter'
                ? 'Y axis'
                : 'Group by'}
            <select
              value={plan.y ?? ''}
              onChange={(e) => change({ y: e.target.value || null, yUnit: '' })}
            >
              <option value="">Choose a column</option>
              {fields.map((f) => (
                <option value={f.id} key={f.id}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      {plan.operation === 'followup' && (
        <p>
          Choose one row per participant. Solvio checks whether the numeric follow-up is recorded
          and compares available baseline values across the two groups. A missing value alone cannot
          establish dropout.
        </p>
      )}
      {plan.operation !== 'counts' && (
        <div className="analysis-options">
          <label>
            {plan.operation === 'scatter' ? 'X unit' : 'Unit'} (optional)
            <input
              maxLength={40}
              value={plan.unit}
              onChange={(e) => change({ unit: e.target.value })}
            />
          </label>
          {plan.operation === 'scatter' && (
            <label>
              Y unit (optional)
              <input
                maxLength={40}
                value={plan.yUnit}
                onChange={(e) => change({ yUnit: e.target.value })}
              />
            </label>
          )}
        </div>
      )}
    </>
  )
}

export function WorkflowPanel({
  saveOptions,
  investigation,
  projectWorkflow,
  table,
  fields,
  draft,
  model,
  reasoning,
  exit,
  back,
}: {
  table: Dataset
  fields: Field[]
  investigation?: { origin: string; scope: CheckScope }
  saveOptions?: SaveOptions
  projectWorkflow?: ReusedWorkflow
  draft: WorkflowDraft
  model?: ResearchModel
  reasoning: string
  exit: () => void
  back: () => void
}) {
  const [steps, setSteps] = useState(draft.plan.steps)
  const [focus, select] = useState(draft.plan.focus)
  const [results, show] = useState<WorkflowResults | undefined>(draft.completed?.results)
  const [trace, setTrace] = useState<Diagnostic[]>(draft.completed?.checks ?? [])
  const [error, fail] = useState('')
  const [record, setRecord] = useState<WorkflowRecord>()
  const [saved, setSaved] = useState<SavedWorkflow>()
  const [saving, setSaving] = useState(false)
  const [busy, setBusy] = useState(false)
  const base = projectWorkflow?.base
  const [shareCoverage, setShareCoverage] = useState(false)
  const currentLabel =
    saved && saved.item.series === base?.item.series ? 'v' + saved.item.version : 'This run'
  const comparison =
    base && record && base.snapshot.input !== record.input
      ? coverageFigure(
          base.snapshot,
          record,
          'v' + base.item.version,
          currentLabel,
        )
      : undefined
  const locked = !!base || !!draft.manifest
  const [checked, confirm] = useState(false)
  const plan = { steps, focus }
  const active = steps[focus]
  const activeFigure = results && workflowFigure(results, focus)
  const heading = useRef<HTMLDivElement>(null)
  const scope = investigation?.scope
  useEffect(() => {
    if (scope) heading.current?.scrollIntoView({ block: 'start' })
  }, [scope, results])
  const overlap = useMemo(
    () => scope && results && workflowCoverage(table, results),
    [scope, table, results],
  )
  const checks = useMemo(() => {
    const problems = workflowIssues(table, { steps, focus: 0 }, scope)
    return steps.map((step, i) => ({
      error: problems[i],
      count: problems[i] ? 'Review required' : coverage(table, step),
    }))
  }, [table, steps, scope])
  const invalid = checks.some((c) => c.error)
  function edit(next: Plan[], at = focus) {
    setShareCoverage(false)
    setRecord(undefined)
    setSaved(undefined)
    setSteps(next)
    select(at)
    confirm(false)
    fail('')
    show(undefined)
    setTrace([])
  }
  function change(patch: Partial<Plan>) {
    edit(
      steps.map((p, i) =>
        i === focus ? { ...p, ...patch } : patch.missing ? { ...p, missing: patch.missing } : p,
      ),
    )
  }
  async function run() {
    if (!checked || invalid || busy) return
    setBusy(true)
    try {
      const next = runWorkflow(table, plan, scope)
      if (draft.manifest) await verifyManifestRun(draft.manifest, table, plan, next)
      if (base) {
        const current = await workflowRecord(table, plan, next)
        await verifyRepeat(base.snapshot, current)
        setRecord(current)
      }
      show(next)
      fail('')
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  async function prepareSave() {
    if (!results || busy) return
    fail('')
    setBusy(true)
    try {
      setRecord(await workflowRecord(table, plan, results))
      setSaving(true)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="dataset-chat" ref={heading}>
      <div className="dataset-bar">
        <button className="link" onClick={back}>
          <ChevronLeft size={16} />
          {investigation ? 'Back to question' : base ? 'Close workflow' : 'Back to table'}
        </button>
        <span>
          <ListChecks size={16} />
          Browser workflow · {table.rows.length.toLocaleString()} rows · Save changes before leaving
        </span>
        {!base && (
          <button className="link" onClick={exit}>
            Back to chat
          </button>
        )}
      </div>
      <div className="transcript">
        <div className="line-length dataset-body workflow-body">
          <small>
            {table.name} · {draft.source}
          </small>
          <h2>{results ? 'Workflow results' : 'Review workflow'}</h2>
          {investigation && (
            <p>
              <strong>Investigation</strong> · {investigation.origin}
            </p>
          )}
          {draft.question && <p>{draft.question}</p>}
          <div className="workflow-steps" role="group" aria-label="Analysis steps">
            {steps.map((step, i) => (
              <button type="button" key={i} aria-pressed={i === focus} onClick={() => select(i)}>
                <strong>
                  {i + 1} · {operations[step.operation]}
                </strong>
                <span>
                  {step.operation === 'scatter' && 'X · '}
                  {table.columns[index(step.x)] || 'Choose a column'}
                  {step.y &&
                    (step.operation === 'followup'
                      ? ' by availability of '
                      : step.operation === 'groups'
                        ? ' by '
                        : ' / Y · ') + table.columns[index(step.y)]}
                </span>
                <small data-error={!!checks[i].error}>{checks[i].count}</small>
              </button>
            ))}
          </div>
          {!results ? (
            <section className="plan-card data-analysis">
              <div className="analysis-actions">
                <h3>
                  Step {focus + 1} of {steps.length}
                </h3>
                {!locked && !busy && steps.length > 2 && (
                  <button
                    className="link"
                    onClick={() =>
                      edit(
                        steps.filter((_, i) => i !== focus),
                        Math.min(focus, steps.length - 2),
                      )
                    }
                  >
                    <Trash2 size={15} />
                    Remove step
                  </button>
                )}
              </div>
              {locked && (
                <p>
                  Using saved methods and units. Verify each mapping against the new data before
                  running.
                </p>
              )}
              {investigation && <p>{explanations[active.operation]}</p>}
              <fieldset className="workflow-controls" disabled={locked || busy}>
                <PlanControls fields={fields} plan={active} change={change} workflow />
              </fieldset>
              {checks[focus].error && (
                <p className="notice" role="alert">
                  {checks[focus].error}
                </p>
              )}
              <p>
                Each step uses the original table independently. Missing values can change the
                denominator. Check for repeated visits, coded identifiers and mixed units.
              </p>
              <label className="workflow-check">
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={invalid}
                  onChange={(e) => confirm(e.target.checked)}
                />
                I reviewed all steps, the unit of observation and missing values.
              </label>
              {error && (
                <p role="alert" className="notice">
                  {error}
                </p>
              )}
              <div className="analysis-actions">
                {!locked && !busy && (
                  <button
                    className="subtle"
                    disabled={steps.length >= 4}
                    onClick={() => edit([...steps, blankStep(active.missing)], steps.length)}
                  >
                    <Plus size={16} />
                    Add step
                  </button>
                )}
                <button className="primary" disabled={!checked || invalid || busy} onClick={run}>
                  Run {steps.length} steps
                </button>
              </div>
            </section>
          ) : (
            <>
              {overlap && <p className="check-note">{overlap}</p>}
              {checkNotes(results, trace).map((note) => (
                <p className="check-note" key={note}>
                  {note}
                </p>
              ))}
              {!locked && !busy && !saving && (
                <NextCheck
                  key={steps.length + '-' + model?.version + '-' + reasoning}
                  table={table}
                  steps={steps}
                  results={results}
                  checks={trace}
                  scope={scope}
                  model={model}
                  reasoning={reasoning}
                  accept={(next) => {
                    setRecord(undefined)
                    setSaved(undefined)
                    setSteps(next.plan.steps)
                    select(next.plan.focus)
                    show(next.results)
                    setTrace(next.checks)
                    fail('')
                  }}
                />
              )}
              <div className="workflow-share">
                <div>
                  <strong>
                    {shareCoverage && comparison
                      ? 'Observed and missing rows across both files'
                      : 'All ' + steps.length + ' summaries · Chart from step ' + (focus + 1)}
                  </strong>
                  <small>
                    Select a step to inspect its chart.{' '}
                    {investigation
                      ? 'Save the summaries to chat, then choose what to include in the original report.'
                      : 'Review what will be saved before leaving.'}
                  </small>
                </div>
                {saveOptions && !saved && (
                  <button className="subtle" disabled={busy} onClick={prepareSave}>
                    {base ? 'Save version' : 'Save workflow to project'}
                  </button>
                )}
                {comparison && (
                  <label>
                    <input
                      type="checkbox"
                      checked={shareCoverage}
                      onChange={(e) => setShareCoverage(e.target.checked)}
                    />
                    Save coverage comparison instead of the selected step
                  </label>
                )}
                {comparison && shareCoverage ? (
                  <BringToChat
                    key="coverage"
                    build={() => coverageSummary(comparison)}
                    plot={() => comparison}
                  />
                ) : (
                  <BringToChat
                    build={() => workflowSummary(table, results, focus, trace, !!investigation)}
                    plot={activeFigure ? () => activeFigure : undefined}
                    source={() => ({
                      input: table.sha256,
                      report: results.map((r) => r.report),
                      settings: {
                        kind: 'workflow',
                        plan,
                        ...(investigation ? { rowCoverage: true } : {}),
                        ...(trace.length ? { checks: trace } : {}),
                      },
                    })}
                  />
                )}
              </div>
              {error && (
                <p role="alert" className="notice">
                  {error}
                </p>
              )}
              <ManifestReport table={table} plan={plan} results={results} source={draft.manifest} />
              {saved && (
                <>
                  <p role="status">
                    Saved · {saved.item.title} · v{saved.item.version} · Project artifacts
                  </p>
                  {saveOptions?.reuseTable && (
                    <details className="workflow-comparison">
                      <summary>Apply saved workflow to another table</summary>
                      <p>
                        Reviewing the new steps replaces this preview. The saved estimates remain in
                        the project. The current chart will not be added to chat.
                      </p>
                      <WorkflowReview
                        saved={saved}
                        items={[saved.item]}
                        open={({ file, projectWorkflow }) => {
                          if (projectWorkflow) saveOptions.reuseTable?.(file, projectWorkflow)
                        }}
                      />
                    </details>
                  )}
                </>
              )}
              {base && record && (
                <details className="workflow-comparison" open={shareCoverage || undefined}>
                  <summary>
                    {base.snapshot.input === record.input
                      ? 'Original result verified'
                      : 'Compare with v' + base.item.version}
                  </summary>
                  <WorkflowEstimates
                    current={record}
                    previous={base}
                    currentLabel={currentLabel}
                  />
                </details>
              )}
              {saving && record && saveOptions && (
                <SaveAnalysis
                  options={saveOptions}
                  workflow={record}
                  base={base}
                  done={({ project, item }: Pick<SavedWorkflow, 'project' | 'item'>) => {
                    setSaved({ project, item, snapshot: record })
                    setSaving(false)
                  }}
                  close={() => setSaving(false)}
                />
              )}
              <section className="inline-analysis data-analysis">
                <ResultBridge.Provider value={null}>
                  <AnalysisResults
                    key={focus}
                    table={table}
                    analysis={results[focus]}
                    backLabel={locked ? 'Review workflow' : undefined}
                    back={() => edit(steps)}
                  />
                </ResultBridge.Provider>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
