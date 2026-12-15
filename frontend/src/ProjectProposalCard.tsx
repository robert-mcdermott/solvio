import { Check, Download, GitBranch } from 'lucide-react'
import { download, type PipelineDecision, type ProjectProposal } from './api'

const stages: Record<string, string> = {
  QUARTONOTEBOOK: 'Render report',
  PLOT_DIFFERENTIAL: 'Volcano plots',
  VALIDATOR: 'Validate inputs',
  PLOT_EXPLORATORY: 'Exploratory plots',
  SHINYNGS_APP: 'Build interactive report',
  LIMMA_DIFFERENTIAL: 'Fit limma models',
  CUSTOM_MATRIXFILTER: 'Filter matrix',
  CUSTOM_FILTERDIFFERENTIALTABLE: 'Filter results',
  CSVTK_JOIN: 'Join tables',
  MAKE_REPORT_BUNDLE: 'Package report',
}

export function ProjectProposalCard({
  review,
  id,
  expired,
  decide,
}: {
  review: ProjectProposal
  id: string
  expired: boolean
  decide?: (action: PipelineDecision) => void
}) {
  const { spec, digest } = review
  const { resources: r, configuration: c } = spec
  function choose(action: 'confirm' | 'reject') {
    decide?.({ action, proposal: id, digest })
  }
  return (
    <section className="pipeline-card" aria-label="Proposed project run">
      <header>
        <GitBranch size={17} /> Project proposal{' '}
        <span>
          {review.launchEnabled && decide && !expired ? 'Runner check required' : 'Review only'}
        </span>
      </header>
      <h3>
        {c.pipeline} {c.version}
      </h3>
      {decide && !expired && review.launchEnabled !== undefined && (
        <p>
          {review.launchEnabled
            ? 'Confirm the proposal and check runner readiness. You will authorize the launch separately.'
            : review.launchPaused
              ? 'Project launches are paused by the administrator. You can still review the plan and check the runner.'
              : 'Launch is disabled for this account or lab. You can review the plan and check the runner without starting a job.'}
        </p>
      )}
      <p>
        Compare synthetic expression in both directions. A positive log₂ fold change means higher
        expression in the first group.
      </p>
      <div className="pipeline-input">
        <strong>
          {c.features} genes · {c.samples} samples
        </strong>
        {spec.comparisons.map((label) => (
          <span key={label}>{label}</span>
        ))}
      </div>
      <p>Expected outputs · {spec.outputs.join(' · ')}</p>
      <div className="proposal-limits">
        <strong>Resource estimate</strong>
        <dl>
          <div>
            <dt>Reference time</dt>
            <dd>~{Math.round(r.referenceSeconds / 60)} min</dd>
          </div>
          <div>
            <dt>Serial tasks</dt>
            <dd>{r.tasks}</dd>
          </div>
          <div>
            <dt>Per task</dt>
            <dd>
              {r.cpusPerTask} CPU · {r.memoryGiBPerTask} GiB
            </dd>
          </div>
          <div>
            <dt>Task timeout</dt>
            <dd>{r.timeoutMinutesPerTask} min</dd>
          </div>
        </dl>
        <small>
          Reference time adds up the tasks in one verified run. CPU and memory are limits. Total
          runtime depends on setup, scheduling and hardware.
        </small>
      </div>
      <details>
        <summary>Task timings and configuration</summary>
        <p>Measured task time · {r.referenceSeconds} s total</p>
        <div className="proposal-stages">
          {r.stages.map((stage) => (
            <div key={stage.name}>
              <span>
                {stages[stage.name] ?? stage.name}
                {stage.tasks > 1 ? ' × ' + stage.tasks : ''}
              </span>
              <span aria-hidden="true">
                <i style={{ width: (100 * stage.seconds) / r.stages[0].seconds + '%' }} />
              </span>
              <span>{stage.seconds} s</span>
            </div>
          ))}
        </div>
        <p>
          Nextflow {c.nextflow} · {c.profile} · Task networking disabled
        </p>
        <p>
          BH ≤ {c.thresholds.maxBH} · |log₂ FC| ≥ {c.thresholds.minAbsLogFC}
        </p>
        <p>Adaptations · {c.adaptations.join(' · ')}</p>
        <p>
          Revision <code>{c.revision}</code>
        </p>
        <p>
          Lab configuration <code>{spec.fingerprint}</code>
        </p>
        <p>
          Proposal SHA-256 <code>{digest}</code>
        </p>
        <button
          className="subtle"
          onClick={() =>
            download(
              'solvio-proposal-' + digest.slice(0, 12) + '.json',
              JSON.stringify(review, null, 2) + '\n',
              'application/json',
            )
          }
        >
          <Download size={16} /> Download proposal JSON
        </button>
      </details>
      {decide && !expired ? (
        <footer>
          <p>
            This plan matches the lab approval. Confirm to record your decision in chat. No job will
            start.
          </p>
          <div>
            <button className="primary" onClick={() => choose('confirm')}>
              <Check size={16} /> Confirm proposal
            </button>
            <button className="subtle" onClick={() => choose('reject')}>
              Decline
            </button>
            <small>
              Review by{' '}
              {new Date(spec.expires).toLocaleTimeString([], {
                hour: 'numeric',
                minute: '2-digit',
              })}
            </small>
          </div>
        </footer>
      ) : (
        <small>
          {expired ? 'Review window closed.' : 'Saved proposal.'} Use /nfcore for a fresh review. No
          job submitted.
        </small>
      )}
    </section>
  )
}
