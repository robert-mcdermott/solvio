import { BringToChat } from './ChatResult'
import { annotationSummary } from './anndataChart'
import { useEffect, useRef, useState } from 'react'
import { ListChecks, Sparkles } from 'lucide-react'
import { Modal } from './Dialogs'
import { download, request, type ResearchModel } from './api'
import { callLabel, type CallUsage } from './usage'
import type { Inspection, Mapping } from './anndata'
import { BundleExport } from './BundleExport'
import { SaveAnnData } from './SaveAnnData'
import { LoadWorkflow, SaveWorkflow } from './WorkflowControls'
import type { WorkflowReview } from './anndataWorkflow'
import {
  exampleQuestion,
  summaryQuestion,
  pairedQuestion,
  intentFor,
  localIntent,
  missingness,
  stepNames,
  unsupported,
  validateIntent,
  workflow,
  type GroupBy,
  type Proposal,
} from './anndataPlan'

type Props = {
  report: Inspection
  apply: (review: WorkflowReview) => void
  model?: ResearchModel
  reasoning: string
  question: string
  edit: (value: string) => void
  proposal?: Proposal
  change: (value?: Proposal) => void
  initialUnsupported: boolean
}

export function AnnDataPlanner({
  report,
  apply,
  model,
  reasoning,
  question,
  edit,
  proposal,
  change,
  initialUnsupported,
}: Props) {
  const [notice, setNotice] = useState(initialUnsupported ? unsupported : '')
  const [review, setReview] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])
  const intent = proposal?.intent
  const complete = !!intent?.steps.includes('complete_visits')
  const samples = !!intent?.steps.includes('sample_ids')
  const summarize = !!intent?.steps.includes('donor_summary')
  const paired = !!intent?.steps.includes('paired_change')
  const figure = intent?.steps.find((s) => s.endsWith('_plot')) ?? 'none'
  const valid = !!question.trim() && question.length <= 2000
  function propose(value: string) {
    const suggested = localIntent(value)
    setNotice(suggested ? '' : unsupported)
    change(suggested ? { intent: suggested, source: 'Browser rules' } : undefined)
  }
  function close() {
    active.current?.abort()
    active.current = null
    setBusy(false)
    setError('')
    setReview(false)
  }
  async function ask() {
    if (!model || active.current || !valid) return
    const controller = new AbortController()
    active.current = controller
    setError('')
    setBusy(true)
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          target: 'anndata',
          question: question.trim(),
          route: model.id,
          model: model.model,
          provider: model.provider,
          reasoning,
        },
        controller.signal,
      )
      const data: {
        toolId: string
        toolVersion: number
        plan: unknown
        usage: CallUsage[]
      } = await response.json()
      if (controller.signal.aborted) return
      if (data.toolId !== 'plan_anndata' || data.toolVersion !== 1)
        throw Error('Unknown planner version. Refresh to try again.')
      const suggested = validateIntent(data.plan)
      change({
        intent: suggested,
        source: model.provider + ' / ' + model.model + ' · ' + reasoning + ' reasoning',
        usage: data.usage.map(callLabel).join(' · '),
      })
      setNotice('')
      close()
    } catch (e) {
      if (controller.signal.aborted) return
      setError(e instanceof Error ? e.message : 'Could not load a model plan.')
      active.current = null
      setBusy(false)
    }
  }
  function revise(
    group: GroupBy,
    checkVisits = complete,
    checkSamples = samples,
    chart = figure,
    summary = summarize,
    matchVisits = paired,
  ) {
    if (proposal)
      change({
        ...proposal,
        edited: true,
        intent: intentFor(group, checkVisits, checkSamples, chart, summary, matchVisits),
      })
  }
  return (
    <section className="ad-planner">
      <div className="ad-planner-heading">
        <h3>
          <ListChecks size={20} /> Plan an analysis
        </h3>
        <LoadWorkflow
          report={report}
          apply={(review) => {
            setNotice('')
            apply(review)
          }}
        />
      </div>
      <label>
        Research question
        <textarea
          rows={2}
          maxLength={2000}
          value={question}
          placeholder={exampleQuestion}
          onChange={(e) => {
            edit(e.target.value)
            setNotice('')
            change()
          }}
        />
      </label>
      <div className="ad-actions">
        <button className="subtle" disabled={!valid} onClick={() => propose(question)}>
          Plan in browser
        </button>
        {model && (
          <button className="subtle" disabled={!valid} onClick={() => setReview(true)}>
            <Sparkles size={15} />
            Ask model to plan
          </button>
        )}
        <button
          className="link"
          onClick={() => {
            edit(exampleQuestion)
            propose(exampleQuestion)
          }}
        >
          Try example
        </button>
        <button
          className="link"
          onClick={() => {
            edit(summaryQuestion)
            propose(summaryQuestion)
          }}
        >
          Try donor summaries
        </button>
        <button
          className="link"
          onClick={() => {
            edit(pairedQuestion)
            propose(pairedQuestion)
          }}
        >
          Try paired changes
        </button>
      </div>
      <small>Browser planning uses local rules. Model planning requires a separate review.</small>
      {question.length > 2000 && <p role="alert">Shorten the question to 2,000 characters.</p>}
      {notice && <p role="status">{notice}</p>}
      {proposal && intent && (
        <div className="ad-proposal">
          <strong>Proposed steps</strong>
          <small>
            {proposal.source}
            {proposal.edited ? ' · Edited' : ''}
            {proposal.usage ? ' · ' + proposal.usage : ''}
          </small>
          {proposal.reusedWorkflowSha256 && (
            <small>Workflow SHA-256 · {proposal.reusedWorkflowSha256}</small>
          )}
          <ol>
            {intent.steps.map((step) => (
              <li key={step}>{stepNames[step]}</li>
            ))}
          </ol>
          <div className="ad-mapping">
            <label>
              Group by
              <select value={intent.groupBy} onChange={(e) => revise(e.target.value as GroupBy)}>
                <option value="none">Annotations only</option>
                <option value="condition">Condition</option>
                <option value="visit">Visit</option>
                <option value="both">Condition and visit</option>
              </select>
            </label>
            {intent.groupBy !== 'none' && (
              <label>
                Figure
                <select
                  value={figure}
                  onChange={(e) =>
                    revise(intent.groupBy, complete, samples, e.target.value as typeof figure)
                  }
                >
                  <option value="none">Table only</option>
                  {paired && <option value="change_plot">Paired changes and quartiles</option>}
                  {summarize && <option value="summary_plot">Donor medians and quartiles</option>}
                  <option value="donor_plot">Donors</option>
                  <option value="observation_plot">Observations</option>
                </select>
              </label>
            )}
          </div>
          {intent.groupBy !== 'none' && (
            <div className="ad-actions">
              <label>
                <input
                  type="checkbox"
                  checked={summarize}
                  onChange={(e) =>
                    revise(intent.groupBy, complete, samples, figure, e.target.checked)
                  }
                />
                Summarize donor medians
              </label>
              {summarize && intent.groupBy !== 'condition' && (
                <label>
                  <input
                    type="checkbox"
                    checked={paired}
                    onChange={(e) =>
                      revise(
                        intent.groupBy,
                        complete,
                        samples,
                        e.target.checked && figure === 'summary_plot'
                          ? 'change_plot'
                          : !e.target.checked && figure === 'change_plot'
                            ? 'summary_plot'
                            : figure,
                        summarize,
                        e.target.checked,
                      )
                    }
                  />
                  Compare two visits
                </label>
              )}
              {intent.groupBy !== 'condition' && (
                <label>
                  <input
                    type="checkbox"
                    checked={complete}
                    onChange={(e) => revise(intent.groupBy, e.target.checked)}
                  />{' '}
                  Check every visit
                </label>
              )}
              <label>
                <input
                  type="checkbox"
                  checked={samples}
                  onChange={(e) => revise(intent.groupBy, complete, e.target.checked)}
                />{' '}
                Check sample IDs
              </label>
            </div>
          )}
          <p>
            {intent.groupBy === 'none'
              ? 'Uses the inspected annotation totals in this tab.'
              : paired
                ? 'Review the numeric measurement and donor identifiers. After the first approved run, choose the baseline and follow-up labels. Paired changes require a second approval.'
                : summarize
                  ? 'Select a numeric observation field below and confirm the measurement units. One offline Podman run computes donor medians within each group and summarizes them with equal weight per donor.'
                  : 'Review the fields below. One offline Podman run computes the grouped counts. The figure and report use those counts in this tab.'}
          </p>
          <button className="link" onClick={() => change()}>
            Return to manual mapping
          </button>
        </div>
      )}
      {review && model && (
        <Modal title="Review model request" close={close}>
          <div className="data-analysis model-disclosure">
            <p>
              <strong>
                {model.provider} · {model.model}
              </strong>{' '}
              · {reasoning} reasoning
            </p>
            <p>
              Only this question goes to the model. Remove anything it shouldn’t receive, including field names
              you typed. Solvio adds no file, annotation labels, counts or chat history.
            </p>
            <blockquote>{question.trim()}</blockquote>
            <p>
              One model request suggests steps. A new proposal replaces the current plan and any
              temporary results. It cannot run analyses.
            </p>
            {error && <p role="alert">{error}</p>}
            <div className="analysis-actions">
              <button className="link" onClick={close}>
                Cancel
              </button>
              <button className="primary" disabled={busy} onClick={ask}>
                {busy ? 'Planning…' : 'Send question only'}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  )
}

export function AnnotationAudit({
  report,
  proposal,
  mapping,
}: {
  report: Inspection
  proposal: Proposal
  mapping: Mapping
}) {
  const [rows, setRows] = useState<ReturnType<typeof missingness>>()
  if (!rows)
    return (
      <div className="ad-actions">
        <button className="primary" onClick={() => setRows(missingness(report))}>
          Run annotation check in browser
        </button>
      </div>
    )
  return <AnnotationResults report={report} proposal={proposal} rows={rows} mapping={mapping} />
}

export function AnnotationResults({
  report,
  proposal,
  rows,
  mapping,
}: {
  report: Inspection
  proposal: Proposal
  rows: ReturnType<typeof missingness>
  mapping: Mapping
}) {
  const review = { report, coverage: null, proposal, metric: null }
  const gaps = rows.filter((r) => r.missing)
  return (
    <section className="ad-notice">
      <strong>Annotation completeness</strong>
      {!!rows.length && (
        <BringToChat
          allowSynthetic
          build={() => annotationSummary(report)}
          note="Stores up to eight field names and missing counts. The file and inventory stay out of chat."
        />
      )}
      <p>
        {gaps.length} of {rows.length} fields have missing values across{' '}
        {report.inventory.observations.toLocaleString()} observations. The same observation can be
        missing several fields.
      </p>
      {!!gaps.length && (
        <div className="ad-table">
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Missing</th>
                <th>Missing share</th>
              </tr>
            </thead>
            <tbody>
              {gaps.map((row) => (
                <tr key={row.field}>
                  <th>{row.field}</th>
                  <td>{row.missing}</td>
                  <td>
                    {(row.missing / report.inventory.observations).toLocaleString(undefined, {
                      style: 'percent',
                      maximumFractionDigits: 2,
                    })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="ad-actions">
        <button
          className="subtle"
          onClick={() =>
            download(
              'solvio-annotation-check.json',
              JSON.stringify({ workflow: workflow(proposal), report, rows }, null, 2),
              'application/json',
            )
          }
        >
          Download annotation check
        </button>
        <BundleExport review={review} />
        <SaveAnnData snapshot={review} />
      </div>
      <SaveWorkflow report={report} intent={proposal.intent} mapping={mapping} />
    </section>
  )
}
