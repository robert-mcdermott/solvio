import { VisitComparisonPanel } from './VisitComparisonPanel'
import { ComparisonCard } from './CohortComparison'
import { MeasurementCard } from './Measurement'
import { useEffect, useState, useMemo } from 'react'
import { ArrowRight, ChartColumn, Check, Download, GitBranch, Sigma, Table2, X } from 'lucide-react'
import { Week8Figure } from './RecoveredResult'
import { histogramPNG } from './bootstrap'
import {
  download,
  pipelineSummary,
  type PipelineChoice,
  type PipelineResult,
  type PipelineDecision,
  type PipelineReview,
  type Turn,
} from './api'
import { ProjectProposalCard } from './ProjectProposalCard'
import { RunnerReadiness } from './RunnerReadiness'
import './pipeline.css'

const nextStep = {
  ready:
    'Approve the plan, then choose Run synthetic workflow. Solvio checks the runner again before launch.',
  'personal-only':
    'This sample runs in Personal workspace outside a project. You can review the plan here.',
  disabled:
    'Launch is disabled for this account. Ask the operator to enable the personal Nextflow runner. You can still save a review.',
  offline: 'The personal runner is offline. Ask the operator to start it before trying again.',
  busy: 'The runner is working on another job. Request a fresh plan when it finishes.',
  exhausted:
    'The runner has used all attempts for this startup. Ask the operator to start a new session.',
  paused: 'An administrator has paused personal launches. You can still review the plan.',
  limited:
    'This runner has reached the administrator’s attempt limit. You can still review the plan.',
  changed:
    'The runner does not match this plan. Ask the operator to check the installed workflow and restart the runner.',
}

export function PipelineCard({
  turn,
  review,
  decide,
  deadline,
  progress,
  draft,
  literature,
  compare,
  jump,
}: {
  turn: Turn
  review: PipelineReview
  deadline?: string
  decide?: (choice: PipelineChoice) => void
  progress: string
  literature?: import('./CohortLiterature').LiteratureAction
  draft?: (question: string) => void
  compare?: (artifact: string, visits?: boolean) => void
  jump: (id: string) => void
}) {
  const expiry =
    review.action === 'propose'
      ? Date.parse(review.spec.expires)
      : deadline
        ? Date.parse(deadline)
        : 'expires' in review && review.expires
          ? Date.parse(review.expires)
          : 0
  const [expired, setExpired] = useState(expiry <= Date.now())
  useEffect(() => {
    if (!expiry || !decide) return
    const timer = window.setTimeout(() => setExpired(true), Math.max(0, expiry - Date.now()))
    return () => window.clearTimeout(timer)
  }, [expiry, !!decide])
  if (review.action === 'execute') {
    const tasks = progress.match(/(\d+) of (\d+) tasks completed/)
    return (
      <section className="pipeline-card" aria-label="Synthetic pipeline execution">
        <header>
          <GitBranch size={17} /> Project pipeline{' '}
          <span>{review.reconnect ? 'Existing run' : 'One run'}</span>
        </header>
        <h3>nf-core/differentialabundance</h3>
        {turn.status === 'running' ? (
          <>
            <p role="status">{progress || 'Checking the approved proposal…'}</p>
            <progress
              aria-label="Workflow tasks completed"
              style={{ width: '100%', accentColor: 'var(--accent)' }}
              max={tasks ? Number(tasks[2]) : 1}
              value={tasks ? Number(tasks[1]) : undefined}
            />
            <p>Synthetic inputs only. You can return to this chat while the workflow runs.</p>
          </>
        ) : (
          <p role="alert">{turn.notice || 'No verified result available.'}</p>
        )}
        {turn.status === 'failed' && review.observed && decide && (
          <div>
            <button
              className="subtle"
              onClick={() => decide({ action: 'reconnect', after: turn.id, digest: review.digest })}
            >
              Reconnect to run
            </button>
            <p>Check progress or retrieve the verified result. This cannot start a new workflow.</p>
          </div>
        )}
        <p>
          <small>
            Run ID <code>{review.run}</code>
          </small>
        </p>
        <button className="link" onClick={() => jump(review.proposal)}>
          View original plan
        </button>
      </section>
    )
  }
  if (turn.status === 'running')
    return (
      <p role="status">
        {review.action === 'runMean'
          ? progress || 'Checking the project measurement…'
          : review.action === 'launch'
            ? progress || 'Queuing synthetic workflow…'
            : review.action === 'readiness'
              ? progress || 'Checking runner readiness…'
              : 'Saving workflow review…'}
      </p>
    )
  if (turn.status !== 'complete')
    return (
      <p role="alert" className="notice">
        {turn.notice || 'Could not save the review.'}
      </p>
    )
  if (review.action === 'compareVisits')
    return (
      <section className="pipeline-card cohorts" aria-label="Longitudinal cohort comparison">
        <header>
          Longitudinal cohorts<span>Saved reviews · Descriptive</span>
        </header>
        <VisitComparisonPanel rows={review.rows} digest={review.digest} draft={draft} />
      </section>
    )
  if (review.action === 'compareMeans')
    return <ComparisonCard review={review} draft={draft} literature={literature} />
  if (review.action === 'measure' || review.action === 'runMean')
    return (
      <MeasurementCard
        review={review}
        id={turn.id}
        decide={decide}
        draft={draft}
        compare={compare}
        expired={expired}
      />
    )
  if (review.action === 'readiness' || review.action === 'confirm')
    return (
      <RunnerReadiness
        review={review}
        turn={turn}
        jump={jump}
        expired={expired}
        check={deadline ? decide : undefined}
      />
    )
  if (review.action === 'propose')
    return <ProjectProposalCard review={review} id={turn.id} expired={expired} decide={decide} />
  if (review.action === 'launch') {
    if (!review.result) return <p role="alert">No verified result available.</p>
    return (
      <PipelineOutput
        review={review}
        result={review.result}
        jump={jump}
        draft={draft}
        repeat={decide && draft ? () => decide({ action: 'preview' }) : undefined}
      />
    )
  }
  if (review.action !== 'preview') {
    const approved = review.action === 'approve'
    const { runner, profile, digest } = review
    return (
      <>
        <div className="pipeline-decision">
          {approved ? <Check size={19} /> : <X size={19} />}
          <div>
            <strong>
              {review.action === 'reject'
                ? 'Proposal declined'
                : approved
                  ? 'Plan approved'
                  : 'Plan declined'}
              {runner ? ' · Review recorded' : ' · No job submitted'}
            </strong>
            <p>
              Recorded {new Date(turn.created).toLocaleString()} ·{' '}
              <button className="link" onClick={() => jump(review.proposal)}>
                View original plan
              </button>
            </p>
          </div>
        </div>
        {approved && !runner && (
          <p>
            This approval saved the plan only.{' '}
            {review.availability
              ? nextStep[review.availability]
              : 'To run this sample, use Personal workspace outside a project with the runner enabled for your account.'}
          </p>
        )}
        {review.action === 'approve' &&
          runner &&
          profile &&
          decide &&
          (expired ? (
            <p>Launch window closed. Request a new /pipeline plan.</p>
          ) : (
            <section className="pipeline-card" aria-label="Confirm local launch">
              <header>
                <GitBranch size={17} /> Local pilot · Podman{' '}
                <span>
                  {runner.attempt && review.limit
                    ? 'Attempt ' + runner.attempt + ' of ' + review.limit
                    : 'One run'}
                </span>
              </header>
              <h3>Run the synthetic workflow?</h3>
              <p>
                Start a disposable Slurm node for the Week 8 example, then check the result against
                a separate calculation. No chat messages or uploads go to the runner.
              </p>
              <div className="pipeline-input">
                <strong>1 CPU</strong>
                <span>512 MiB per container</span>
                <span>120 s Slurm limit</span>
                <span>Private network</span>
              </div>
              <details>
                <summary>Image IDs and limits · {runner.architecture}</summary>
                <p>
                  Slurm <code>{runner.image}</code>
                </p>
                <p>
                  Nextflow <code>{runner.workflow}</code>
                </p>
                <p>
                  Reference <code>{runner.reference}</code>
                </p>
                <p>Slurm options</p>
                <code>{runner.limits.join(' ')}</code>
              </details>
              <footer>
                <div>
                  <button
                    className="primary"
                    onClick={() => decide({ action: 'launch', approval: turn.id, profile, digest })}
                  >
                    Run synthetic workflow
                  </button>
                  <small>
                    Launch by{' '}
                    {new Date(expiry).toLocaleTimeString([], {
                      hour: 'numeric',
                      minute: '2-digit',
                    })}
                  </small>
                </div>
              </footer>
            </section>
          ))}
      </>
    )
  }
  const { spec, digest } = review
  const { input, method } = spec
  const availability = review.availability
  const icons = [Table2, Sigma, ChartColumn]
  function choose(action: PipelineDecision['action']) {
    decide?.({ action, proposal: turn.id, digest })
  }
  return (
    <section className="pipeline-card" aria-label="Nextflow workflow review">
      <header>
        <GitBranch size={17} />
        Nextflow · Synthetic workflow{' '}
        <span>
          {!decide || expired
            ? 'Saved plan'
            : availability === 'ready'
              ? 'Runner available'
              : 'Review only'}
        </span>
      </header>
      <h3>{spec.title}</h3>
      {availability && decide && !expired && (
        <p>
          {review.attempt && review.limit && (
            <strong>
              Attempt {review.attempt} of {review.limit} ·{' '}
            </strong>
          )}
          {nextStep[availability]}
        </p>
      )}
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
      {decide && !expired && availability === 'ready' ? (
        <footer>
          <p>Approval saves your decision in chat. It does not start the workflow.</p>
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
            : 'Preview only. Use /pipeline to check current options.'}
        </small>
      )}
    </section>
  )
}

function PipelineOutput({
  review,
  result,
  repeat,
  jump,
  draft,
}: {
  review: Extract<PipelineReview, { action: 'launch' }>
  result: PipelineResult
  repeat?: () => void
  jump: (id: string) => void
  draft?: (question: string) => void
}) {
  const { histogram, ...metrics } = result
  const png = useMemo(() => histogramPNG(histogram), [histogram])
  return (
    <section className="pipeline-card" aria-label="Verified synthetic workflow result">
      <header>
        <Check size={17} /> Nextflow · Slurm <span>Verified</span>
      </header>
      <h3>Week 8 fatigue</h3>
      <Week8Figure png={png} summary={result} />
      {review.runner.attempt && review.limit && (
        <div className="pipeline-input">
          <strong>
            Attempt {review.runner.attempt} of {review.limit}
          </strong>
          {review.runner.attempt >= review.limit ? (
            <span>Last attempt under the reviewed limit</span>
          ) : (
            repeat && (
              <button className="subtle" onClick={repeat}>
                <GitBranch size={16} />
                Review another run
              </button>
            )
          )}
        </div>
      )}
      <details>
        <summary>Run details and checksums</summary>
        <p>
          Slurm jobs {result.jobs.join(', ')}. After the planned plot interruption, Nextflow reused
          the selected scores and estimate.
        </p>
        <p>
          Session <code>{result.session}</code>
        </p>
        <p>
          Figure SHA-256 <code>{result.sha256}</code>
        </p>
        <button className="link" onClick={() => jump(review.proposal)}>
          View original plan
        </button>
      </details>
      <footer>
        <div>
          {draft && (
            <button
              className="primary"
              onClick={() =>
                draft(
                  pipelineSummary(result) +
                    '\n\nHow should I interpret the interval, and how could missing scores affect the estimate?',
                )
              }
            >
              Draft follow-up
            </button>
          )}
          <button className="subtle" onClick={() => download('week-8-fatigue.png', png)}>
            <Download />
            Save PNG
          </button>
          <button
            className="subtle"
            onClick={() =>
              download(
                'manifest.json',
                JSON.stringify(
                  {
                    format: 'solvio.synthetic-run.v1',
                    synthetic: true,
                    plan: review.digest,
                    runner: review.runner,
                    attemptLimit: review.limit,
                    profile: review.profile,
                    result: metrics,
                  },
                  null,
                  2,
                ) + '\n',
                'application/json',
              )
            }
          >
            <Download />
            Run JSON
          </button>
        </div>
      </footer>
    </section>
  )
}
