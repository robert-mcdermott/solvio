import { useState } from 'react'
import { Download, ShieldCheck } from 'lucide-react'
import { download } from './api'

export type PipelinePin = {
  pipeline: string
  version: string
  revision: string
  profile: string
  fingerprint: string
}

type Configuration = {
  nextflow: string
  features: number
  samples: number
  thresholds: { maxBH: number; minAbsLogFC: number }
  adaptations: string[]
  images: Record<string, string>
  configSHA256: string
  workflowSHA256: string
}

export type PipelineReview = {
  available: { pin: PipelinePin; configuration: Configuration; approved: boolean }[]
  inactive: PipelinePin[]
  notice: string
}

type Controls = { working: boolean; save: (data: unknown) => Promise<boolean> }

function Profile({
  pin,
  configuration,
  approved,
  working,
  save,
}: Controls & { pin: PipelinePin; configuration?: Configuration; approved: boolean }) {
  const [confirm, setConfirm] = useState(false)
  const status = !configuration ? 'Inactive' : approved ? 'Approved' : 'Awaiting review'
  const action = approved ? 'Revoke approval' : 'Approve configuration'
  return (
    <section className="lab-profile" aria-label={pin.pipeline + ' ' + pin.version}>
      <header>
        <strong>
          {pin.pipeline} {pin.version}
        </strong>
        <span>
          {approved && configuration && <ShieldCheck size={15} />}
          {status}
        </span>
      </header>
      <dl>
        <dt>Profile</dt>
        <dd>{pin.profile}</dd>
        <dt>Revision</dt>
        <dd>
          <code>{pin.revision}</code>
        </dd>
        {configuration && (
          <>
            <dt>Scope</dt>
            <dd>
              {configuration.features} synthetic genes · {configuration.samples} samples
            </dd>
            <dt>Thresholds</dt>
            <dd>
              BH ≤ {configuration.thresholds.maxBH} · |log₂ FC| ≥{' '}
              {configuration.thresholds.minAbsLogFC}
            </dd>
            <dt>Runtime</dt>
            <dd>
              Nextflow {configuration.nextflow} ·{' '}
              {new Set(Object.values(configuration.images)).size} pinned images
            </dd>
          </>
        )}
      </dl>
      {configuration ? (
        <small>Adaptations · {configuration.adaptations.join(' · ')}</small>
      ) : (
        <small>
          The matching release or configuration is unavailable. Revoke it to prevent reuse if the
          exact configuration returns.
        </small>
      )}
      <details>
        <summary>Configuration details</summary>
        <small>Approval fingerprint</small>
        <code>{pin.fingerprint}</code>
        {configuration && (
          <>
            <small>Workflow SHA-256</small>
            <code>{configuration.workflowSHA256}</code>
            <small>Configuration SHA-256</small>
            <code>{configuration.configSHA256}</code>
            <button
              className="subtle"
              disabled={working}
              onClick={() =>
                download(
                  'solvio-configuration-' + pin.fingerprint.slice(0, 12) + '.json',
                  JSON.stringify({ pin, configuration }, null, 2) + '\n',
                  'application/json',
                )
              }
            >
              <Download size={15} /> Configuration JSON
            </button>
          </>
        )}
      </details>
      {confirm ? (
        <div className="notice">
          <p>
            {approved
              ? 'Revoke this lab approval? Existing plots and saved comparisons will remain available.'
              : 'Approve this exact synthetic configuration for the lab? Other revisions, settings and researcher data remain outside this approval.'}
          </p>
          <div className="row">
            <button
              className={approved ? 'danger' : 'primary'}
              disabled={working}
              onClick={() =>
                save({
                  action: 'pipeline',
                  decision: approved ? 'revoke' : 'approve',
                  fingerprint: pin.fingerprint,
                })
              }
            >
              {approved ? 'Confirm revocation' : 'Confirm approval'}
            </button>
            <button disabled={working} onClick={() => setConfirm(false)}>
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          className={approved ? 'subtle' : 'primary'}
          disabled={working}
          onClick={() => setConfirm(true)}
        >
          {action}
        </button>
      )}
    </section>
  )
}

export function LabPipelines({ review, ...controls }: Controls & { review: PipelineReview }) {
  return (
    <div className="stack">
      <h3>Pipeline approvals</h3>
      <p>
        Review tested configurations for this lab. Members can see approval status in{' '}
        <code>/nfcore</code>. Execution remains disabled.
      </p>
      {review.notice && <p className="notice">{review.notice}</p>}
      {review.available.map((item) => (
        <Profile key={item.pin.fingerprint} {...item} {...controls} />
      ))}
      {review.inactive.map((pin) => (
        <Profile key={pin.fingerprint} pin={pin} approved {...controls} />
      ))}
      <small>Each decision is recorded in Activity. A release change requires a new review.</small>
    </div>
  )
}
