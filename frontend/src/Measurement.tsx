import { MeasurementMethods } from './MeasurementMethods'
import { visitGrid, contrast, parseDays, type Schedule } from './longitudinal'
import { VisitReport } from './VisitReport'
import { useEffect, useMemo, useState } from 'react'
import { MeasurementPlanner } from './MeasurementPlanner'
import { Sparkles, GitBranch } from 'lucide-react'
import {
  api,
  download,
  exclusions,
  measurementSummary,
  type MeasurementReview,
  type ResearchModel,
  type PipelineChoice,
} from './api'
import { HistogramCanvas } from './HistogramCanvas'
import { histogramPNG } from './bootstrap'
import { ProjectTrajectories } from './ProjectTrajectories'
import { readDataset, type Dataset } from './dataset'
import {
  selectedPairs,
  pairCounts,
  selectedValues,
  type MeasurementItem,
  type MeasurementData,
} from './measurementData'
import { studies, fatigueExamples, type Study } from './measurementExamples'
import './pipeline.css'

const tables = import.meta.glob<string>(
  '../../docs/examples/synthetic-{imaging,spirometry,lymphocytes}.csv',
  { query: '?raw', import: 'default', eager: true },
)
const examples: Study[] = studies.map((study) => ({
  ...study,
  csv: tables['../../docs/examples/' + study.file],
}))

type Analysis = 'mean' | 'paired' | 'visits'

export function MeasurementPicker({
  initialAnalysis,
  initialTable,
  question,
  model,
  reasoning,
  project,
  lab,
  owner,
  enabled,
  review,
  compare,
  close,
}: {
  initialAnalysis: Analysis
  initialTable?: Dataset
  question: string
  model?: ResearchModel
  reasoning: string
  project: string
  lab: boolean
  owner: boolean
  enabled: boolean
  review: (id: string) => Promise<void>
  compare: (visits?: boolean) => void
  close: () => void
}) {
  const path = 'projects/' + project + '/artifacts'
  const [items, setItems] = useState<MeasurementItem[]>()
  const [base, setBase] = useState<MeasurementItem>()
  const [prior, setPrior] = useState<MeasurementData>()
  const [title, name] = useState('')
  const [unit, units] = useState('')
  const [table, setTable] = useState<Dataset | undefined>(initialTable)
  const [example, setExample] = useState<Study>()
  const [planning, plan] = useState(!!question)
  const [tableVersion, changeTable] = useState(0)
  const planningNew = !!(planning && model && owner && !base)
  const showPlanner = planningNew && !!table
  const [analysis, setAnalysis] = useState(initialAnalysis)
  const multi = analysis === 'visits'
  const paired = analysis !== 'mean'
  const [dayList, setDays] = useState('')
  const [tolerance, setTolerance] = useState('0')
  const [target, setTarget] = useState('')
  const days = parseDays(dayList)
  function schedule(s?: Schedule) {
    setDays(s?.days.join(', ') ?? '')
    setTolerance(String(s?.tolerance ?? 0))
    setTarget(s ? String(s.target) : '')
  }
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
        if (multi) {
          const grid = visitGrid(table, participant, baseline, {
            days: parseDays(dayList),
            tolerance: tolerance === '' ? NaN : Number(tolerance),
            target: Number(target),
            endpoint: column,
          })
          return { grid, pairs: contrast(grid) }
        }
        if (prior && 'pairs' in prior && (prior.baseline !== baseline || prior.followup !== column))
          throw Error('Use the same visit columns in the original order or start a new workflow.')
        return { pairs: selectedPairs(table, participant, baseline, column) }
      }
      return { values: selectedValues(table, column) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [table, column, paired, multi, participant, baseline, prior, dayList, tolerance, target])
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
      plan(false)
      setExample(undefined)
      setBase(selected)
      setPrior(data)
      setAnalysis(
        data
          ? 'tracks' in data
            ? 'visits'
            : 'pairs' in data
              ? 'paired'
              : 'mean'
          : initialAnalysis,
      )
      schedule(data && 'tracks' in data ? data.schedule : undefined)
      setParticipant('')
      setBaseline('')
      confirm(false)
      name(selected?.title ?? '')
      units(data?.unit ?? '')
      setTable(undefined)
      map('')
    })
  }
  function tryStudy(study: Study) {
    choose(new File([study.csv], study.file), study)
  }
  function choose(file: File, sample?: Study) {
    void act(async () => {
      setTable(undefined)
      setExample(undefined)
      if (!prior) {
        schedule()
        name('')
        units('')
      }
      map('')
      confirm(false)
      setParticipant('')
      setBaseline('')
      const data = await readDataset(file)
      changeTable((v) => v + 1)
      setTable(data)
      plan(!!question && !base)
      if (sample) {
        setExample(sample)
        setAnalysis(sample.schedule ? 'visits' : 'paired')
        setParticipant(sample.participant)
        setBaseline(sample.first)
        map(sample.second)
        schedule(sample.schedule)
        units(sample.unit)
        name(sample.title)
      } else if (prior) {
        if ('tracks' in prior) {
          if (!data.columns.includes(prior.schedule.endpoint))
            throw Error('Use the original score column or start a new workflow.')
          map(prior.schedule.endpoint)
        } else if ('pairs' in prior) {
          if (data.columns.includes(prior.baseline)) setBaseline(prior.baseline)
          if (data.columns.includes(prior.followup)) map(prior.followup)
        } else if (data.columns.includes(prior.column)) map(prior.column)
      }
    })
  }
  const values = mapped?.values ?? (!table && prior && 'values' in prior ? prior.values : undefined)
  const grid = mapped?.grid ?? (!table && prior && 'tracks' in prior ? prior : undefined)
  const pairs =
    mapped?.pairs ??
    (!table && prior
      ? 'pairs' in prior
        ? prior.pairs
        : 'tracks' in prior
          ? contrast(prior)
          : undefined
      : undefined)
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
    if (!valid || !latest || showPlanner) return
    const data: MeasurementData = grid
      ? { ...grid, unit: unit.trim(), confirmed }
      : pairs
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
      rows: grid?.tracks.length ?? table!.rows.length,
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
      <h3>
        {planningNew
          ? 'Plan a visit analysis'
          : multi
            ? 'Follow participants over time'
            : paired
              ? 'Estimate within-participant change'
              : 'Estimate a cohort mean'}
      </h3>
      {planningNew ? (
        <p>
          Use one row per participant for two measurements, or one row per visit for 3–10 scheduled
          days. Review the proposed mapping before saving.
        </p>
      ) : multi ? (
        <p>
          Use one row per recorded visit. Review coverage and individual scores across 3–10 visits.
          Choose one follow-up day to estimate change from baseline.
        </p>
      ) : paired ? (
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
      {question && !table && !base && owner && (
        <p>
          Choose a table to review your question and headers before sharing anything with a model.
        </p>
      )}
      {!table && (
        <div className="pipeline-input">
          <button className="subtle" disabled={busy} onClick={() => compare()}>
            Compare verified results
          </button>
          <button className="subtle" disabled={busy} onClick={() => compare(true)}>
            Compare visits
          </button>
        </div>
      )}
      {!enabled && (
        <p className="notice">
          Nextflow is disabled for this account or workspace.{' '}
          {paired || planningNew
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
                {i.title} · v{i.version} · {i.rows} observations
              </option>
            ))}
          </select>
        </label>
        {owner && !base && !showPlanner && (
          <>
            <label>
              Analysis
              <select
                value={analysis}
                onChange={(e) => {
                  setAnalysis(e.target.value as Analysis)
                  schedule()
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
                <option value="visits">Longitudinal visits</option>
              </select>
            </label>
          </>
        )}
        {owner && !base && !table && (!question || examples.some((study) => study.question === question)) && (
          <section className="study-examples">
            <strong>Try a synthetic study</strong>
            {examples.some((study) => study.question === question) && (
              <p>
                Choose <b>{examples.find((study) => study.question === question)?.label}</b> for the
                matching table.
              </p>
            )}
            <div>
              {examples.map((study) => (
                <button key={study.file} className="subtle" onClick={() => tryStudy(study)}>
                  {study.label}
                  <small>
                    {study.timing} · {study.unit}
                  </small>
                </button>
              ))}
            </div>
            <small>Fatigue studies</small>
            <div className="pipeline-input">
              {fatigueExamples.map((study) => (
                <button key={study.file} className="link" onClick={() => tryStudy(study)}>
                  {study.label}
                </button>
              ))}
            </div>
          </section>
        )}
        {!owner && !base && <p>The lab owner can save the first version.</p>}
        {base && prior && (
          <p>
            Saved input ·{' '}
            <b>
              {'tracks' in prior
                ? prior.schedule.endpoint + ' · Days ' + prior.schedule.days.join(', ')
                : 'pairs' in prior
                  ? prior.baseline + ' → ' + prior.followup
                  : prior.column}
            </b>{' '}
            ({prior.unit}).{' '}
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
                {example && (
                  <div>
                    {!showPlanner && example.question && <p>{example.question}</p>}
                    <button
                      className="link"
                      onClick={() => download(example.file, example.csv, 'text/csv')}
                    >
                      Download synthetic CSV
                    </button>
                  </div>
                )}
                {model &&
                  owner &&
                  !base &&
                  (showPlanner ? (
                    <MeasurementPlanner
                      key={tableVersion + model.version + reasoning}
                      table={table}
                      initial={question || example?.question || ''}
                      model={model}
                      reasoning={reasoning}
                      visits={multi}
                      close={() => plan(false)}
                      apply={(proposal) => {
                        if (
                          example &&
                          (example.participant !== proposal.participant ||
                            example.first !== proposal.first ||
                            example.second !== proposal.second ||
                            !!example.schedule !== (proposal.operation === 'visits'))
                        ) {
                          name('')
                          units('')
                        }
                        setAnalysis(proposal.operation)
                        setParticipant(proposal.participant)
                        setBaseline(proposal.first)
                        map(proposal.second)
                        schedule(
                          proposal.schedule
                            ? { ...proposal.schedule, endpoint: proposal.second }
                            : undefined,
                        )
                        if (proposal.operation === 'visits' && !proposal.schedule) setTolerance('')
                        confirm(false)
                      }}
                    />
                  ) : (
                    <button
                      className="subtle"
                      onClick={() => {
                        confirm(false)
                        plan(true)
                      }}
                    >
                      <Sparkles size={16} /> Plan paired or longitudinal analysis
                    </button>
                  ))}
              </>
            )}
            {table && !showPlanner && (
              <>
                {paired && (
                  <>
                    {selectColumn('Participant ID', participant, setParticipant)}
                    {selectColumn(
                      multi ? 'Study day column' : 'Baseline column',
                      baseline,
                      setBaseline,
                    )}
                  </>
                )}
                {multi && base ? (
                  <p>Score column · {column || 'Original column missing'}</p>
                ) : (
                  selectColumn(
                    multi ? 'Score column' : paired ? 'Follow-up column' : 'Measurement column',
                    column,
                    map,
                  )
                )}
                {multi && (
                  <>
                    <label>
                      Target days from baseline
                      <input
                        disabled={!!base}
                        placeholder="0, 28, 56, 84"
                        value={dayList}
                        onChange={(e) => {
                          setDays(e.target.value)
                          setTarget('')
                          confirm(false)
                        }}
                      />
                    </label>
                    <div className="visit-fields">
                      <label>
                        Window ± days
                        <input
                          disabled={!!base}
                          type="number"
                          min="0"
                          step="1"
                          value={tolerance}
                          onChange={(e) => {
                            setTolerance(e.target.value)
                            confirm(false)
                          }}
                        />
                      </label>
                      <label>
                        Compare with day 0
                        <select
                          disabled={!!base}
                          value={target}
                          onChange={(e) => {
                            setTarget(e.target.value)
                            confirm(false)
                          }}
                        >
                          <option value="">Choose follow-up</option>
                          {days.slice(1).map((d) => (
                            <option key={d} value={d}>
                              Day {d}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <small>
                      Use whole days. Windows include both edges. Resolve multiple rows for the same
                      participant in one window before saving.
                    </small>
                  </>
                )}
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
        {!showPlanner && (
          <>
            {mapped?.error && (
              <p role="alert" className="notice">
                {mapped.error}
              </p>
            )}
            {grid && (
              <div className="pipeline-input">
                <strong>{grid.tracks.length} participants</strong>
                <span>{grid.schedule.days.length} visits</span>
                <span>
                  {grid.outside} {grid.outside === 1 ? 'row' : 'rows'} outside windows
                </span>
                <span>Day {grid.schedule.target} − day 0</span>
              </div>
            )}
            {counts && (
              <>
                <div className="pipeline-input">
                  <strong>{counts.included} complete pairs</strong>
                  <span>{exclusions(counts)}</span>
                </div>
                {counts.included < 2 ? (
                  <p className="notice" role="alert">
                    {multi
                      ? 'Choose a follow-up with at least two complete baseline pairs.'
                      : 'Include at least two complete pairs.'}
                  </p>
                ) : (
                  table && (
                    <label className="pair-confirm">
                      <input
                        type="checkbox"
                        checked={confirmed}
                        onChange={(e) => confirm(e.target.checked)}
                      />
                      {multi
                        ? 'I confirm the participant mapping, independent participants, consistent endpoint and units, visit windows, exclusions and selected comparison.'
                        : 'I confirm one row per independent participant, the same endpoint and units at both visits, the visit order and the missing pairs.'}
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
              UTF-8 CSV or TSV, up to 1 MiB and{' '}
              {multi ? '10,000 rows for 2,000 participants' : '2,000 rows'}. Blank, NA, N/A and null
              count as missing. Confirm the same units and endpoint when mapping a new cohort.
            </small>
            {table && (
              <p>
                {multi
                  ? 'IDs stay in the browser. Save grouped in-window days and scores, missing visits, excluded row count, schedule, score header, units and workflow name to '
                  : paired
                    ? 'Participant IDs stay in this browser. Save complete score pairs in row order, missing visit flags, visit labels, units and workflow name to '
                    : 'Save only the selected values, missing positions, header, units and workflow name to '}
                {lab ? 'this project for everyone with access' : 'your personal project'}. Public,
                non-sensitive data only. Other columns stay in your browser.
              </p>
            )}
            <small>Saving opens a separate run approval. Saving does not call a model.</small>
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
          </>
        )}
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
  compare?: (artifact: string, visits?: boolean) => void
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
      {!result && !runner && spec.paired && decide && (
        <p role="status">
          {status[review.availability]} Use <strong>Calculate in browser</strong> below to
          estimate paired change from this saved input without submitting a job.
        </p>
      )}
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
      {spec.paired?.longitudinal && (
        <VisitReport
          spec={spec}
          coverage={spec.paired.longitudinal}
          key={spec.artifact}
          result={result}
          current={!!decide}
          draft={result ? undefined : draft}
        />
      )}
      {spec.paired?.longitudinal && compare && (
        <button className="subtle" onClick={() => compare(spec.artifact, true)}>
          Compare visits
        </button>
      )}
      {spec.paired && !result && (
        <p>{exclusions(spec.paired)}. Only complete pairs contribute to the mean change.</p>
      )}
      {result && png && summary ? (
        <>
          <p>{measurementSummary(spec, result, false)}</p>
          {spec.paired && !spec.paired.longitudinal && (
            <ProjectTrajectories key={spec.artifact} spec={spec} result={result} />
          )}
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
          {spec.paired && !spec.paired.longitudinal && decide && review.action === 'measure' && (
            <ProjectTrajectories key={spec.artifact} spec={spec} />
          )}
          {runner && (
            <small>
              Attempt {runner.attempt} of {runner.capacity} · 1 CPU · 512 MiB · 120 s for Nextflow,
              followed by verification
            </small>
          )}
          {decide && (runner || !spec.paired) && (
            <p>
              {expired
                ? 'Review expired. Request a new plan.'
                : status[review.availability] ||
                  'Approve by ' + new Date(review.expires).toLocaleTimeString()}
            </p>
          )}
        </>
      )}
      <MeasurementMethods spec={spec} execution={review} />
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
