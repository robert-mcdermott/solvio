import { Check, Server } from 'lucide-react'
import {
  download,
  type PipelineChoice,
  type PipelineDecision,
  type PipelineReview,
  type Readiness,
  type Turn,
} from './api'

const titles = {
  passed: 'Checks passed',
  review: 'Needs review',
  blocked: 'Checks blocked',
  invalid: 'Invalid runner response',
  unavailable: 'Runner unavailable',
  busy: 'Runner busy',
}

function Findings({ result }: { result: Readiness }) {
  if (!('checks' in result))
    return (
      <p>
        {result.status === 'busy'
          ? 'A check is already running. Try again shortly.'
          : result.status === 'unavailable'
            ? 'Ask the operator to check the private readiness service and try again.'
            : 'Solvio could not verify the response. Ask the operator to check the service version.'}
      </p>
    )
  const { host, checks } = result
  const labels = {
    java: 'Java 21',
    nextflow: 'Nextflow ' + result.nextflow,
    plugin: 'nf-schema ' + result.schema,
    workflow: 'Workflow hashes',
    configuration: 'Configuration and inputs',
    isolation: 'Podman isolation',
    images: 'Images · ' + result.matched + ' of ' + result.requiredImages,
    cpu: 'CPU · ' + result.requiredCpus + ' required',
    memory: 'RAM · ' + result.requiredMiB + ' MiB required',
  }
  return (
    <>
      {host ? (
        <div className="pipeline-input">
          <strong>{host.architecture}</strong>
          <span>{host.cpus} CPUs</span>
          <span>
            {host.freeMiB} of {host.totalMiB} MiB free
          </span>
        </div>
      ) : (
        <p>Could not inspect Podman. Check the configured connection.</p>
      )}
      <dl>
        {Object.entries(checks).map(([key, ok]) => (
          <div key={key}>
            <dt>{labels[key as keyof typeof labels]}</dt>
            <dd>
              {ok
                ? 'Passed'
                : key === 'memory' && host && host.totalMiB >= result.requiredMiB
                  ? 'Review free RAM'
                  : 'Unmet or unverified'}
            </dd>
          </div>
        ))}
      </dl>
      {host && host.architecture !== 'amd64' && (
        <p>The images require AMD64. This check cannot verify emulation on this host.</p>
      )}
      {host && !checks.memory && (
        <p>
          {host.totalMiB < result.requiredMiB
            ? 'Total memory is below the task limit.'
            : 'Free memory is below the task limit. The reading excludes reclaimable cache.'}
        </p>
      )}
      {!checks.isolation && host && (
        <p>Use rootless Podman with seccomp and cgroups v2. Image inspection was skipped.</p>
      )}
    </>
  )
}

export function RunnerReadiness({
  review,
  turn,
  jump,
  expired,
  check,
}: {
  review: PipelineDecision | Extract<PipelineReview, { action: 'readiness' }>
  turn: Turn
  jump: (id: string) => void
  expired: boolean
  check?: (choice: PipelineChoice) => void
}) {
  const link = (
    <button className="link" onClick={() => jump(review.proposal)}>
      View original plan
    </button>
  )
  const action =
    check &&
    (expired ? (
      <p>Review window closed. Start a new proposal with /nfcore.</p>
    ) : (
      <button
        className="subtle"
        onClick={() => check({ action: 'readiness', after: turn.id, digest: review.digest })}
      >
        <Server size={15} />
        {review.action === 'confirm' ? 'Check runner readiness' : 'Check again'}
      </button>
    ))
  if (review.action !== 'readiness')
    return (
      <div className="pipeline-decision">
        <Check size={19} />
        <div>
          <strong>Proposal confirmed · No job submitted</strong>
          <p>
            Recorded {new Date(turn.created).toLocaleString()} · {link}
          </p>
          {action}
        </div>
      </div>
    )
  const result = review.readiness
  if (!result) return <p role="alert">No readiness report available.</p>
  return (
    <section className="pipeline-card runner-check" aria-label="Runner readiness">
      <header>
        <Server size={17} /> Runner readiness <span>Read only</span>
      </header>
      <h3>{titles[result.status]}</h3>
      <small>
        Checked {new Date(result.checked).toLocaleString()} · {link}
      </small>
      <Findings result={result} />
      <footer>
        <small>No capacity reserved or job submitted.</small>
        <div>
          {action}
          <button
            className="subtle"
            onClick={() =>
              download(
                'runner-readiness.json',
                new Blob([JSON.stringify(review, null, 2)], { type: 'application/json' }),
              )
            }
          >
            Download check JSON
          </button>
        </div>
      </footer>
    </section>
  )
}
