import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, Sparkles } from 'lucide-react'
import { request, versionLabel, type ResearchModel, type ToolVersion } from './api'
import { callLabel, type CallUsage } from './usage'
import { AnalysisResults } from './AnalysisResults'
import { PlanControls, WorkflowPanel } from './WorkflowPanel'
import { NextCheck } from './NextCheck'
import { modelWorkflow, suggestsWorkflow, type WorkflowDraft } from './tableWorkflow'
import { calculate, coverage, localPlan, modelPlan, projection, type Plan } from './dataPlans'
import type { Dataset } from './dataset'
import {
  checkInvestigationPlan,
  explanations,
  investigationFields,
  investigationScope,
  localInvestigationWorkflow,
  walkingWorkflowQuestion,
  selectedFields,
  walkingQuestion,
} from './investigationPlan'
import type { Result } from './replay'

type Props = {
  question: string
  table: Dataset
  example: boolean
  model?: ResearchModel
  reasoning: string
  exit: () => void
}

export function InvestigationAnalysis({ question, table, example, model, reasoning, exit }: Props) {
  const fields = useMemo(() => investigationFields(table), [table])
  const [labels, setLabels] = useState(fields)
  const [text, setText] = useState(example ? walkingQuestion : question)
  const [mode, setMode] = useState<boolean>()
  const multi = mode ?? suggestsWorkflow(text)
  const [workflow, setWorkflow] = useState<WorkflowDraft>()
  const [draft, setDraft] = useState<{ plan: Plan; source: string; notice?: string }>()
  const [result, setResult] = useState<Result>()
  const [checked, setChecked] = useState(false)
  const [error, warn] = useState('')
  const [busy, wait] = useState(false)
  const pending = useRef<AbortController | null>(null)
  const heading = useRef<HTMLElement>(null)
  useEffect(() => () => pending.current?.abort(), [])
  useEffect(() => {
    heading.current?.scrollIntoView({ block: 'start' })
  }, [!!draft, !!result, !!workflow])
  const selected = useMemo(() => selectedFields(labels), [labels])
  const allowed = useMemo(() => fields.filter((_, i) => labels[i].label.trim()), [fields, labels])
  const scope = useMemo(
    () => investigationScope(table, allowed, selected, text),
    [table, allowed, selected, text],
  )
  const ambiguous = new Set(selected.map((f) => f.label.toLowerCase())).size !== selected.length
  const plan = draft?.plan
  const issue = useMemo(() => {
    if (!plan) return ''
    return checkInvestigationPlan(table, allowed, plan, text)
  }, [plan, allowed, table, text])
  const invalid = !selected.length || !text.trim() || ambiguous

  function chooseMode(value: boolean) {
    warn('')
    setMode(value)
    if (example && (text === walkingQuestion || text === walkingWorkflowQuestion))
      setText(value ? walkingWorkflowQuestion : walkingQuestion)
  }

  function planLocally() {
    warn('')
    const source = 'Browser suggestion'
    try {
      if (multi)
        setWorkflow({
          question: text.trim(),
          source,
          plan: localInvestigationWorkflow(text, selected),
        })
      else setDraft({ ...localPlan(text, selected), source })
    } catch (e) {
      warn((e as Error).message)
    }
  }

  async function propose() {
    if (invalid || !model || pending.current) return
    const controller = new AbortController()
    pending.current = controller
    wait(true)
    warn('')
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          ...projection(text.trim(), selected, model, reasoning),
          target: multi ? 'workflow' : 'browser',
          modelVersion: model.version,
        },
        controller.signal,
      )
      const proposal: ToolVersion & { plan: unknown; usage: CallUsage[] } = await response.json()
      if (controller.signal.aborted) return
      const source = [model.model + versionLabel(proposal), ...proposal.usage.map(callLabel)].join(
        ' · ',
      )
      if (multi)
        setWorkflow({ question: text.trim(), source, plan: modelWorkflow(proposal.plan, selected) })
      else setDraft({ plan: modelPlan(proposal.plan, selected), source })
    } catch (e) {
      if (!controller.signal.aborted) warn((e as Error).message)
    } finally {
      pending.current = null
      if (!controller.signal.aborted) wait(false)
    }
  }

  function run() {
    if (!checked || issue || !plan) return
    try {
      setResult(calculate(table, plan))
      warn('')
      setChecked(false)
    } catch (e) {
      warn((e as Error).message)
    }
  }
  if (workflow)
    return (
      <WorkflowPanel
        table={table}
        fields={allowed}
        draft={workflow}
        investigation={{ origin: question, scope }}
        model={model}
        reasoning={reasoning}
        exit={exit}
        back={() => setWorkflow(undefined)}
      />
    )

  return (
    <section className="analysis-start data-analysis investigation-analysis" ref={heading}>
      <div className="study-actions">
        <h2>{result ? 'Analysis result' : draft ? 'Review analysis' : 'Plan an analysis'}</h2>
        <button className="subtle" onClick={exit}>
          {busy ? 'Cancel' : 'Close analysis'}
        </button>
      </div>
      <small>
        {example && 'Synthetic example · '}
        {table.name} · {table.rows.length} rows · {table.columns.length} columns
      </small>
      <p>
        <strong>Investigation</strong> · {question}
      </p>
      {!draft ? (
        <div className="model-disclosure">
          <div className="analysis-mode" role="group" aria-label="Plan type">
            <button aria-pressed={!multi} disabled={busy} onClick={() => chooseMode(false)}>
              Single analysis
            </button>
            <button aria-pressed={multi} disabled={busy} onClick={() => chooseMode(true)}>
              Workflow · 2–4 steps
            </button>
          </div>
          <label>
            Analysis question
            <textarea
              rows={3}
              value={text}
              maxLength={2000}
              disabled={busy}
              onChange={(e) => {
                setText(e.target.value)
                warn('')
              }}
            />
          </label>
          <small>
            {multi
              ? 'Describe two to four steps using the same table. For browser planning, put each step on a new line. '
              : 'Ask for one calculation. '}
            Choose a summary, category count, group comparison, follow-up check or correlation.
          </small>
          <p>
            Review the column labels. Clear a label to omit it. Solvio skips empty columns and
            likely identifiers.
          </p>
          <div className="field-projection">
            {labels.map((field, i) => (
              <label key={field.id}>
                {field.id}
                <input
                  disabled={busy}
                  aria-label={'Label for ' + field.id}
                  value={field.label}
                  maxLength={120}
                  onChange={(e) =>
                    setLabels(labels.map((f, j) => (j === i ? { ...f, label: e.target.value } : f)))
                  }
                />
                <small>{field.label.trim() ? field.kind : 'omitted'}</small>
              </label>
            ))}
          </div>
          {!selected.length && <p role="alert">No usable columns selected.</p>}
          {ambiguous && <p role="alert">Give each selected column a distinct label.</p>}
          {text.length > 2000 && (
            <p role="alert">
              Shorten the analysis question to 2,000 characters for model planning.
            </p>
          )}
          {model && (
            <p>
              One request to{' '}
              <strong>
                {model.provider} · {model.model}
              </strong>{' '}
              sends only the analysis question and selected column IDs, labels and types. Check for
              sensitive text. Rows, filenames and chat history stay out of the request.
            </p>
          )}
          <div className="analysis-actions">
            <button className="subtle" disabled={busy || invalid} onClick={planLocally}>
              Plan in browser
            </button>
            {model && (
              <button
                className="primary"
                disabled={busy || invalid || text.length > 2000}
                onClick={propose}
              >
                <Sparkles size={16} />
                {busy ? 'Planning…' : 'Ask model to plan'}
              </button>
            )}
          </div>
        </div>
      ) : (
        <>
          <p>
            <strong>Analysis question</strong> · {text}
          </p>
          <small>{draft.source} · Calculation in this browser</small>
          {result ? (
            <>
              <p>
                Save the result to link it to this investigation. You can then include it in the
                report. The edited question and temporary labels stay out of the saved summary.
              </p>
              <NextCheck
                key={model?.version + '-' + reasoning}
                table={table}
                steps={[draft.plan]}
                results={[result]}
                scope={scope}
                model={model}
                reasoning={reasoning}
                accept={(next) => {
                  setWorkflow({
                    question: text,
                    source: draft.source,
                    plan: next.plan,
                    completed: { results: next.results, checks: next.checks },
                  })
                  setResult(undefined)
                  setDraft(undefined)
                }}
              />
              <AnalysisResults
                table={table}
                analysis={result}
                plan={draft.plan}
                back={() => setResult(undefined)}
              />
            </>
          ) : (
            <>
              {draft.notice && <p role="status">{draft.notice}</p>}
              <p>{explanations[draft.plan.operation]}</p>
              <PlanControls
                fields={allowed}
                plan={draft.plan}
                change={(patch) => {
                  warn('')
                  setChecked(false)
                  setDraft({ ...draft, notice: '', plan: { ...draft.plan, ...patch } })
                }}
              />
              {issue ? (
                <p className="notice" role="alert">
                  {issue}
                </p>
              ) : (
                <p>
                  <strong>{coverage(table, draft.plan)}</strong> · No imputation. Each row counts
                  once. The result uses the original column names.
                </p>
              )}
              <label className="investigation-confirm">
                <input
                  type="checkbox"
                  checked={checked}
                  disabled={!!issue}
                  onChange={(e) => setChecked(e.target.checked)}
                />
                I checked the method, endpoint, columns, units, missing values and whether each row
                represents one observation.
              </label>
              <div className="analysis-actions">
                <button
                  className="link"
                  onClick={() => {
                    setChecked(false)
                    warn('')
                    setDraft(undefined)
                  }}
                >
                  Edit question and labels
                </button>
                <button className="primary" disabled={!checked || !!issue} onClick={run}>
                  Run analysis <ArrowRight size={16} />
                </button>
              </div>
            </>
          )}
        </>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
