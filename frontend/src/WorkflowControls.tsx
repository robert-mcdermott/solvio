import { useState } from 'react'
import { FileDown, FolderOpen } from 'lucide-react'
import { Modal } from './Dialogs'
import { download } from './api'
import type { Inspection, Mapping } from './anndata'
import { stepNames, type Intent } from './anndataPlan'
import { readWorkflow, saveWorkflow, type WorkflowReview } from './anndataWorkflow'

export function SaveWorkflow({
  report,
  intent,
  mapping,
}: {
  report: Inspection
  intent: Intent
  mapping: Mapping
}) {
  return (
    <div className="ad-save">
      <button
        className="subtle"
        onClick={() =>
          download(
            'solvio-anndata-workflow.json',
            saveWorkflow(report, intent, mapping),
            'application/json',
          )
        }
      >
        <FileDown size={16} /> Save workflow
      </button>
      <small>
        Reusable JSON with checks, mapped field names, units and runner versions. Excludes data
        values, questions, results and approvals.{' '}
        {intent.steps.includes('paired_change') &&
          'Choose both visit labels again when reusing this workflow.'}
      </small>
    </div>
  )
}

export function LoadWorkflow({
  report,
  apply,
}: {
  report: Inspection
  apply: (review: WorkflowReview) => void
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button className="link" onClick={() => setOpen(true)}>
        <FolderOpen size={16} /> Load workflow
      </button>
      {open && <WorkflowDialog report={report} close={() => setOpen(false)} apply={apply} />}
    </>
  )
}

function WorkflowDialog({
  report,
  apply,
  close,
}: {
  report: Inspection
  apply: (review: WorkflowReview) => void
  close: () => void
}) {
  const [review, setReview] = useState<WorkflowReview>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function inspect(file?: File) {
    setError('')
    setReview(undefined)
    if (!file) return
    setBusy(true)
    try {
      setReview(await readWorkflow(file, report))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to read this workflow.')
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Reuse an AnnData workflow" close={close}>
      <div className="ad-load">
        <p>
          Choose a file from <strong>Save workflow</strong> to check it in this tab.
        </p>
        <input
          type="file"
          aria-label="Workflow JSON"
          accept=".json,application/json"
          disabled={busy}
          onChange={(e) => inspect(e.target.files?.[0])}
        />
        {error && <p role="alert">{error}</p>}
        {review && (
          <>
            <h3>Review saved steps</h3>
            <ol>
              {review.proposal.intent.steps.map((s) => (
                <li key={s}>{stepNames[s]}</li>
              ))}
            </ol>
            <p>Image, script and dependency lock match this inspection.</p>
            {review.fields.length > 0 && (
              <>
                <div className="ad-table">
                  <table>
                    <thead>
                      <tr>
                        <th>Role</th>
                        <th>Saved field</th>
                        <th>Current file</th>
                      </tr>
                    </thead>
                    <tbody>
                      {review.fields.map(({ role, name, units, issue }) => (
                        <tr key={role}>
                          <th scope="row">{role}</th>
                          <td>
                            {name}
                            {units && ' · ' + units}
                          </td>
                          <td>{issue ? <strong>{issue}</strong> : 'Match'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
            <small>
              Applying replaces the current question, plan and temporary results. All checks require
              fresh approval.
            </small>
          </>
        )}
        <div className="ad-actions">
          <button className="link" onClick={close}>
            Cancel
          </button>
          <button
            className="primary"
            disabled={!review || busy}
            onClick={() => {
              if (review) {
                apply(review)
                close()
              }
            }}
          >
            Apply for review
          </button>
        </div>
      </div>
    </Modal>
  )
}
