import { useEffect, useState } from 'react'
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

function Launch({ until, submit }: { until: string; submit: () => void }) {
  const [confirming, confirm] = useState(false)
  const end = Date.parse(until)
  const [stale, setStale] = useState(end <= Date.now())
  useEffect(() => {
    const timer = window.setTimeout(() => setStale(true), Math.max(0, end - Date.now()))
    return () => window.clearTimeout(timer)
  }, [end])
  if (stale) return <p>Launch window closed. Check again to refresh availability.</p>
  return (
    <section className="launch-confirm" aria-label="One-time authorization">
      <strong>Run the synthetic comparison once?</strong>
      <p>
        14 tasks in local Podman, one at a time. Each task can use 1 CPU and 2 GiB of memory. The
        reference run took about 12 minutes.
      </p>
      {confirming && (
        <p>
          Solvio will recheck access and resources, then start Nextflow. Only the fixed synthetic
          inputs will run. This authorization expires at {new Date(end).toLocaleTimeString()}.
        </p>
      )}
      <div className="pipeline-input">
        {confirming ? (
          <>
            <button className="primary" onClick={submit}>
              Authorize and run once
            </button>
            <button className="subtle" onClick={() => confirm(false)}>
              Cancel
            </button>
          </>
        ) : (
          <button className="primary" onClick={() => confirm(true)}>
            Review launch
          </button>
        )}
      </div>
    </section>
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
        <Server size={17} /> Runner readiness{' '}
        <span>{review.launchUntil ? 'Local Podman' : 'Read only'}</span>
      </header>
      <h3>{titles[result.status]}</h3>
      <small>
        Checked {new Date(result.checked).toLocaleString()} · {link}
      </small>
      <Findings result={result} />
      {result.status === 'passed' && !review.launchUntil && (
        <p>
          {review.launchPaused
            ? 'Checks passed. Project launches are paused by the administrator. Check again once launches resume.'
            : 'These checks passed in read-only mode. Launch requires both an enabled account and a launch-capable runner.'}
        </p>
      )}
      {check && !expired && result.status === 'passed' && review.launchUntil && (
        <Launch
          until={review.launchUntil}
          submit={() => check({ action: 'execute', after: turn.id, digest: review.digest })}
        />
      )}
      <footer>
        <small>This check reserved no capacity and submitted no job.</small>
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
