import { CoveragePlot } from './CoveragePlot'
import { BringToChat } from './ChatResult'
import { coverageFigure, coverageSummary } from './workflowCoverage'
import { expressionExample } from './expression'
import { survivalExample, legacySurvivalExample } from './survival'
import {
  remapSkill,
  skillMeasures,
  workflowTitle,
  type SkillRecord,
  type ProjectRecord,
} from './skillHistory'
import { useEffect, useState } from 'react'
import { api, download } from './api'
import { comparisonCSV, workflowComparison } from './workflowExport'
import { Modal } from './Dialogs'
import { operations, id, type Plan } from './dataPlans'
import { readDataset, type Dataset, sampleTable } from './dataset'
import { originalTable, tableTypes } from './tableFiles'
import type { OpenArtifact } from './ProjectArtifacts'
import {
  compareMeasures,
  matchHeaders,
  remapWorkflow,
  type WorkflowItem,
  type SavedWorkflow,
  type Mapping,
} from './workflowHistory'
import './workflow.css'

export function description(step: Plan, labels: Mapping) {
  const x = labels[step.x] + (step.unit ? ' (' + step.unit + ')' : '')
  const y = step.y ? labels[step.y] + (step.yUnit ? ' (' + step.yUnit + ')' : '') : ''
  return step.operation === 'followup'
    ? x + ' by availability of ' + y
    : step.operation === 'scatter'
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
  current: ProjectRecord
  previous?: SavedWorkflow<ProjectRecord>
  currentLabel?: string
}) {
  if (current.schemaVersion !== 'solvio.table-workflow.v1')
    return <SkillEstimates current={current} previous={previous} currentLabel={currentLabel} />
  const prior =
    previous?.snapshot.schemaVersion === 'solvio.table-workflow.v1' ? previous.snapshot : undefined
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
          Comparing {prior.synthetic ? 'synthetic ' : ''}v{previous!.item.version} (
          {prior.rows.toLocaleString()} rows) with {currentLabel}.{' '}
          {prior.input === current.input
            ? 'Same file fingerprint.'
            : 'Different files. Check the units, cohorts and category definitions before comparing estimates.'}
        </p>
      )}
      {prior && prior.input !== current.input && (
        <CoveragePlot
          data={coverageFigure(prior, current, 'v' + previous!.item.version, currentLabel)}
        />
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

export function ColumnMapping({
  table,
  labels,
  mapping,
  disabled,
  setMapping,
}: {
  table: Dataset
  labels: Mapping
  mapping: Mapping
  disabled: boolean
  setMapping: (next: Mapping) => void
}) {
  return (
    <>
      {Object.entries(labels).map(([key, name]) => (
        <label className="workflow-field" key={key}>
          {name}
          <select
            disabled={disabled}
            value={mapping[key]}
            onChange={(e) => setMapping({ ...mapping, [key]: e.target.value })}
          >
            <option value="">Choose a column</option>
            {table.columns.map((label, i) => (
              <option key={id(i)} value={id(i)}>
                {label}
              </option>
            ))}
          </select>
        </label>
      ))}
    </>
  )
}

export function WorkflowReview({
  saved,
  items,
  open,
  close,
  inlineHistory,
  compareLatest,
}: {
  saved: SavedWorkflow<ProjectRecord>
  items: WorkflowItem[]
  open: OpenArtifact
  close?: () => void
  inlineHistory?: boolean
  compareLatest?: boolean
}) {
  const { item, project, snapshot } = saved
  const [previous, setPrevious] = useState<SavedWorkflow<ProjectRecord>>()
  const [data, setData] = useState<{ file: File; table: Dataset }>()
  const [mapping, setMapping] = useState<Mapping>({})
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const [compareId, compare] = useState(compareLatest ? (items[1]?.id ?? '') : '')
  const other = items.find(
    (x) =>
      x.id === compareId &&
      x.series === item.series &&
      x.operation === item.operation &&
      x.id !== item.id,
  )
  useEffect(() => {
    setPrevious(undefined)
    if (!other) return
    let live = true
    fail('')
    wait(true)
    api<ProjectRecord>('projects/' + project + '/artifacts/' + other.id)
      .then((info) => {
        if (!live) return
        if (info.schemaVersion !== snapshot.schemaVersion)
          throw Error('Incompatible workflow version.')
        setPrevious({ item: other, project, snapshot: info })
      })
      .catch((e) => {
        if (live) {
          fail(e.message)
          compare('')
        }
      })
      .finally(() => {
        if (live) wait(false)
      })
    return () => {
      live = false
    }
  }, [other, project, snapshot.schemaVersion])
  async function choose(file: File, builtIn = false) {
    wait(true)
    fail('')
    setData(undefined)
    try {
      file = await originalTable(file, snapshot.input)
      let table = await readDataset(file, 'tested' in snapshot)
      if (builtIn && 'cohorts' in snapshot && table.sha256 !== snapshot.input) {
        const legacy = new File([legacySurvivalExample], 'synthetic-example.csv')
        const original = await readDataset(legacy)
        if (original.sha256 === snapshot.input) {
          file = legacy
          table = original
        }
      }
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
      if (snapshot.schemaVersion === 'solvio.table-workflow.v1')
        remapWorkflow(snapshot, data.table, mapping)
      else remapSkill({ ...saved, snapshot }, data.table, mapping)
    } catch (e) {
      issue = (e as Error).message
    }
  }
  const same = snapshot.input === data?.table.sha256
  const example =
    'tested' in snapshot ? expressionExample : 'cohorts' in snapshot ? survivalExample : sampleTable
  const inputReview = (
    <div className="data-analysis workflow-review">
      {close && <h3>Reuse this workflow</h3>}
      <p>
        Choose a public CSV, TSV or Excel table. The file stays in this tab. Solvio matches exact headers and
        asks you to check the mapping before running anything.
      </p>
      {item.version < items[0].version && (
        <p>
          Earlier version. To continue the series, open the latest version. You can save a separate
          workflow from this one.
        </p>
      )}
      {snapshot.synthetic && (
        <button
          className="subtle"
          disabled={busy}
          onClick={() => void choose(new File([example], 'synthetic-example.csv'), true)}
        >
          Use built-in example
        </button>
      )}
      <label>
        Original or new table
        <input
          type="file"
          accept={tableTypes}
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
          <ColumnMapping
            table={data.table}
            labels={snapshot.labels}
            mapping={mapping}
            disabled={same || busy}
            setMapping={setMapping}
          />
          {!same && 'tested' in snapshot && snapshot.plan.method !== 'import' && (
            <p>
              Assign samples to the two groups again on the next screen. Sample names are never
              matched across files.
            </p>
          )}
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
                ...(snapshot.schemaVersion === 'solvio.table-workflow.v1'
                  ? {
                      projectWorkflow: {
                        base: { ...saved, snapshot },
                        plan: remapWorkflow(snapshot, data.table, mapping),
                      },
                    }
                  : { projectSkill: remapSkill({ ...saved, snapshot }, data.table, mapping) }),
              })
            }
          >
            {snapshot.schemaVersion === 'solvio.table-workflow.v1'
              ? 'Review mapped steps'
              : 'Review mapped settings'}
          </button>
        </>
      )}
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </div>
  )
  function exportComparison(format: 'csv' | 'json') {
    if (
      !previous ||
      previous.item.id !== other?.id ||
      previous.snapshot.schemaVersion !== 'solvio.table-workflow.v1' ||
      snapshot.schemaVersion !== 'solvio.table-workflow.v1'
    )
      return
    const report = workflowComparison(
      { version: previous.item.version, snapshot: previous.snapshot },
      { version: item.version, snapshot },
    )
    const name =
      'workflow-comparison-v' + report.records[0].version + '-v' + report.records[1].version
    if (format === 'csv') download(name + '.csv', comparisonCSV(report), 'text/csv;charset=utf-8')
    else download(name + '.json', JSON.stringify(report, null, 2), 'application/json')
  }
  const coverage =
    inlineHistory &&
    previous &&
    previous.item.id === other?.id &&
    previous.snapshot.schemaVersion === 'solvio.table-workflow.v1' &&
    snapshot.schemaVersion === 'solvio.table-workflow.v1' &&
    previous.snapshot.input !== snapshot.input
      ? coverageFigure(previous.snapshot, snapshot, 'v' + previous.item.version, 'v' + item.version)
      : undefined
  const history = (
    <div className="data-analysis workflow-review">
      <h3>Saved estimates</h3>
      <p>
        These aggregates were saved from a browser. Recalculate with the original file to verify
        them.
      </p>
      {items.length > 1 && (
        <label>
          Compare with
          <select value={compareId} disabled={busy} onChange={(e) => compare(e.target.value)}>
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
      {compareLatest && items.length === 1 && (
        <p>Only one version is saved. Reuse the workflow and save a new version to compare runs.</p>
      )}
      {other && !previous && <p role="status">Loading comparison…</p>}
      {previous && (
        <p>
          Compare the observed counts before interpreting differences. These estimates do not test
          for differences between cohorts.
        </p>
      )}
      {snapshot.schemaVersion === 'solvio.table-workflow.v1' &&
        previous &&
        previous.item.id === other?.id && (
          <>
            <p>
              Exports include column names, group labels, estimates and file fingerprints. Check for
              small groups and sensitive labels before sharing.
            </p>
            <div className="study-actions">
              <button className="subtle" onClick={() => exportComparison('csv')}>
                Comparison CSV
              </button>
              <button className="subtle" onClick={() => exportComparison('json')}>
                Comparison JSON
              </button>
            </div>
          </>
        )}
      <WorkflowEstimates current={snapshot} currentLabel={'v' + item.version} previous={previous} />
      {coverage && (
        <BringToChat
          key={previous?.item.id}
          build={() => coverageSummary(coverage, true)}
          plot={() => coverage}
          note="Only the coverage comparison is copied to this chat. Saved estimates have not been recalculated."
        />
      )}
    </div>
  )
  if (!close) {
    if (!inlineHistory || snapshot.schemaVersion !== 'solvio.table-workflow.v1') return inputReview
    return (
      <>
        <section className="data-analysis workflow-review" aria-label="Saved analysis steps">
          <h3>Steps to review</h3>
          <ol>
            {snapshot.plan.steps.map((step, i) => (
              <li key={i}>
                {operations[step.operation]} · {description(step, snapshot.labels)} ·{' '}
                {snapshot.estimates[i].n} of {snapshot.rows} observed
              </li>
            ))}
          </ol>
          <p>Required columns · {Object.values(snapshot.labels).join(', ')}</p>
        </section>
        <details className="workflow-comparison" open={compareLatest || undefined}>
          <summary>Inspect saved results and compare versions</summary>
          {history}
        </details>
        {inputReview}
      </>
    )
  }
  return (
    <Modal title={item.title + ' · v' + item.version} close={close}>
      {inputReview}
      {history}
    </Modal>
  )
}

function SkillEstimates({
  current,
  previous,
  currentLabel,
}: {
  current: SkillRecord
  previous?: SavedWorkflow<ProjectRecord>
  currentLabel: string
}) {
  const prior = previous?.snapshot
  const before =
    prior && prior.schemaVersion !== 'solvio.table-workflow.v1' ? skillMeasures(prior) : undefined
  const after = skillMeasures(current)
  const display = (value: number | string | undefined) =>
    typeof value === 'number' ? String(+value.toPrecision(6)) : (value ?? 'Absent')
  return (
    <div className="workflow-estimates">
      <section>
        <h4>
          {workflowTitle(current)} {current.synthetic ? ' · Synthetic example' : ''}
        </h4>
        {'tested' in current ? (
          <p>
            {current.plan.contrast} vs {current.plan.baseline} · {current.plan.method} ·{' '}
            {current.plan.correction} adjusted p ≤ {current.filters.alpha} · |log₂ fold change| ≥{' '}
            {current.filters.minimum}
          </p>
        ) : (
          <p>
            {current.plan.endpoint} from {current.plan.origin} · {current.plan.unit} · Event{' '}
            {current.plan.event || 'absent'} · Censored {current.plan.censored || 'absent'}
            {current.plan.comparison?.reference && (
              <> · Reference {current.plan.comparison.reference}</>
            )}
          </p>
        )}
        {previous && prior && (
          <p>
            {prior.synthetic ? 'Synthetic ' : ''}v{previous.item.version} · {prior.rows} rows.{' '}
            {prior.input === current.input
              ? 'Same file fingerprint.'
              : 'Different inputs. Check the populations, measurement units and definitions before comparing results.'}
          </p>
        )}
        <table aria-label="Workflow estimates">
          <thead>
            <tr>
              <th>Measure</th>
              {previous && <th>v{previous.item.version}</th>}
              <th>{currentLabel}</th>
            </tr>
          </thead>
          <tbody>
            {[...new Set([...after.keys(), ...(before?.keys() ?? [])])].map((key) => (
              <tr key={key}>
                <th scope="row">{key}</th>
                {before && <td>{display(before.get(key))}</td>}
                <td>{display(after.get(key))}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          {'tested' in current
            ? 'Counts summarize each test family independently. They do not measure overlap between gene sets.'
            : 'Review the full curves and model diagnostics before interpreting these results.'}
        </p>
      </section>
      <details>
        <summary>Settings and fingerprints</summary>
        <pre>{JSON.stringify({ current, previous: prior }, null, 2)}</pre>
      </details>
    </div>
  )
}
