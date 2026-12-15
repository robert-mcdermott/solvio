import { engineName, type EngineProfile } from './runner'
import './run-recovery.css'

export type Recovery = {
  failure?: string
  stage?: 'estimate' | 'histogram' | 'resume_histogram'
  canRetry?: boolean
  retryOf?: string
}

const reasons: Record<string, string> = {
  runner:
    'The local runner could not finish the container job. Check that the container engine is running and the image is still available.',
  timeout: 'The local runner reached its time limit. Check the machine load before retrying.',
  validation:
    'The job or its output did not pass verification. Check the selected image and program before retrying.',
  changed:
    'The approved runner profile is no longer available. Check the replacement image before approving it.',
  interrupted: 'The runner stopped before completing the run.',
  expired: 'The job waited too long in the queue. Check for other active jobs.',
}

export function RunRecovery({ run }: { run: Recovery }) {
  if (!run.failure) return null
  return (
    <section className="recovery" role="status">
      <strong>{run.retryOf ? 'Retry stopped' : 'Run stopped'}</strong>
      {run.stage === 'histogram' && run.canRetry && (
        <p>
          The bootstrap calculation was saved. Retry with the same environment to render just the
          histogram. Changing environments starts a new calculation.
        </p>
      )}
      <p>
        {Object.hasOwn(reasons, run.failure)
          ? reasons[run.failure]
          : 'The local run ended without a verified result.'}
      </p>
      <p>
        {run.canRetry
          ? 'One retry is available after a new review. Nothing runs automatically.'
          : 'The retry for this run has already been used.'}
      </p>
    </section>
  )
}

type Image = EngineProfile & {
  image: string
  profile: string
  python: string
  libraries?: Record<string, string>
  environment?: unknown
}
export function RetryReview({ prior, current }: { prior: Image; current: Image }) {
  const previous = prior.libraries ?? {}
  const selected = current.libraries ?? {}
  const changed = Object.keys({ ...previous, ...selected }).filter(
    (name) => previous[name] !== selected[name],
  )
  return (
    <div className="retry-review">
      <strong>Retry · Same program and inputs</strong>
      {prior.profile === current.profile ? (
        <span>Same offline environment</span>
      ) : (
        <>
          <div>
            Previous · {engineName(prior)} · Python {prior.python} · Image{' '}
            {prior.image.slice(0, 12)}…
          </div>
          <div>
            Selected · {engineName(current)} · Python {current.python} · Image{' '}
            {current.image.slice(0, 12)}…
          </div>
          {changed.map((name) => (
            <div key={name}>
              {name} · {previous[name] ?? 'absent'} → {selected[name] ?? 'absent'}
            </div>
          ))}
          {!!prior.environment !== !!current.environment && (
            <div>
              {current.environment
                ? 'Adds the Seaborn histogram.'
                : 'Removes the Seaborn histogram.'}
            </div>
          )}
        </>
      )}
    </div>
  )
}
