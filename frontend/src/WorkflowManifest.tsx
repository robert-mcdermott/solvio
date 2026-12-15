import { useRef, useState } from 'react'
import { FileJson, Download } from 'lucide-react'
import { download } from './api'
import type { Dataset } from './dataset'
import { id, operations } from './dataPlans'
import type { WorkflowDraft, WorkflowPlan, WorkflowResults } from './tableWorkflow'
import { matchHeaders, remapWorkflow, type Mapping } from './workflowHistory'
import { readManifest, tableManifest, checkManifest, type TableManifest } from './tableManifest'
import { ColumnMapping, description } from './WorkflowReview'

declare const __TABLE_ENGINE__: string

export function ImportWorkflow({
  table,
  open,
}: {
  table: Dataset
  open: (draft: WorkflowDraft) => void
}) {
  const picker = useRef<HTMLInputElement>(null)
  const [source, setSource] = useState<TableManifest>()
  const [mapping, setMapping] = useState<Mapping>({})
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  async function choose(file: File) {
    wait(true)
    fail('')
    setSource(undefined)
    try {
      if (!table.sha256) throw Error('Use HTTPS or localhost to check the table fingerprint.')
      const manifest = await readManifest(file, __TABLE_ENGINE__)
      setMapping(matchHeaders(manifest, table))
      setSource(manifest)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const same = source?.input === table.sha256
  let issue = ''
  let plan: WorkflowPlan | undefined
  if (source) {
    try {
      plan = remapWorkflow(source, table, mapping)
    } catch (e) {
      issue = (e as Error).message
    }
  }
  return (
    <>
      <input
        hidden
        type="file"
        ref={picker}
        accept=".json"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) void choose(file)
        }}
      />
      <button className="link" disabled={busy} onClick={() => picker.current?.click()}>
        <FileJson size={16} aria-hidden="true" /> Reuse workflow
      </button>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {source && (
        <section className="plan-card workflow-review data-analysis manifest-mapping">
          <strong>
            {same ? 'Original table · verify results' : 'Different table · review mapping'}
          </strong>
          <p>
            {source.plan.steps.length} steps · {source.rows.toLocaleString()} original rows ·{' '}
            {table.rows.length.toLocaleString()} rows here
          </p>
          <p>
            {same
              ? 'The file fingerprint matches. After approval, Solvio will check each result against the manifest.'
              : 'Only exact header matches are preselected. Confirm the visit, instrument and units for each field. This run will produce new results.'}
          </p>
          <ColumnMapping
            table={table}
            labels={source.labels}
            mapping={mapping}
            disabled={same}
            setMapping={setMapping}
          />
          {issue && (
            <p role="alert" className="notice">
              {issue}
            </p>
          )}
          <div className="analysis-actions">
            <button
              className="primary"
              disabled={!plan}
              onClick={() =>
                plan &&
                open({
                  question: '',
                  source: same
                    ? 'Workflow manifest · Original table'
                    : 'Workflow manifest · New table',
                  manifest: source,
                  plan,
                })
              }
            >
              Review mapped steps
            </button>
            <button className="link" onClick={() => setSource(undefined)}>
              Cancel
            </button>
          </div>
        </section>
      )}
    </>
  )
}

export async function verifyManifestRun(
  source: TableManifest,
  table: Dataset,
  plan: WorkflowPlan,
  results: WorkflowResults,
) {
  const run = await tableManifest(table, plan, results, __TABLE_ENGINE__, source.checksum)
  checkManifest(source, run)
}

export function ManifestReport({
  table,
  plan,
  results,
  source,
}: {
  table: Dataset
  plan: WorkflowPlan
  results: WorkflowResults
  source?: TableManifest
}) {
  const [error, fail] = useState('')
  const [busy, wait] = useState(false)
  async function save() {
    fail('')
    wait(true)
    try {
      const manifest = await tableManifest(table, plan, results, __TABLE_ENGINE__, source?.checksum)
      download(
        'solvio-workflow-' + manifest.checksum.slice(0, 10) + '.json',
        JSON.stringify(manifest, null, 2),
        'application/json',
      )
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const labels = Object.fromEntries(table.columns.map((name, i) => [id(i), name]))
  const same = source?.input === table.sha256
  return (
    <details className="workflow-comparison workflow-estimates manifest-results" open={!!source}>
      <summary>
        {same
          ? 'All ' + results.length + ' steps verified'
          : source
            ? 'New table · compare coverage'
            : 'Reuse this workflow'}{' '}
        · Run manifest
      </summary>
      <p>
        {source &&
          !same &&
          'Original counts come from the imported file and have not been verified. '}
        Counts show complete pairs for scatter plots, available baseline values for follow-up checks
        and observed rows for other steps.
      </p>
      <table aria-label="Workflow coverage">
        <thead>
          <tr>
            <th scope="col">Step</th>
            {source && !same && <th scope="col">Original</th>}
            <th scope="col">Observed</th>
            <th scope="col">Missing</th>
          </tr>
        </thead>
        <tbody>
          {results.map(({ report }, i) => (
            <tr key={i}>
              <th scope="row">
                {i + 1} · {operations[plan.steps[i].operation]}
                <small>{description(plan.steps[i], labels)}</small>
              </th>
              {source && !same && (
                <td>
                  {source.reports[i].observed} / {source.rows}
                </td>
              )}
              <td>
                {report.observed} / {table.rows.length}
              </td>
              <td>{report.missing}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p>
        Download the steps, selected headers, units, counts and fingerprints. Keep the source table
        separately. Choose <strong>Reuse workflow</strong> after opening a table in chat.
      </p>
      <button className="subtle" disabled={busy} onClick={save}>
        <Download size={16} /> Download workflow manifest
      </button>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </details>
  )
}
