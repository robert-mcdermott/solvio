import { useEffect, useState } from 'react'
import { api } from './api'
import { Modal } from './Dialogs'
import { CoverageResults } from './CoverageReview'
import { AnnotationResults } from './AnnDataPlanner'
import { SaveWorkflow } from './WorkflowControls'
import { compareRuns, unmapped, type AnnDataItem, type Summary } from './anndataHistory'
import { missingness, stepNames } from './anndataPlan'
import { verifyCoverage } from './anndata'

export async function loadSummary(project: string, item: AnnDataItem) {
  const data = await api<Summary>('projects/' + project + '/artifacts/' + item.id)
  if (data.coverage) verifyCoverage(data.coverage, data.report, data.coverage.plan.mapping)
  return data
}

export function AnnDataHistory({
  project,
  item,
  items,
  data,
  close,
}: {
  project: string
  item: AnnDataItem
  items: AnnDataItem[]
  data: Summary
  close: () => void
}) {
  const [other, setOther] = useState<AnnDataItem>()
  const [second, setSecond] = useState<Summary>()
  const [error, setError] = useState('')
  useEffect(() => {
    if (!other) return
    let active = true
    loadSummary(project, other)
      .then((result) => {
        if (active) setSecond(result)
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
    return () => {
      active = false
    }
  }, [other, project])
  const { report, coverage, proposal } = data
  const comparison = second && compareRuns(data, second)
  const stamp = (entry: AnnDataItem) => new Date(entry.created).toLocaleString()
  return (
    <Modal title={item.title} close={close}>
      <section className="ad-review ad-history">
        <small>
          AnnData · Saved {stamp(item)} · {item.rows.toLocaleString()} observations
        </small>
        <p>
          This review uses saved aggregate results. Solvio didn’t store the original file in this
          project.
        </p>
        {items.length > 1 && (
          <label>
            Compare with
            <select
              value={other?.id ?? ''}
              onChange={(e) => {
                setError('')
                setSecond(undefined)
                setOther(items.find((x) => x.id === e.target.value))
              }}
            >
              <option value="">Choose another review</option>
              {items
                .filter((x) => x.id !== item.id)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.title} · {stamp(x)}
                  </option>
                ))}
            </select>
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        {other && !second && !error && <p role="status">Loading comparison…</p>}
        {comparison && other && (
          <div className="ad-notice">
            <strong>
              {comparison.sameInput ? 'Same input' : 'Different inputs'} ·{' '}
              {comparison.sameImage ? 'Same image' : 'Different images'} ·{' '}
              {comparison.sameSteps ? 'Same checks' : 'Different checks'} ·{' '}
              {comparison.sameMapping ? 'Same fields and units' : 'Fields or units differ'}
            </strong>
            <p>
              Compare mappings, units and study schedules before interpreting counts. No groups or
              donors are matched between files.
            </p>
            <div className="ad-table">
              <table aria-label="Saved review comparison">
                <thead>
                  <tr>
                    <th>Measure</th>
                    <th>
                      {item.title}
                      <small>{stamp(item)}</small>
                    </th>
                    <th>
                      {other.title}
                      <small>{stamp(other)}</small>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {comparison.rows.map((row) => (
                    <tr key={row.label} className={row.mappingChanged ? 'ad-changed' : undefined}>
                      <th scope="row">{row.label}</th>
                      <td>{row.left.toLocaleString()}</td>
                      <td>{row.right.toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <small>
              — indicates a field or check was not used. Fingerprints show the first 12 characters.
            </small>
          </div>
        )}
        <details>
          <summary>Workflow and provenance</summary>
          <p>
            {proposal.source}
            {proposal.edited ? ' · Edited' : ''}
          </p>
          <ol>
            {proposal.intent.steps.map((step) => (
              <li key={step}>{stepNames[step]}</li>
            ))}
          </ol>
          <p>Input SHA-256 · {report.inventory.sha256}</p>
          <p>Image · {report.image}</p>
          {proposal.reusedWorkflowSha256 && (
            <p>Imported workflow SHA-256 · {proposal.reusedWorkflowSha256}</p>
          )}
        </details>
        {coverage ? (
          <>
            <CoverageResults
              data={coverage}
              report={report}
              proposal={proposal}
              savedMetric={data.metric}
            />
            <SaveWorkflow
              report={report}
              intent={proposal.intent}
              mapping={coverage.plan.mapping}
            />
          </>
        ) : (
          <AnnotationResults
            report={report}
            proposal={proposal}
            rows={missingness(report)}
            mapping={unmapped}
          />
        )}
      </section>
    </Modal>
  )
}
