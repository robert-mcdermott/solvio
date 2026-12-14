import { useState } from 'react'
import { api } from './api'
import { Modal } from './Dialogs'
import { operations, id, type Plan } from './dataPlans'
import { readDataset, type Dataset, sampleTable } from './dataset'
import type { OpenArtifact } from './ProjectArtifacts'
import {
  compareMeasures,
  matchHeaders,
  remapWorkflow,
  type WorkflowRecord,
  type WorkflowItem,
  type SavedWorkflow,
  type Mapping,
} from './workflowHistory'
import './workflow.css'

function description(step: Plan, labels: Mapping) {
  const x = labels[step.x] + (step.unit ? ' (' + step.unit + ')' : '')
  const y = step.y ? labels[step.y] + (step.yUnit ? ' (' + step.yUnit + ')' : '') : ''
  return step.operation === 'scatter'
    ? 'X · ' + x + ' / Y · ' + y
    : step.operation === 'groups'
      ? x + ' by ' + y
      : x
}
function format(v: number | null | undefined) {
  return v === undefined ? 'Absent' : v === null ? 'Unavailable' : String(+v.toPrecision(6))
}

export function WorkflowEstimates({
  current,
  previous,
  currentLabel = 'This run',
}: {
  current: WorkflowRecord
  previous?: SavedWorkflow
  currentLabel?: string
}) {
  const prior = previous?.snapshot
  return (
    <div className="workflow-estimates">
      <p>
        {current.synthetic ? 'Synthetic example · ' : ''}
        {current.rows.toLocaleString()} rows ·{' '}
        {current.plan.steps[0].missing === 'common' ? 'Blanks, NA, N/A and NULL' : 'Blanks only'}{' '}
        treated as missing
      </p>
      {prior && (
        <p>
          Comparing {prior.synthetic ? 'synthetic ' : ''}v{previous.item.version} (
          {prior.rows.toLocaleString()} rows) with {currentLabel}.{' '}
          {prior.input === current.input
            ? 'Same file fingerprint.'
            : 'Different files. Check the units, cohorts and category definitions before comparing estimates.'}
        </p>
      )}
      {current.plan.steps.map((step, i) => {
        const title = description(step, current.labels)
        const old = prior && description(prior.plan.steps[i], prior.labels)
        return (
          <section key={i}>
            <h4>
              {i + 1} · {operations[step.operation]}
            </h4>
            <div>
              {old && old !== title ? <>{old} → </> : null}
              {title}
            </div>
            <table aria-label={title}>
              <thead>
                <tr>
                  <th>Measure</th>
                  {previous && <th>v{previous.item.version}</th>}
                  <th>{currentLabel}</th>
                </tr>
              </thead>
              <tbody>
                {compareMeasures(current, i, prior).map((row) => (
                  <tr key={row.metric}>
                    <th scope="row">{row.metric}</th>
                    {prior && <td>{format(row.previous)}</td>}
                    <td>{format(row.current)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        )
      })}
      <details>
        <summary>Settings and fingerprints</summary>
        <pre>
          {JSON.stringify(
            {
              schemaVersion: current.schemaVersion,
              plan: current.plan,
              labels: current.labels,
              input: current.input,
              output: current.output,
            },
            null,
            2,
          )}
        </pre>
      </details>
    </div>
  )
}

export function WorkflowReview({
  saved,
  items,
  open,
  close,
}: {
  saved: SavedWorkflow
  items: WorkflowItem[]
  open: OpenArtifact
  close: () => void
}) {
  const { item, project, snapshot } = saved
  const [previous, setPrevious] = useState<SavedWorkflow>()
  const [data, setData] = useState<{ file: File; table: Dataset }>()
  const [mapping, setMapping] = useState<Mapping>({})
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  async function compare(key: string) {
    const other = items.find((x) => x.id === key)
    setPrevious(undefined)
    fail('')
    if (!other) return
    wait(true)
    try {
      const info = await api<WorkflowRecord>('projects/' + project + '/artifacts/' + other.id)
      setPrevious({ item: other, project, snapshot: info })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  async function choose(file: File) {
    wait(true)
    fail('')
    setData(undefined)
    try {
      const table = await readDataset(file)
      if (!table.sha256) throw Error('Use HTTPS or localhost to verify the input.')
      setMapping(matchHeaders(snapshot, table))
      setData({ file, table })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  let issue = ''
  if (data) {
    try {
      remapWorkflow(snapshot, data.table, mapping)
    } catch (e) {
      issue = (e as Error).message
    }
  }
  const same = snapshot.input === data?.table.sha256
  return (
    <Modal title={item.title + ' · v' + item.version} close={close}>
      <div className="data-analysis workflow-review">
        <h3>Reuse this workflow</h3>
        <p>
          Choose a public CSV or TSV. The file stays in this tab. Solvio matches exact headers and
          asks you to check the mapping before running anything.
        </p>
        {item.version < items[0].version && (
          <p>
            Earlier version. To continue the series, open the latest version. You can save a
            separate workflow from this one.
          </p>
        )}
        {snapshot.synthetic && (
          <button
            className="subtle"
            disabled={busy}
            onClick={() => void choose(new File([sampleTable], 'synthetic-oncology-fatigue.csv'))}
          >
            Use built-in example
          </button>
        )}
        <label>
          Original or new table
          <input
            type="file"
            accept=".csv,.tsv"
            disabled={busy}
            onChange={(e) => {
              const f = e.target.files?.[0]
              if (f) void choose(f)
              e.target.value = ''
            }}
          />
        </label>
        {data && (
          <>
            <p role="status">
              {same
                ? 'Original file fingerprint matches'
                : 'New input · check column meanings and units'}{' '}
              · {data.table.rows.length} rows
            </p>
            {Object.entries(snapshot.labels).map(([key, name]) => (
              <label className="workflow-field" key={key}>
                {name}
                <select
                  disabled={same || busy}
                  value={mapping[key]}
                  onChange={(e) => setMapping({ ...mapping, [key]: e.target.value })}
                >
                  <option value="">Choose a column</option>
                  {data.table.columns.map((label, i) => (
                    <option key={id(i)} value={id(i)}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            ))}
            {issue && (
              <p role="alert" className="notice">
                {issue}
              </p>
            )}
            <button
              className="primary"
              disabled={busy || !!issue}
              onClick={() =>
                open({
                  file: data.file,
                  projectWorkflow: {
                    base: saved,
                    plan: remapWorkflow(snapshot, data.table, mapping),
                  },
                })
              }
            >
              Review mapped steps
            </button>
          </>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <h3>Saved estimates</h3>
        <p>
          These aggregates were saved from a browser. Recalculate with the original file to verify
          them.
        </p>
        {items.length > 1 && (
          <label>
            Compare with
            <select
              value={previous?.item.id ?? ''}
              disabled={busy}
              onChange={(e) => void compare(e.target.value)}
            >
              <option value="">Choose another version</option>
              {items
                .filter((i) => i.id !== item.id)
                .map((i) => (
                  <option key={i.id} value={i.id}>
                    v{i.version} · {i.rows} rows · {new Date(i.created).toLocaleString()}
                  </option>
                ))}
            </select>
          </label>
        )}
        <WorkflowEstimates
          current={snapshot}
          currentLabel={'v' + item.version}
          previous={previous}
        />
      </div>
    </Modal>
  )
}
