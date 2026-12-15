import { useEffect, useMemo, useState } from 'react'
import { GitBranch } from 'lucide-react'
import {
  api,
  download,
  measurementSummary,
  type MeasurementReview,
  type PipelineChoice,
} from './api'
import { HistogramCanvas } from './HistogramCanvas'
import { histogramPNG } from './bootstrap'
import { readDataset, type Dataset } from './dataset'
import { selectedValues, type MeasurementItem, type MeasurementData } from './measurementData'
import './pipeline.css'

export function MeasurementPicker({
  project,
  lab,
  owner,
  enabled,
  review,
  compare,
  close,
}: {
  project: string
  lab: boolean
  owner: boolean
  enabled: boolean
  review: (id: string) => Promise<void>
  compare: () => void
  close: () => void
}) {
  const path = 'projects/' + project + '/artifacts'
  const [items, setItems] = useState<MeasurementItem[]>()
  const [base, setBase] = useState<MeasurementItem>()
  const [prior, setPrior] = useState<MeasurementData>()
  const [title, name] = useState('')
  const [unit, units] = useState('')
  const [table, setTable] = useState<Dataset>()
  const [column, map] = useState('')
  const [error, report] = useState('')
  const [busy, wait] = useState(false)
  useEffect(() => {
    let live = true
    api<{ items: MeasurementItem[] }>(path)
      .then(({ items }) => {
        if (live) setItems(items.filter((item) => item.operation === 'nf-mean'))
      })
      .catch((e) => {
        if (live) report(e.message)
      })
    return () => {
      live = false
    }
  }, [path])
  const latest =
    !base || !items?.some((item) => item.series === base.series && item.version > base.version)
  const mapped = useMemo(() => {
    if (!table || !column) return
    try {
      return { values: selectedValues(table, column) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, column])
  async function act(fn: () => Promise<void>) {
    if (busy) return
    wait(true)
    report('')
    try {
      await fn()
    } catch (e) {
      report((e as Error).message)
    } finally {
      wait(false)
    }
  }
  function open(id: string) {
    void act(async () => {
      const selected = items?.find((i) => i.id === id)
      const data = selected ? await api<MeasurementData>(path + '/' + id) : undefined
      setBase(selected)
      setPrior(data)
      name(selected?.title ?? '')
      units(data?.unit ?? '')
      setTable(undefined)
      map('')
    })
  }
  function choose(file: File) {
    void act(async () => {
      setTable(undefined)
      map('')
      const data = await readDataset(file)
      setTable(data)
      if (prior && data.columns.includes(prior.column)) map(prior.column)
    })
  }
  const values = mapped?.values ?? (!table ? prior?.values : undefined)
  const observed = values?.filter((v) => v !== null).length ?? 0
  async function save() {
    if (!table && base) return review(base.id)
    if (!values || !latest) return
    const saved = await api<{ id: string; version: number }>(path, 'POST', {
      kind: 'measurement',
      title: title.trim(),
      parent: base?.id,
      data: { column, unit: unit.trim(), values },
    })
    const item: MeasurementItem = {
      ...saved,
      operation: 'nf-mean',
      rows: values.length,
      series: base?.series ?? saved.id,
      title: title.trim(),
    }
    setItems((previous) => [item, ...(previous ?? [])])
    setBase(item)
    setPrior({ column, unit: unit.trim(), values })
    setTable(undefined)
    map('')
    try {
      await review(saved.id)
    } catch (e) {
      throw Error('Input saved. Retry Review saved input. ' + (e as Error).message)
    }
  }
  return (
    <section
      className="pipeline-card measurement"
      aria-label="Project measurement workflow"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        const file = e.dataTransfer.files[0]
        if (file && items && latest && (owner || base)) choose(file)
      }}
    >
      <header>
        <GitBranch size={17} />
        Project workflow<span>Nextflow · Local</span>
      </header>
      <h3>Estimate a cohort mean</h3>
      <p>
        Use one measurement per independent observation. Review the mean, a 95% bootstrap interval
        and a histogram in this chat.
      </p>
      {!table && (
        <button className="subtle" disabled={busy} onClick={compare}>
          Compare verified results
        </button>
      )}
      {!enabled && (
        <p className="notice">
          Review only. A local operator must enable measurement runs for this account and workspace.
        </p>
      )}
      <fieldset className="stack" disabled={busy || !items}>
        <label>
          Workflow
          <select value={base?.id ?? ''} onChange={(e) => open(e.target.value)}>
            <option value="">{owner ? 'New workflow' : 'Choose an existing workflow'}</option>
            {items?.map((i) => (
              <option key={i.id} value={i.id}>
                {i.title} · v{i.version} · {i.rows} rows
              </option>
            ))}
          </select>
        </label>
        {!owner && !base && <p>The lab owner can save the first version.</p>}
        {base && prior && (
          <p>
            Saved column · <b>{prior.column}</b> ({prior.unit}).{' '}
            {latest
              ? 'Review this input again or map another table to the same measurement.'
              : 'Select the latest version to add another table.'}
          </p>
        )}
        {latest && (owner || base) && (
          <>
            <label>
              {base
                ? 'New table for this workflow (optional)'
                : 'Drop or choose a public CSV or TSV'}
              <input
                type="file"
                accept=".csv,.tsv"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) choose(f)
                  e.target.value = ''
                }}
              />
            </label>
            {table && (
              <>
                <label>
                  Measurement column
                  <select value={column} onChange={(e) => map(e.target.value)}>
                    <option value="">Choose a column</option>
                    {table.columns.map((c) => (
                      <option key={c}>{c}</option>
                    ))}
                  </select>
                </label>
                {!base && (
                  <>
                    <label>
                      Workflow name
                      <input
                        maxLength={100}
                        placeholder="Week 8 fatigue"
                        value={title}
                        onChange={(e) => name(e.target.value)}
                      />
                    </label>
                    <label>
                      Units
                      <input
                        maxLength={40}
                        placeholder="points"
                        value={unit}
                        onChange={(e) => units(e.target.value)}
                      />
                    </label>
                  </>
                )}
                {base && (
                  <button
                    className="link"
                    onClick={() => {
                      setTable(undefined)
                      map('')
                    }}
                  >
                    Use saved input
                  </button>
                )}
              </>
            )}
          </>
        )}
        {mapped?.error && (
          <p role="alert" className="notice">
            {mapped.error}
          </p>
        )}
        {values && (
          <div className="pipeline-input">
            <strong>{observed} observed</strong>
            <span>{values.length - observed} missing</span>
            <span>{unit}</span>
          </div>
        )}
        <small>
          UTF-8 CSV or TSV, up to 1 MiB and 2,000 rows. Blank, NA, N/A and null count as missing.
          Confirm the same units and endpoint when mapping a new cohort.
        </small>
        {table && (
          <p>
            Save only the selected values, missing positions, header, units and workflow name to{' '}
            {lab ? 'this project for everyone with access' : 'your personal project'}. Public,
            non-sensitive data only. Other columns stay in your browser.
          </p>
        )}
        <small>Saving opens a separate run approval. No model call.</small>
        <button
          className="primary"
          disabled={!values || !unit.trim() || !title.trim()}
          onClick={() => void act(save)}
        >
          {table
            ? base
              ? 'Save new version and review'
              : 'Save to project and review'
            : base
              ? 'Review saved input'
              : 'Save to project and review'}
        </button>
      </fieldset>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      <button className="link" disabled={busy} onClick={close}>
        Back to chat
      </button>
    </section>
  )
}

const status = {
  disabled: 'Launch is disabled for this account or workspace.',
  paused: 'An administrator paused project launches.',
  busy: 'The runner is busy. Check again when the current job ends.',
  offline: 'The measurement runner is offline. Ask the operator to start it.',
  exhausted: 'The measurement runner has no remaining attempts.',
  changed: 'The workflow changed. Check the runner version.',
  limited: 'Runner limit reached.',
  'personal-only': 'Use your personal project.',
  ready: '',
}

export function MeasurementCard({
  review,
  id,
  decide,
  draft,
  compare,
  expired,
}: {
  review: MeasurementReview
  id: string
  decide?: (c: PipelineChoice) => void
  draft?: (s: string) => void
  compare?: (artifact: string) => void
  expired: boolean
}) {
  const { spec, runner, result } = review
  const png = useMemo(() => result && histogramPNG(result.histogram), [result])
  const name = spec.title + ' · v' + spec.version
  const summary = result && measurementSummary(spec, result)
  return (
    <section className="pipeline-card measurement" aria-label="Project measurement">
      <header>
        <GitBranch size={17} />
        Nextflow · Project measurement
        <span>{result ? 'Verified' : runner ? 'Run review' : 'Review only'}</span>
      </header>
      <h3>{name}</h3>
      <div className="pipeline-input">
        <strong>
          {spec.column} ({spec.unit})
        </strong>
        <span>{spec.included} observed</span>
        <span>{spec.excluded} missing</span>
      </div>
      {result && png && summary ? (
        <>
          <p>{summary}</p>
          <HistogramCanvas
            png={png}
            description={'Distribution of observed ' + spec.column + ' in ' + spec.unit}
          />
          <small>
            The estimate and figure matched a separate run of the same calculation. Check missing
            values and row independence before interpreting results.
          </small>
        </>
      ) : (
        <>
          <p>
            Estimate the mean and 95% percentile bootstrap interval using 2,000 resamples with seed
            42. Plot observed values only. Each row must represent an independent observation.
          </p>
          <p>
            Only this saved numeric column goes to the local offline runner. The private chat
            retains the summary and figure. No model call.
          </p>
          {runner && (
            <small>
              Attempt {runner.attempt} of {runner.capacity} · 1 CPU · 512 MiB · 120 s for Nextflow,
              followed by verification
            </small>
          )}
          {decide && (
            <p>
              {expired
                ? 'Review expired. Request a new plan.'
                : status[review.availability] ||
                  'Approve by ' + new Date(review.expires).toLocaleTimeString()}
            </p>
          )}
        </>
      )}
      <details>
        <summary>Input and workflow checksums</summary>
        <p>
          Column SHA-256 <code>{spec.input}</code>
        </p>
        <p>
          Method SHA-256 <code>{spec.method}</code>
        </p>
        {runner && (
          <p>
            Image <code>{runner.image}</code>
          </p>
        )}
        {result && (
          <p>
            Session <code>{result.session}</code>
          </p>
        )}
      </details>
      <footer>
        <div>
          {decide && review.action === 'measure' && runner && !expired ? (
            <button
              className="primary"
              onClick={() => decide({ action: 'runMean', after: id, digest: review.digest })}
            >
              Approve and run
            </button>
          ) : (
            decide && (
              <button
                className="subtle"
                onClick={() => decide({ action: 'measure', artifact: spec.artifact })}
              >
                {result ? 'Review another run' : 'Refresh review'}
              </button>
            )
          )}
          {result && png && (
            <>
              {compare && (
                <button className="subtle" onClick={() => compare(spec.artifact)}>
                  Compare cohorts
                </button>
              )}
              {draft && summary && (
                <button
                  className="primary"
                  onClick={() =>
                    draft(summary + '\n\nHow could missing measurements affect this estimate?')
                  }
                >
                  Draft follow-up
                </button>
              )}
              <button className="subtle" onClick={() => download('measurement.png', png)}>
                Save PNG
              </button>
              <button
                className="subtle"
                onClick={() => {
                  const { histogram, ...metrics } = result
                  download(
                    'measurement.json',
                    JSON.stringify({ ...review, result: metrics }, null, 2),
                    'application/json',
                  )
                }}
              >
                Run JSON
              </button>
            </>
          )}
        </div>
      </footer>
      {decide && <small>Use /workflow to map another table to this project workflow.</small>}
    </section>
  )
}
