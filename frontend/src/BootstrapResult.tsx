import { intervalFigure } from './intervalFigure'
import { HistogramCanvas } from './HistogramCanvas'
import { BringToChat } from './ChatResult'
import { snapshot, isSample } from './resultSummary'
import { PairedFigure, pairedFormat } from './PairedFigure'
import { ReplayBootstrap, ReplayComparison, reviewContainerRecord } from './ReplayBootstrap'
import { exportBootstrap, type ReplayReview } from './bootstrapReplay'
import { RunRecovery } from './RunRecovery'
import { useEffect, useRef, useState } from 'react'
import { Download, Trash2 } from 'lucide-react'
import figureSource from '../../deploy/analysis/histogram.py?raw'
import template from '../../deploy/analysis/bootstrap.py?raw'
import { api, download, exclusions } from './api'
import { isMissing } from './descriptive'
import { missingVisit, pairCounts } from './measurementData'
import {
  endpoint,
  stageLabel,
  verifyRun,
  type ReviewedRun,
  type Job,
  type Run,
  type Verified,
} from './bootstrap'
import type { Dataset } from './dataset'
import { tools } from './pythonDraft'

const running = (j: Job) => ['running', 'queued'].includes(j.state)
const format = (v: number) => Number(v.toPrecision(5)).toString()

export function BootstrapHistory({
  table,
  open,
  remove,
}: {
  table: Dataset
  open: (key: string) => void
  remove: (key: string) => void
}) {
  const [jobs, setJobs] = useState<Job[]>()
  const [error, setError] = useState('')
  const [refresh, reload] = useState(0)
  useEffect(() => {
    let live = true
    let timer: number | undefined
    async function poll() {
      try {
        const result = await api<{ jobs: Job[] }>(endpoint)
        if (!live) return
        const records = result.jobs.filter((j) => j.table === table.sha256)
        setJobs(records)
        if (records.some(running)) timer = window.setTimeout(poll, 1200)
      } catch (e) {
        if (live) setError((e as Error).message)
      }
    }
    poll()
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [table, refresh])
  async function erase(job: Job) {
    if (!window.confirm('Remove this local bootstrap record? Saved downloads are unchanged.'))
      return
    try {
      await api(endpoint + '/' + job.key, 'DELETE')
      remove(job.key)
      reload(refresh + 1)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  return (
    <div className="boot-history">
      <p>Container runs for this exact file · 24-hour history</p>
      {!jobs?.length && !error && (
        <p>{jobs ? 'No saved container runs for this file.' : 'Checking saved runs…'}</p>
      )}
      {jobs?.map((job) => (
        <div className="row" key={job.key}>
          <button className="artifact-entry" onClick={() => open(job.key)}>
            <strong>
              {job.pairs} complete rows · {job.state}
              {job.stage && ' · ' + stageLabel(job)}
            </strong>
            <small>
              {new Date(job.created * 1000).toLocaleString()} · {job.key.slice(0, 8)}
            </small>
          </button>
          {!running(job) && (
            <button className="subtle" title="Delete bootstrap run" onClick={() => erase(job)}>
              <Trash2 size={15} />
            </button>
          )}
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
    </div>
  )
}

export function BootstrapResult({
  jobKey,
  completed,
  table,
  revise,
}: {
  jobKey: string
  completed: (entry: Verified) => void
  table: Dataset
  revise: (run: ReviewedRun) => void
}) {
  const [replay, setReplay] = useState<ReplayReview>()
  const [checking, setChecking] = useState(false)
  const [replayError, setReplayError] = useState('')
  const [failed, setFailed] = useState<ReviewedRun>()
  const [verified, setVerified] = useState<Verified>()
  const [jobState, setJobState] = useState<Pick<Job, 'stage' | 'state'>>({ state: 'loading' })
  const { state } = jobState
  const [error, setError] = useState('')
  const [refresh, reload] = useState(0)
  const path = endpoint + '/' + jobKey
  useEffect(() => {
    let live = true
    let timer: number | undefined
    setError('')
    async function poll() {
      try {
        const job = await api<Run>(path)
        if (job.key !== jobKey || job.table !== table.sha256)
          throw Error('This record belongs to another run or file.')
        const check =
          job.state === 'completed'
            ? await verifyRun(table, job, template, figureSource)
            : undefined
        if (!live) return
        setJobState({ state: job.state, stage: job.stage })
        setFailed(
          job.failure &&
            job.selection?.table === table.sha256 &&
            job.profile?.mode === 'bootstrap' &&
            job.sha256
            ? job
            : undefined,
        )
        setVerified(check)
        if (running(job)) timer = window.setTimeout(poll, 900)
      } catch (e) {
        if (live) setError((e as Error).message)
      }
    }
    poll()
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [refresh, path, table, jobKey])
  async function cancel() {
    try {
      await api(path, 'POST')
      reload(refresh + 1)
    } catch (e) {
      setError((e as Error).message)
    }
  }
  if (error)
    return (
      <p role="alert">
        {error}{' '}
        <button className="link" onClick={() => reload(refresh + 1)}>
          Refresh
        </button>
      </p>
    )
  if (failed)
    return (
      <section className="boot-result">
        {failed.stage && <strong>{stageLabel(failed)}</strong>}
        <RunRecovery run={failed} />
        {failed.canRetry && (
          <button className="subtle" onClick={() => revise(failed)}>
            Review retry
          </button>
        )}
      </section>
    )
  if (!verified)
    return (
      <section className="boot-result" role="status">
        Bootstrap analysis · {state}{' '}
        {jobState.stage && ['queued', 'running'].includes(state) && (
          <div className="bootstrap-stage">
            <progress
              aria-label="Stages complete"
              max={2}
              value={jobState.stage === 'estimate' ? 0 : 1}
            />
            <strong>{stageLabel(jobState)}</strong>
            <small>Continue working and return through Artifacts → Python runs.</small>
          </div>
        )}
        {['queued', 'running'].includes(state) && (
          <button className="link" onClick={cancel}>
            Cancel run
          </button>
        )}
      </section>
    )
  if (replay)
    return (
      <ReplayBootstrap
        initial={replay}
        table={table}
        completed={completed}
        close={() => setReplay(undefined)}
      />
    )
  return (
    <>
      <div className="analysis-actions">
        <button
          className="subtle"
          disabled={checking}
          onClick={async () => {
            setChecking(true)
            setReplayError('')
            try {
              setReplay(await reviewContainerRecord(table, exportBootstrap(verified, figureSource)))
            } catch (e) {
              setReplayError((e as Error).message)
            } finally {
              setChecking(false)
            }
          }}
        >
          {checking ? 'Checking inputs…' : 'Verify in browser'}
        </button>
        <small>Review a separate Python run with the same measurements and seed.</small>
      </div>
      {replayError && <p role="alert">{replayError}</p>}
      <BootstrapFigure verified={verified} table={table} revise={revise} />
    </>
  )
}

export function BootstrapFigure({
  verified,
  table,
  revise,
}: {
  verified: Verified
  table: Dataset
  revise: (run: ReviewedRun) => void
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  const { run, values, source } = verified
  const { selection: s, output: o } = run
  const label = s.y === null ? table.columns[s.x] : table.columns[s.y] + ' − ' + table.columns[s.x]
  const interval = o.interval95
  const after = s.y
  const missingReport =
    after === null
      ? null
      : exclusions(
          pairCounts(
            table.rows.map((row) =>
              missingVisit(
                isMissing(row[s.x].trim(), s.missing),
                isMissing(row[after].trim(), s.missing),
              ),
            ),
          ),
        )
  const estimateLabel = s.y === null ? format : pairedFormat(interval)
  const nums = values.map((p) => p.value)
  const lo = Math.min(...nums),
    hi = Math.max(...nums)
  const ticks = [0.25, 0.5, 0.75].filter((f) => format(lo + (hi - lo) * f).length <= 8)
  const x = (v: number) => (lo === hi ? 320 : 46 + 548 * ((v - lo) / (hi - lo)))
  const filename = 'bootstrap-' + run.key.slice(0, 8)
  async function exportNotebook() {
    setExporting(true)
    setExportError('')
    try {
      const [{ notebookBundle }, { default: helpers }] = await Promise.all([
        import('./bootstrapNotebook'),
        import('./bootstrapNotebook.py?raw'),
      ])
      const bundle = await notebookBundle(verified, template, helpers, figureSource)
      download(filename + '-notebook.zip', bundle)
    } catch (e) {
      setExportError((e as Error).message)
    } finally {
      setExporting(false)
    }
  }
  const caption = tools[s.operation] + ' · ' + label
  return (
    <section className="boot-result">
      <div className="row">
        <strong>{caption}</strong>
        <button className="link" onClick={() => revise(run)}>
          Revise analysis
        </button>
      </div>
      {run.profile.engine === 'pyodide' && (
        <p>
          In this browser · Pyodide {run.profile.version} · Download before leaving this data chat.
        </p>
      )}
      {verified.skill && (
        <p>
          Check paired outcomes · v{verified.skill.version} · {verified.skill.participants} unique
          participant IDs checked before exclusions · Change is after minus before.
        </p>
      )}
      {missingReport && (
        <p>{missingReport}. The interval describes mean change among complete pairs.</p>
      )}
      {verified.saved && <ReplayComparison saved={verified.saved} run={run} />}
      <BringToChat
        plot={() => intervalFigure(run, label)}
        build={() =>
          snapshot(
            tools[s.operation],
            s.unit || 'Estimate',
            [{ label: 'Estimate', value: o.estimate }],
            [
              label,
              '2,000 bootstrap resamples · 95% percentile interval ' +
                (interval ? interval.map(estimateLabel).join(' to ') : 'collapsed'),
              o.included + ' complete · ' + o.excluded + ' excluded · seed ' + s.seed,
              ...(missingReport ? [missingReport] : []),
            ],
            isSample(table),
          )
        }
      />
      <div className="boot-stat">
        <div>
          <small>{tools[s.operation]}</small>
          <b>
            {estimateLabel(o.estimate)} {s.unit}
          </b>
        </div>
        <div>
          <small>95% percentile interval</small>
          <b>{interval ? interval.map(estimateLabel).join(' to ') : 'Collapsed'}</b>
        </div>
        <div>
          <small>Complete / excluded</small>
          <b>
            {o.included} / {o.excluded}
          </b>
        </div>
      </div>
      {s.y !== null && values.length <= 60 ? (
        <PairedFigure
          key={run.key}
          verified={verified}
          before={table.columns[s.x]}
          after={table.columns[s.y]}
          svg={svg}
        />
      ) : (
        <>
          <svg
            ref={svg}
            viewBox="0 0 640 188"
            role="img"
            aria-label={caption + ' with observed values and percentile interval'}
            fontFamily="Arial, sans-serif"
            fontSize="13"
            fill="#30545d"
          >
            <title>
              {caption} · {s.unit}
            </title>
            <rect width="640" height="188" fill="white" />
            <text x="20" y="23">
              {caption.length > 40 ? caption.slice(0, 39) + '…' : caption} · n = {o.included} ·{' '}
              {s.unit.length > 16 ? s.unit.slice(0, 15) + '…' : s.unit}
            </text>
            {values.map(({ row, value }) => (
              <circle
                key={row}
                cx={x(value)}
                cy={63 + ((row * 19) % 37) - 18}
                r={values.length > 250 ? 2.5 : 4.5}
                opacity={values.length > 250 ? 0.36 : 0.72}
                fill="#388caa"
              >
                <title>
                  Data row {row} · {value}
                </title>
              </circle>
            ))}
            {s.y !== null && lo < 0 && hi > 0 && (
              <line x1={x(0)} x2={x(0)} y1="37" y2="134" stroke="#747681" strokeDasharray="3 3" />
            )}
            {interval && (
              <path
                d={`M ${x(interval[0])} 99 v 20 m 0 -10 H ${x(interval[1])} m 0 -10 v 20`}
                stroke="#087970"
                fill="none"
                style={{ strokeWidth: 3 }}
              />
            )}
            <circle cx={x(o.estimate)} cy="109" r="7" fill="#095953" stroke="white" />
            <path d="M46 138H594" stroke="#bed2d5" />
            {hi === lo ? (
              <text x="320" y="157" textAnchor="middle">
                {format(lo)}
              </text>
            ) : (
              <>
                {ticks.map((f) => (
                  <g key={f}>
                    <path d={`M${46 + 548 * f} 138v4`} stroke="#80a3aa" />
                    <text x={46 + 548 * f} y="157" textAnchor="middle">
                      {format(lo + (hi - lo) * f)}
                    </text>
                  </g>
                ))}
                <text x="46" y="157">
                  {format(lo)}
                </text>
                <text x="594" y="157" textAnchor="end">
                  {format(hi)}
                </text>
              </>
            )}
            <text x="320" y="179" textAnchor="middle">
              Estimate {format(o.estimate)} ·{' '}
              {interval
                ? '95% interval ' + interval.map(format).join(' to ')
                : 'Collapsed interval'}
            </text>
          </svg>
          <p>
            Blue dots show {s.y === null ? 'observations' : 'paired changes (after − before)'}.
            Vertical offsets separate points. Green shows the estimate
            {interval ? ' and interval' : ''}.
          </p>
        </>
      )}
      <p>
        {run.stage && <strong>{stageLabel(run)} · </strong>}
        {run.retryOf && 'Retry · '}Exploratory · 2,000 resamples · Seed {s.seed} · Python{' '}
        {run.profile.python} · Independent rows assumed. Small samples can give unreliable
        intervals.
        {!interval && ' The two percentile endpoints coincided. No interval is shown.'}
      </p>
      {verified.png && (
        <Histogram
          png={verified.png}
          filename={filename}
          label={label + ' (' + s.unit + ')'}
          count={o.included}
          lo={lo}
          hi={hi}
        />
      )}
      <div className="analysis-actions">
        <button
          className="subtle"
          onClick={() =>
            download(
              filename + '.svg',
              new XMLSerializer()
                .serializeToString(svg.current!)
                .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/gu, ''),
              'image/svg+xml',
            )
          }
        >
          <Download size={14} />
          SVG
        </button>
        <button
          className="subtle"
          onClick={() => download(filename + '.py', source, 'text/x-python')}
        >
          Python
        </button>
        <button
          className="subtle"
          onClick={() =>
            download(
              filename + '.json',
              exportBootstrap(verified, figureSource),
              'application/json',
            )
          }
        >
          Run JSON
        </button>
        <button
          className="subtle"
          onClick={() => download(filename + '-input.json', verified.data, 'application/json')}
        >
          Numeric input
        </button>
        <button className="subtle" onClick={exportNotebook} disabled={exporting}>
          <Download size={14} />
          {exporting ? 'Preparing notebook…' : 'Notebook ZIP'}
        </button>
      </div>
      {exportError && <p role="alert">{exportError}</p>}
      <small>
        To reproduce in Jupyter, download Notebook ZIP and Numeric input separately. The ZIP omits
        data and results. The SVG includes observed values. Numeric input includes complete
        measurements and nulls for excluded rows.
      </small>
    </section>
  )
}

function Histogram({
  png,
  filename,
  label,
  count,
  lo,
  hi,
}: {
  png: Blob
  filename: string
  label: string
  count: number
  lo: number
  hi: number
}) {
  return (
    <figure className="bootstrap-histogram">
      <HistogramCanvas
        png={png}
        description={`Histogram of ${label}, ${count} complete values from ${format(lo)} to ${format(hi)}`}
      />
      <figcaption>
        {label} · {count} complete values ·{' '}
        {lo === hi ? 1 : Math.min(30, Math.ceil(Math.sqrt(count)))} {lo === hi ? 'bin' : 'bins'}
      </figcaption>
      <div className="analysis-actions">
        <button className="subtle" onClick={() => download(filename + '-histogram.png', png)}>
          <Download size={14} /> PNG · 300 dpi
        </button>
        <button
          className="subtle"
          onClick={() => download(filename + '-histogram.py', figureSource, 'text/x-python')}
        >
          <Download size={14} /> Histogram Python
        </button>
      </div>
    </figure>
  )
}
