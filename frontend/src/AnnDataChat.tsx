import { useContext, useEffect, useRef, useState } from 'react'
import { Check, ChevronLeft, Download, Layers, MonitorCheck, ShieldCheck } from 'lucide-react'
import { download, request, type ResearchModel } from './api'
import { hash } from './visits'
import {
  mappingIssue,
  roles,
  suggestions,
  verifyInspection,
  type Inspection,
  type Mapping,
} from './anndata'
import { AnnDataDestination } from './SaveAnnData'
import { ResumeAnnData } from './ResumeAnnData'
import { received } from './anndataHistory'
import { CoverageReview } from './CoverageReview'
import { AnnDataPlanner, AnnotationAudit } from './AnnDataPlanner'
import {
  localIntent,
  planIssue,
  planRoles,
  scopeMapping,
  workflow,
  type Proposal,
} from './anndataPlan'
import type { WorkflowReview } from './anndataWorkflow'
import { SaveWorkflow } from './WorkflowControls'
import './anndata.css'

export function AnnDataChat({
  file,
  initial,
  model,
  reasoning,
  exit,
}: {
  file: File
  initial: string
  model?: ResearchModel
  reasoning: string
  exit: () => void
}) {
  const options = useContext(AnnDataDestination)
  const [resume, setResume] = useState(false)
  const [report, setReport] = useState<Inspection>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const active = useRef<AbortController | null>(null)
  useEffect(() => () => active.current?.abort(), [])

  async function inspect() {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    setError('')
    try {
      const data = await file.arrayBuffer()
      const fingerprint = await hash(data)
      const response = await request('analysis/anndata', 'POST', data, controller.signal)
      setReport(received(verifyInspection(await response.json(), fingerprint), response))
    } catch (e) {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : 'Inspection failed.')
    } finally {
      active.current = null
      setBusy(false)
    }
  }
  return (
    <div className="dataset-chat">
      <div className="dataset-bar">
        <button className="link" onClick={exit}>
          <ChevronLeft size={16} />
          Close analysis
        </button>
        <span>
          <MonitorCheck size={16} />
          Local Podman · Review before saving
        </span>
      </div>
      <div className="transcript">
        <div className="line-length dataset-body ad-review">
          <div className="dataset-badge">
            <span>
              <Layers size={22} />
            </span>
            <div>
              <strong>{file.name}</strong>
              <small>AnnData · {file.size.toLocaleString()} bytes</small>
            </div>
          </div>
          {resume && options ? (
            <ResumeAnnData file={file} options={options} back={() => setResume(false)} />
          ) : report ? (
            <Inventory
              report={report}
              file={file}
              initial={initial}
              model={model}
              reasoning={reasoning}
            />
          ) : (
            <>
              <h2>Inspect this AnnData file?</h2>
              <p>
                Check matrix dimensions, layers and observation annotations. A donor is the
                individual a specimen came from. One participant can contribute several blood or
                tissue samples, each with many measured cells.
              </p>
              <div className="ad-notice">
                <strong>
                  <ShieldCheck size={17} />
                  Public or synthetic data only
                </strong>
                <p>
                  Approval sends the complete file to this Solvio server and its local Podman runner
                  for a read-only inspection. The container has no network access. No model receives
                  your file or question.
                </p>
                <small>
                  The file and inventory stay out of chat history. After a check, you can save a
                  summary or chart in this conversation. Review labels and small groups first.
                </small>
              </div>
              <button className="primary" onClick={inspect} disabled={busy}>
                {busy ? 'Inspecting in Podman…' : 'Approve & inspect in Podman'}
              </button>
              {!!options?.ws.projects.length && (
                <div className="ad-notice">
                  <strong>Already reviewed this file?</strong>
                  <p>
                    Continue from a saved donor summary to compare two visits. Solvio checks your
                    original file in this browser before asking for approval.
                  </p>
                  <button className="subtle" onClick={() => setResume(true)} disabled={busy}>
                    Resume from project
                  </button>
                </div>
              )}
              {busy && <p role="status">Checking the image, file fingerprint and annotations…</p>}
              {error && <p role="alert">{error}</p>}
            </>
          )}
        </div>
      </div>
    </div>
  )
}

function Inventory({
  report,
  file,
  initial,
  model,
  reasoning,
}: {
  report: Inspection
  file: File
  initial: string
  model?: ResearchModel
  reasoning: string
}) {
  const { observations, variables, fields, layers, X, sha256 } = report.inventory
  const names = Object.keys(fields)
  const [selection, setMapping] = useState(() => suggestions(report))
  const [question, edit] = useState(initial)
  const [proposal, setProposal] = useState<Proposal | undefined>(() => {
    const intent = initial.length <= 2000 && localIntent(initial)
    return intent ? { intent, source: 'Browser rules' } : undefined
  })
  const { measurement, ...manual } = selection
  const mapping: Mapping = proposal ? scopeMapping(selection, proposal.intent) : manual
  const annotationOnly = proposal?.intent.groupBy === 'none'
  const [confirmed, setConfirmed] = useState(false)
  const [revision, setRevision] = useState(0)
  const [savedFields, setSavedFields] = useState<WorkflowReview['fields']>([])
  function reviewPlan(next?: Proposal, loaded?: WorkflowReview) {
    setRevision((value) => value + 1)
    setConfirmed(false)
    if (loaded) {
      edit('')
      setMapping(loaded.mapping)
      setSavedFields(loaded.fields)
    } else if (proposal?.reusedWorkflowSha256 && !next?.reusedWorkflowSha256) {
      setMapping(suggestions(report))
      setSavedFields([])
    } else if (measurement && !next?.intent.steps.includes('donor_summary')) setMapping(manual)
    setProposal(next)
  }
  const issue = proposal
    ? planIssue(report, mapping, proposal.intent)
    : mappingIssue(report, mapping)
  const donor = fields[mapping.donor]
  const exportData = () =>
    download(
      confirmed ? 'solvio-anndata-review.json' : 'solvio-anndata-inventory.json',
      JSON.stringify(
        confirmed
          ? {
              schema: 'solvio.anndata.review.v1',
              report,
              mapping,
              workflow: proposal ? workflow(proposal) : undefined,
            }
          : report,
        null,
        2,
      ),
      'application/json',
    )
  return (
    <>
      <h2>AnnData inventory</h2>
      <div className="ad-stats">
        {(
          [
            ['Observations', observations],
            ['Variables', variables],
            ['Layers', Object.keys(layers).length],
            ['Annotations', names.length],
          ] as const
        ).map(([label, n]) => (
          <div key={label}>
            <strong>{n.toLocaleString()}</strong>
            <small>{label}</small>
          </div>
        ))}
      </div>
      <div className="dataset-columns">
        <span>
          X · {X ? X.storage.toUpperCase() + ' · ' + (X.units || 'units unknown') : 'absent'}
        </span>
        {Object.entries(layers).map(([k, v]) => (
          <span key={k}>
            layers/{k} · {v.storage.toUpperCase()} · {v.units || 'units unknown'}
          </span>
        ))}
      </div>
      <AnnDataPlanner
        model={model}
        reasoning={reasoning}
        question={question}
        edit={edit}
        proposal={proposal}
        initialUnsupported={!!initial.trim() && !proposal}
        report={report}
        apply={(review) => reviewPlan(review.proposal, review)}
        change={reviewPlan}
      />
      {annotationOnly && proposal && (
        <AnnotationAudit mapping={mapping} key={revision} report={report} proposal={proposal} />
      )}
      {names.length ? (
        <>
          <h3>Observation coverage</h3>
          <div className="ad-table">
            <table>
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Recorded</th>
                  <th>Missing</th>
                  <th>Distinct</th>
                  <th>Repeated</th>
                </tr>
              </thead>
              <tbody>
                {names.map((name) => {
                  const { missing, distinct, units } = fields[name]
                  const n = observations - missing
                  return (
                    <tr key={name}>
                      <th scope="row">
                        {name}
                        {units && <small>{units}</small>}
                      </th>
                      <td>
                        <progress aria-label={name + ' recorded'} value={n} max={observations} />
                        {n.toLocaleString()}
                      </td>
                      <td>{missing.toLocaleString()}</td>
                      <td>{distinct.toLocaleString()}</td>
                      <td>{(n - distinct).toLocaleString()}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <small>
            The Repeated column counts observations beyond the first for each recorded value.
            Missing values are excluded.
          </small>
          {!annotationOnly && (
            <>
              <h3>Review field mappings</h3>
              <p>
                Use the same <b>donor ID</b> for a participant across visits. A <b>sample ID</b>
                identifies a particular specimen, such as one blood draw. Each observation may
                represent a single cell. Check what each row represents in this dataset.
              </p>
              <p>
                {proposal?.reusedWorkflowSha256
                  ? 'Check the saved field names and units against this study. Choose replacements for any unmatched fields.'
                  : 'Suggestions use column names. Check them against the study design. Leave uncertain roles unmapped.'}
              </p>
              <div className="ad-mapping">
                {(proposal ? planRoles(proposal.intent) : roles).map((role) => (
                  <label key={role}>
                    {role === 'donor'
                      ? 'Donor (participant)'
                      : role[0].toUpperCase() + role.slice(1)}
                    <select
                      aria-label={
                        role === 'donor'
                          ? 'Donor (participant)'
                          : role[0].toUpperCase() + role.slice(1)
                      }
                      value={mapping[role] ?? ''}
                      onChange={(e) => {
                        setMapping({ ...selection, [role]: e.target.value })
                        if (proposal?.reusedWorkflowSha256)
                          setProposal({ ...proposal, edited: true })
                        setConfirmed(false)
                      }}
                    >
                      <option value="">Unmapped</option>
                      {names
                        .filter((name) => role !== 'measurement' || fields[name].numeric)
                        .map((name) => (
                          <option
                            key={name}
                            disabled={
                              !fields[name].distinct ||
                              (role === 'measurement' && roles.some((r) => mapping[r] === name))
                            }
                            value={name}
                          >
                            {name}
                            {fields[name].units && ' · ' + fields[name].units}
                          </option>
                        ))}
                    </select>
                    {savedFields
                      .filter((field) => field.role === role && field.issue)
                      .map(({ name, units, issue }) => (
                        <small key={role}>
                          Saved as {name}
                          {units && ' · ' + units}. {issue}.
                        </small>
                      ))}
                    {role === 'measurement' && (
                      <small>
                        Choose a measured quantity. Avoid identifiers and category codes. Confirm
                        units before running.
                      </small>
                    )}
                    {role !== 'measurement' && report.candidates[role].length > 1 && (
                      <small>Multiple matches · {report.candidates[role].join(', ')}</small>
                    )}
                  </label>
                ))}
              </div>
              <p>
                {donor ? (
                  <>
                    {donor.distinct.toLocaleString()} distinct donor IDs across{' '}
                    {(observations - donor.missing).toLocaleString()} annotated observations.{' '}
                  </>
                ) : (
                  'No donor field selected. '
                )}
                Observation counts alone cannot establish independent samples or paired visits.
              </p>
              {issue && <p role="status">{issue}</p>}
            </>
          )}
        </>
      ) : (
        <p>
          No observation annotations recorded. Donors and visits cannot be identified from these
          dimensions.
        </p>
      )}
      <div className="ad-actions">
        {!!names.length && !annotationOnly && (
          <button
            className="primary"
            disabled={!!issue || confirmed}
            onClick={() => setConfirmed(true)}
          >
            {confirmed && <Check size={16} />}
            {confirmed ? 'Mapping confirmed' : 'Confirm mapping'}
          </button>
        )}
        <button className="subtle" onClick={exportData}>
          <Download size={16} />
          {confirmed ? 'Download review JSON' : 'Download inventory JSON'}
        </button>
      </div>
      {confirmed && proposal && (
        <SaveWorkflow report={report} intent={proposal.intent} mapping={mapping} />
      )}
      {confirmed && (
        <CoverageReview proposal={proposal} file={file} report={report} mapping={mapping} />
      )}
      <details>
        <summary>Verified input and environment</summary>
        <p>Input SHA-256 · {sha256}</p>
        <p>
          Python {report.environment.python} · h5py {report.environment.h5py} · NumPy{' '}
          {report.environment.numpy}
        </p>
        <p>Podman image · {report.image}</p>
      </details>
    </>
  )
}
