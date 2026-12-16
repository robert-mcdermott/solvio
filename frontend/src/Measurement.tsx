import { useEffect, useMemo, useState } from 'react'
import { GitBranch } from 'lucide-react'
import {
  api,
  download,
  exclusions,
  measurementSummary,
  type MeasurementReview,
  type PipelineChoice,
} from './api'
import { HistogramCanvas } from './HistogramCanvas'
import { histogramPNG } from './bootstrap'
import { ProjectTrajectories } from './ProjectTrajectories'
import { sampleTable, readDataset, type Dataset } from './dataset'
import {
  selectedPairs,
  pairCounts,
  selectedValues,
  type MeasurementItem,
  type MeasurementData,
} from './measurementData'
import './pipeline.css'

export function MeasurementPicker({
  startPaired,
  project,
  lab,
  owner,
  enabled,
  review,
  compare,
  close,
}: {
  startPaired: boolean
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
  const [paired, setPaired] = useState(startPaired)
  const [participant, setParticipant] = useState('')
  const [baseline, setBaseline] = useState('')
  const [confirmed, confirm] = useState(false)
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
      if (paired) {
        if (!participant || !baseline) return
        if (prior && 'pairs' in prior && (prior.baseline !== baseline || prior.followup !== column))
          throw Error('Use the same visit columns in the original order or start a new workflow.')
        return { pairs: selectedPairs(table, participant, baseline, column) }
      }
      return { values: selectedValues(table, column) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, column, paired, participant, baseline, prior])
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
      setPaired(data ? 'pairs' in data : startPaired)
      setParticipant('')
      setBaseline('')
      confirm(false)
      name(selected?.title ?? '')
      units(data?.unit ?? '')
      setTable(undefined)
      map('')
    })
  }
  function choose(file: File, sample = false) {
    void act(async () => {
      setTable(undefined)
      map('')
      confirm(false)
      setParticipant('')
      setBaseline('')
      const data = await readDataset(file)
      setTable(data)
      if (sample) {
        setPaired(true)
        setParticipant('ID')
        setBaseline('Baseline fatigue')
        map('Week 8 fatigue')
        units('points')
        name('Synthetic fatigue change')
      } else if (prior) {
        if ('pairs' in prior) {
          if (data.columns.includes(prior.baseline)) setBaseline(prior.baseline)
          if (data.columns.includes(prior.followup)) map(prior.followup)
        } else if (data.columns.includes(prior.column)) map(prior.column)
      } else if (title === 'Synthetic fatigue change') {
        name('')
        units('')
      }
    })
  }
  const values = mapped?.values ?? (!table && prior && 'values' in prior ? prior.values : undefined)
  const pairs = mapped?.pairs ?? (!table && prior && 'pairs' in prior ? prior.pairs : undefined)
  const counts = pairs && pairCounts(pairs)
  const valid = paired ? counts && counts.included >= 2 && (!table || confirmed) : !!values
  function selectColumn(label: string, field: string, set: (s: string) => void) {
    return (
      <label>
        {label}
        <select
          value={field}
          onChange={(e) => {
            set(e.target.value)
            confirm(false)
          }}
        >
          <option value="">Choose a column</option>
          {table?.columns.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
    )
  }
  const observed = values?.filter((v) => v !== null).length ?? 0
  async function save() {
    if (!table && base) return review(base.id)
    if (!valid || !latest) return
    const data: MeasurementData = pairs
      ? { pairs, baseline, followup: column, unit: unit.trim(), confirmed }
      : { column, unit: unit.trim(), values: values! }
    const saved = await api<{ id: string; version: number }>(path, 'POST', {
      kind: 'measurement',
      title: title.trim(),
      parent: base?.id,
      data,
    })
    const item: MeasurementItem = {
      ...saved,
      operation: 'nf-mean',
      rows: table!.rows.length,
      series: base?.series ?? saved.id,
      title: title.trim(),
    }
    setItems((previous) => [item, ...(previous ?? [])])
    setBase(item)
    setPrior(data)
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
      <h3>{paired ? 'Estimate within-participant change' : 'Estimate a cohort mean'}</h3>
      {paired ? (
        <p>
          Use one row per participant with two visits. Estimate the mean change (follow-up minus
          baseline) and its 95% bootstrap confidence interval. Inspect individual trajectories in
          this chat.
        </p>
      ) : (
        <p>
          Use one measurement per independent observation. Review the mean, a 95% bootstrap interval
          and a histogram in this chat.
        </p>
      )}
      {!table && (
        <button className="subtle" disabled={busy} onClick={compare}>
          Compare verified results
        </button>
      )}
      {!enabled && (
        <p className="notice">
          Nextflow is disabled for this account or workspace.{' '}
          {paired
            ? 'You can still calculate a preview in the browser after saving.'
            : 'A local operator can enable runs.'}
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
        {owner && !base && (
          <>
            <label>
              Analysis
              <select
                value={paired ? 'paired' : 'mean'}
                onChange={(e) => {
                  setPaired(e.target.value === 'paired')
                  map('')
                  setBaseline('')
                  setParticipant('')
                  confirm(false)
                  name('')
                  units('')
                }}
              >
                <option value="mean">Cohort mean</option>
                <option value="paired">Paired change</option>
              </select>
            </label>
            {!table && (
              <button
                className="subtle"
                onClick={() => choose(new File([sampleTable], 'synthetic-fatigue.csv'), true)}
              >
                Try paired example
              </button>
            )}
          </>
        )}
        {!owner && !base && <p>The lab owner can save the first version.</p>}
        {base && prior && (
          <p>
            Saved input ·{' '}
            <b>{'pairs' in prior ? prior.baseline + ' → ' + prior.followup : prior.column}</b> (
            {prior.unit}).{' '}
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
                <small>
                  {table.name} · {table.rows.length} rows
                </small>
                {paired && (
                  <>
                    {selectColumn('Participant ID', participant, setParticipant)}
                    {selectColumn('Baseline column', baseline, setBaseline)}
                  </>
                )}
                {selectColumn(paired ? 'Follow-up column' : 'Measurement column', column, map)}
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
                        onChange={(e) => {
                          units(e.target.value)
                          confirm(false)
                        }}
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
        {counts && (
          <>
            <div className="pipeline-input">
              <strong>{counts.included} complete pairs</strong>
              <span>{exclusions(counts)}</span>
            </div>
            {counts.included < 2 ? (
              <p className="notice" role="alert">
                Include at least two complete pairs.
              </p>
            ) : (
              table && (
                <label className="pair-confirm">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => confirm(e.target.checked)}
                  />
                  I confirm one row per independent participant, the same endpoint and units at both
                  visits, the visit order and the missing pairs.
                </label>
              )
            )}
          </>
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
            {paired
              ? 'Participant IDs stay in this browser. Save complete score pairs in row order, missing visit flags, visit labels, units and workflow name to '
              : 'Save only the selected values, missing positions, header, units and workflow name to '}
            {lab ? 'this project for everyone with access' : 'your personal project'}. Public,
            non-sensitive data only. Other columns stay in your browser.
          </p>
        )}
        <small>Saving opens a separate run approval. No model call.</small>
        <button
          className="primary"
          disabled={!valid || !unit.trim() || !title.trim()}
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
        <span>
          {spec.included} {spec.paired ? 'complete pairs' : 'observed'}
        </span>
        <span>
          {spec.excluded} {spec.paired ? 'excluded' : 'missing'}
        </span>
      </div>
      {spec.paired && !result && (
        <p>{exclusions(spec.paired)}. Only complete pairs contribute to the mean change.</p>
      )}
      {result && png && summary ? (
        <>
          <p>{summary}</p>
          {spec.paired && <ProjectTrajectories key={spec.artifact} spec={spec} result={result} />}
          {spec.paired ? (
            <details>
              <summary>Distribution of within-participant changes</summary>
              <HistogramCanvas png={png} description={'Distribution of changes in ' + spec.unit} />
            </details>
          ) : (
            <HistogramCanvas
              png={png}
              description={'Distribution of observed ' + spec.column + ' in ' + spec.unit}
            />
          )}
          <small>
            The estimate, interval and histogram matched a separate run of the same calculation.
            Check missing values and row independence before interpreting results.
          </small>
        </>
      ) : (
        <>
          <p>
            {spec.paired
              ? 'Estimate the mean within-participant change and its 95% percentile bootstrap interval. Resample complete participants 2,000 times with seed 42.'
              : 'Estimate the mean and 95% percentile bootstrap interval using 2,000 resamples with seed 42. Plot observed values only. Each row must represent an independent observation.'}
          </p>
          <p>
            {spec.paired
              ? 'Only the differences and missing positions go'
              : 'Only this saved numeric column goes'}{' '}
            to the local offline runner on approval. The private chat retains the verified summary
            and histogram. {spec.paired && 'Trajectories load from the saved project input. '}No
            model call.
          </p>
          {spec.paired && decide && review.action === 'measure' && (
            <ProjectTrajectories key={spec.artifact} spec={spec} />
          )}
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
        {spec.paired && (
          <p>
            Paired input SHA-256 <code>{spec.paired.digest}</code>
          </p>
        )}
        <p>
          {spec.paired ? 'Change' : 'Column'} SHA-256 <code>{spec.input}</code>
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
