import { useEffect, useState } from 'react'
import { ArrowRight, ChartColumn, Check, Download, GitBranch, Sigma, Table2, X } from 'lucide-react'
import { download, type PipelineDecision, type PipelineReview, type Turn } from './api'
import './pipeline.css'

export function PipelineCard({
  turn,
  review,
  decide,
  jump,
}: {
  turn: Turn
  review: PipelineReview
  decide?: (choice: PipelineDecision) => void
  jump: (id: string) => void
}) {
  const expiry = review.action === 'preview' ? Date.parse(review.expires) : 0
  const [expired, setExpired] = useState(expiry <= Date.now())
  useEffect(() => {
    if (!expiry || !decide) return
    const timer = window.setTimeout(() => setExpired(true), Math.max(0, expiry - Date.now()))
    return () => window.clearTimeout(timer)
  }, [expiry, !!decide])
  if (turn.status === 'running') return <p role="status">Saving workflow review…</p>
  if (turn.status !== 'complete')
    return (
      <p role="alert" className="notice">
        {turn.notice || 'Could not save the review.'}
      </p>
    )
  if (review.action !== 'preview') {
    const approved = review.action === 'approve'
    return (
      <div className="pipeline-decision">
        {approved ? <Check size={19} /> : <X size={19} />}
        <div>
          <strong>Plan {approved ? 'approved' : 'declined'} · No job submitted</strong>
          <p>
            Recorded {new Date(turn.created).toLocaleString()} ·{' '}
            <button className="link" onClick={() => jump(review.proposal)}>
              View original plan
            </button>
          </p>
        </div>
      </div>
    )
  }
  const { spec, digest } = review
  const { input, method } = spec
  const icons = [Table2, Sigma, ChartColumn]
  function choose(action: PipelineDecision['action']) {
    decide?.({ action, proposal: turn.id, digest })
  }
  return (
    <section className="pipeline-card" aria-label="Nextflow workflow review">
      <header>
        <GitBranch size={17} />
        Nextflow · Synthetic workflow <span>Review only</span>
      </header>
      <h3>{spec.title}</h3>
      <p>
        Estimate the mean fatigue score and its {method.interval} interval using{' '}
        {method.resamples.toLocaleString()} resamples.
      </p>
      <div className="pipeline-input">
        <strong>{input.file}</strong>
        <span>{input.included + input.missing} participants</span>
        <span>{input.included} observed</span>
        <span>{input.missing} missing</span>
      </div>
      <ol>
        {spec.steps.map(({ name, output }, i) => {
          const Icon = icons[i] ?? GitBranch
          return (
            <li key={output}>
              <Icon size={20} aria-hidden="true" />
              <strong>{name}</strong>
              <code>{output}</code>
              {i < spec.steps.length - 1 && <ArrowRight size={16} className="pipeline-arrow" />}
            </li>
          )
        })}
      </ol>
      <p>
        <strong>{spec.target}.</strong> {spec.verification}
      </p>
      <details>
        <summary>Software, inputs and expected files</summary>
        <dl>
          {Object.entries(spec.software).map(([label, version]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{version}</dd>
            </div>
          ))}
        </dl>
        <p>
          Use one score per participant in {method.unit}. Omit missing scores. Resample complete
          rows with seed {method.seed}.
        </p>
        <p>
          The test retains the histogram and a run manifest with the estimate, scheduler records and
          checksums. No data files or images have been created by this review.
        </p>
        <p>
          Input SHA-256 <code>{input.sha256}</code>
        </p>
        <p>
          Plan SHA-256 <code>{digest}</code>
        </p>
        <button
          className="subtle"
          onClick={() =>
            download(
              'week-8-workflow-plan.json',
              JSON.stringify(spec, null, 2) + '\n',
              'application/json',
            )
          }
        >
          <Download />
          Download plan JSON
        </button>
      </details>
      {decide && !expired ? (
        <footer>
          <p>Save your decision in chat. No code will run and no job will be submitted.</p>
          <div>
            <button className="primary" onClick={() => choose('approve')}>
              <Check /> Approve plan
            </button>
            <button className="subtle" onClick={() => choose('decline')}>
              Decline
            </button>
            <small>
              Review by{' '}
              {new Date(expiry).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}
            </small>
          </div>
        </footer>
      ) : (
        <small>
          {decide && expired
            ? 'Review expired. Use /pipeline for a fresh plan.'
            : 'Saved workflow preview · No job submitted'}
        </small>
      )}
    </section>
  )
}
