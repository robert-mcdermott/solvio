import { CohortLiterature, type LiteratureAction } from './CohortLiterature'
import { ComparisonReport } from './ComparisonReport'
import { verifiedReport } from './comparisonRecord'
import { VisitComparisonPanel } from './VisitComparisonPanel'
import { comparableVisits } from './visitComparison'
import { useEffect, useRef, useState } from 'react'
import { ChartNoAxesCombined, Download } from 'lucide-react'
import { api, download } from './api'
import { fit } from './PlotTools'
import {
  comparisonNotes,
  comparisonSummary,
  fmt,
  interval,
  incompatible,
  missing,
  plotDomain,
  plotTicks,
  rate,
  total,
  type CompareMeans,
  type VerifiedMean,
  type ReviewedInput,
  reviewMissing,
  type MeanComparison,
} from './measurementComparison'
import './cohortComparison.css'

export function ComparisonPicker({
  project,
  initial,
  visits,
  save,
  close,
  workflow,
}: {
  project: string
  initial?: string
  visits: boolean
  save: (
    action: Omit<CompareMeans, 'action'> & { action: 'compareMeans' | 'compareVisits' },
  ) => Promise<void>
  close: () => void
  workflow: () => void
}) {
  const minimum = visits ? 1 : 2
  const [items, setItems] = useState<(VerifiedMean | ReviewedInput)[]>()
  const [chosen, choose] = useState<string[]>([])
  const [labels, rename] = useState<Record<string, string>>({})
  const [confirmed, confirm] = useState(false)
  const [reviewed, acknowledge] = useState(false)
  const [busy, wait] = useState(false)
  const [error, report] = useState('')
  useEffect(() => {
    let active = true
    api<{ rows: (VerifiedMean | ReviewedInput)[] }>(
      'projects/' + project + '/measurements' + (visits ? '?view=visits' : ''),
    )
      .then(({ rows }) => {
        if (!active) return
        const start = rows.find((r) => r.spec.artifact === initial)
        setItems(rows)
        choose(start ? [start.run] : [])
        rename(
          Object.fromEntries(
            rows.map((r) => [r.run, r.spec.title.slice(0, 39) + ' v' + r.spec.version]),
          ),
        )
      })
      .catch((e) => {
        if (active) report(e.message)
      })
    return () => {
      active = false
    }
  }, [project, initial, visits])
  const rows = chosen.map((id) => items!.find((r) => r.run === id)!)
  const names = chosen.map((id) => labels[id].trim().toLowerCase())
  const distinct = names.every(Boolean) && new Set(names).size === rows.length
  const missingValues = rows.some(reviewMissing)
  function toggle(id: string) {
    choose(chosen.includes(id) ? chosen.filter((key) => key !== id) : [...chosen, id])
    confirm(false)
    acknowledge(false)
  }
  async function submit() {
    wait(true)
    report('')
    try {
      await save({
        action: visits ? 'compareVisits' : 'compareMeans',
        selections: rows.map(({ run, checksum }) => ({ run, checksum, label: labels[run].trim() })),
        confirmed,
        missingReviewed: reviewed,
      })
    } catch (e) {
      report((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <section
      className="pipeline-card cohorts"
      aria-label={visits ? 'Choose longitudinal cohorts' : 'Choose verified results'}
    >
      <header>
        <ChartNoAxesCombined size={18} />
        Project measurements<span>{chosen.length} of 8 selected</span>
      </header>
      <h3>{visits ? 'Compare longitudinal cohorts' : 'Compare verified results'}</h3>
      <p>
        {visits
          ? 'Choose a saved visit review for a complete-case sensitivity check, or compare up to eight cohorts on the same schedule. Your first selection is the reference. No Nextflow run is required.'
          : 'Select two to eight inputs from your chats in this project. Each version shows its latest verified run. Choose the reference first.'}
      </p>
      {!items && !error && <p role="status">Checking saved results…</p>}
      {items && items.length < minimum && (
        <p className="notice">
          {visits
            ? 'Choose Project workflow, then Try longitudinal example. Save the review and choose Compare visits.'
            : 'You need two verified input versions. Use a different cohort or a new version of a saved workflow. Repeating a run on the same version counts once.'}
        </p>
      )}
      {initial && items && !items.some((r) => r.spec.artifact === initial) && (
        <p className="notice">The original input or run is no longer available here.</p>
      )}
      <fieldset disabled={busy}>
        <div className="cohort-list">
          {items?.map((r) => {
            const { run, spec } = r
            const selected = chosen.includes(run)
            const reason = !selected && rows.length ? incompatible(rows[0], r) : ''
            return (
              <div className="cohort-item" data-on={selected} key={run}>
                <label>
                  <input
                    type="checkbox"
                    checked={selected}
                    disabled={!!reason || (!selected && chosen.length === 8)}
                    onChange={() => toggle(run)}
                  />
                  <span>
                    <strong>
                      {spec.title} · v{spec.version}
                    </strong>{' '}
                    {run === chosen[0] && ' · Reference'}
                    <small>
                      {spec.column} ({spec.unit}) · {new Date(r.date).toLocaleDateString()}
                      {'estimate' in r && typeof r.estimate === 'number'
                        ? ' · Mean ' + fmt(r.estimate)
                        : ''}
                    </small>
                    <small>
                      {spec.included} observed · {spec.excluded} missing ({rate(missing(r))})
                    </small>
                    {spec.paired?.longitudinal && (
                      <small>
                        Days {spec.paired.longitudinal.schedule.days.join(', ')} (±
                        {spec.paired.longitudinal.schedule.tolerance}) ·{' '}
                        {spec.paired.longitudinal.complete}/{spec.paired.longitudinal.participants}{' '}
                        complete at all visits
                      </small>
                    )}
                    {selected && spec.paired?.longitudinal && (
                      <small>
                        Scores by day ·{' '}
                        {spec.paired.longitudinal.visits
                          .map(
                            (v) =>
                              'D' +
                              v.day +
                              ' ' +
                              v.observed +
                              '/' +
                              spec.paired!.longitudinal!.participants,
                          )
                          .join(' · ')}
                      </small>
                    )}
                    {reason && <strong>{reason}</strong>}
                  </span>
                </label>
                {selected && (
                  <label className="cohort-name">
                    Cohort label
                    <input
                      maxLength={50}
                      value={labels[run]}
                      onChange={(e) => rename({ ...labels, [run]: e.target.value })}
                    />
                  </label>
                )}
              </div>
            )
          })}
        </div>
        {rows.length >= minimum && (
          <>
            {!distinct && <p className="notice">Give each cohort a distinct label.</p>}
            {comparisonNotes(rows).map((note) => (
              <p key={note} className="notice">
                {note}
              </p>
            ))}
            <label>
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => confirm(e.target.checked)}
              />
              I checked that the endpoint, visit, scoring scale and unit of observation match.
            </label>
            {missingValues && (
              <label>
                <input
                  type="checkbox"
                  checked={reviewed}
                  onChange={(e) => acknowledge(e.target.checked)}
                />
                I reviewed the missing counts and rates for each group, including any gaps between
                visits.
              </label>
            )}
          </>
        )}
      </fieldset>
      <small>
        Only matching column names, units and methods can be compared. Saving copies summaries into
        this chat. No model call or new run.
      </small>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <footer>
        <div>
          <button
            className="primary"
            disabled={
              busy ||
              rows.length < minimum ||
              !distinct ||
              !confirmed ||
              (missingValues && !reviewed)
            }
            onClick={() => void submit()}
          >
            Add comparison to chat
          </button>
          <button className="subtle" disabled={busy} onClick={workflow}>
            Project workflow
          </button>
          <button className="link" disabled={busy} onClick={close}>
            Back to chat
          </button>
        </div>
      </footer>
    </section>
  )
}

export function ComparisonCard({
  review,
  literature,
  draft,
}: {
  literature?: LiteratureAction
  review: MeanComparison
  draft?: (text: string) => void
}) {
  const { rows } = review
  const [coverage, showMissing] = useState(false)
  const [ref, reference] = useState(0)
  const base = rows[ref]
  const image = useRef<SVGSVGElement>(null)
  const [low, high] = plotDomain(rows, coverage)
  const x = (v: number) => 199 + 348 * ((v - low) / (high - low))
  const height = 134 + rows.length * 57
  const unit = base.spec.unit
  const title = base.spec.column
  const summary = comparisonSummary(rows, base, coverage)
  const color = '#096961'
  const alt = '#3a56a6'
  const ticks = coverage ? [0, 25, 50, 75, 100] : plotTicks(low, high)
  const axis = ticks.map((n) => Number(n.toPrecision(4)))
  const exact = new Set(axis).size < ticks.length
  function svgDownload() {
    if (image.current)
      download(
        coverage ? 'missing-observations.svg' : 'cohort-means.svg',
        new XMLSerializer().serializeToString(image.current),
        'image/svg+xml',
      )
  }
  return (
    <section className="pipeline-card cohorts" aria-label="Verified cohort comparison">
      <header>
        <ChartNoAxesCombined size={18} />
        Cohort comparison<span>{rows.length} verified results</span>
      </header>
      <h3>
        {title} ({unit})
      </h3>
      <div className="cohort-options">
        <div role="group" aria-label="Plot measure">
          {['Mean and interval', 'Missing data'].map((name, i) => (
            <button key={name} aria-pressed={coverage === !!i} onClick={() => showMissing(!!i)}>
              {name}
            </button>
          ))}
        </div>
        <label>
          Reference
          <select value={ref} onChange={(e) => reference(Number(e.target.value))}>
            {rows.map((r, i) => (
              <option value={i} key={r.run}>
                {r.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="cohort-figure">
        <svg
          ref={image}
          xmlns="http://www.w3.org/2000/svg"
          role="group"
          aria-label={
            coverage ? 'Missing rates by cohort' : 'Cohort means and 95% bootstrap intervals'
          }
          viewBox={'0 0 780 ' + height}
          width="780"
          height={height}
          fontFamily="Arial, sans-serif"
          fontSize="14"
          fill="#183043"
        >
          <title>
            {title} ({unit})
          </title>
          <desc>{summary}</desc>
          <rect width="780" height={height} fill="white" />
          <text x="18" y="27" fontSize="17" fontWeight="bold">
            {fit(title + ' (' + unit + ')', 735, 17)}
          </text>
          <g fill="#526377" fontWeight="bold" fontSize="13">
            <text x="18" y="54">
              Cohort · version
            </text>
            <text x="199" y="54">
              {coverage ? 'Missing observations (%)' : 'Mean and 95% bootstrap interval'}
            </text>
            <text x="757" textAnchor="end" y="54">
              {coverage ? 'Missing / total' : 'Mean [limits]'}
            </text>
          </g>
          {ticks.map((v, i) => (
            <g key={i}>
              <line x1={x(v)} x2={x(v)} y1="65" y2={height - 62} stroke="#dae4e8" />
              <text x={x(v)} y={height - 42} textAnchor="middle" fontSize="12" fill="#526377">
                {exact ? (v - low).toExponential(2) : axis[i]}
                {coverage ? '%' : ''}
              </text>
            </g>
          ))}
          <line
            x1={x(coverage ? missing(base) : base.estimate)}
            x2={x(coverage ? missing(base) : base.estimate)}
            y1="65"
            y2={height - 62}
            stroke={color}
            strokeDasharray="4 4"
          />
          {rows.map((r, i) => {
            const y = 90 + i * 57
            const ink = ref === i ? color : alt
            const bounds = r.interval95
            const label = coverage
              ? rate(missing(r)) + ' · ' + r.spec.excluded + ' / ' + total(r)
              : fmt(r.estimate) +
                (bounds ? ' [' + fmt(bounds[0]) + ', ' + fmt(bounds[1]) + ']' : ' [unavailable]')
            return (
              <g
                className="cohort-row"
                key={r.run}
                transform={'translate(0 ' + y + ')'}
                tabIndex={0}
                role="button"
                aria-pressed={ref === i}
                aria-label={'Use ' + r.label + ' as reference'}
                onClick={() => reference(i)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    reference(i)
                  }
                }}
              >
                <title>
                  {r.label} · {label} · Set reference
                </title>
                <rect
                  x="7"
                  y="-25"
                  width="766"
                  height="51"
                  rx="6"
                  fill={ref === i ? '#ddf3ed' : 'transparent'}
                  fillOpacity=".6"
                />
                <text x="18" y="-2" fontWeight="bold">
                  {fit(r.label, 159, 14)}
                </text>
                <text x="18" y="16" fontSize="12" fill="#526377">
                  {ref === i ? 'Ref · ' : ''}v{r.spec.version} · n = {r.spec.included}
                </text>
                {coverage ? (
                  <>
                    <rect
                      x={x(0)}
                      y="-7"
                      width={x(missing(r)) - x(0)}
                      height="14"
                      rx="3"
                      fill={ink}
                    />
                    <circle cx={x(missing(r))} cy="0" r="3" fill={ink} />
                  </>
                ) : (
                  <>
                    {bounds && (
                      <path
                        d={
                          'M' +
                          x(bounds[0]) +
                          ' -6v12 M' +
                          x(bounds[1]) +
                          ' -6v12 M' +
                          x(bounds[0]) +
                          ' 0H' +
                          x(bounds[1])
                        }
                        fill="none"
                        stroke={ink}
                        strokeWidth="2.5"
                      />
                    )}
                    <circle cx={x(r.estimate)} r="6" fill={ink} stroke="white" strokeWidth="1.5" />
                  </>
                )}
                <text
                  x="757"
                  y="5"
                  textAnchor="end"
                  fontSize="14"
                  {...(label.length > 24
                    ? { textLength: 192, lengthAdjust: 'spacingAndGlyphs' }
                    : {})}
                >
                  {label}
                </text>
              </g>
            )
          })}
          <text x="18" y={height - 14} fontSize="12" fill="#526377">
            {exact ? 'Axis shows offset from ' + low + '. ' : ''}
            {coverage
              ? 'Missing fraction of all input rows.'
              : 'Percentile bootstrap · 2,000 resamples · seed 42. n counts observed rows.'}{' '}
            Dashed line marks reference.
          </text>
        </svg>
      </div>
      <small>
        Choose a row to change the reference. Differences are descriptive. Participant overlap is
        unknown. The intervals apply to individual means.
      </small>
      <div className="cohort-table">
        <table>
          <caption aria-live="polite">
            {coverage ? 'Missing rate' : 'Mean'} differences from {base.label} ·{' '}
            {coverage ? 'percentage points' : unit}
          </caption>
          <thead>
            <tr>
              <th>Cohort</th>
              <th>Mean</th>
              <th>95% interval</th>
              <th>Missing / total</th>
              <th>{coverage ? 'Rate difference' : 'Mean difference'}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => {
              const delta = coverage ? missing(r) - missing(base) : r.estimate - base.estimate
              return (
                <tr key={r.run}>
                  <th scope="row">
                    {i + 1} · {r.label}
                  </th>
                  <td>{fmt(r.estimate)}</td>
                  <td>{interval(r)}</td>
                  <td>
                    {r.spec.excluded} / {total(r)} ({rate(missing(r))})
                  </td>
                  <td>{r === base ? 'Reference' : (delta > 0 ? '+' : '') + fmt(delta)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {comparableVisits(rows) && (
        <details>
          <summary>Compare all visits and complete cases</summary>
          <VisitComparisonPanel rows={rows} digest={review.digest} draft={draft} />
        </details>
      )}
      {comparisonNotes(rows).map((n) => (
        <p className="notice" key={n}>
          {n}
        </p>
      ))}
      {literature && <CohortLiterature review={review} reference={ref} action={literature} />}
      <ComparisonReport
        report={verifiedReport(rows, ref, review.digest)}
        chart={image}
        notes={comparisonNotes(rows)}
      />
      <details>
        <summary>Source runs and workflow versions</summary>
        {rows.map((r) => (
          <p key={r.run}>
            <strong>{r.label}</strong> · {r.spec.title} v{r.spec.version} ·{' '}
            {new Date(r.date).toLocaleString()}
            <br />
            Observed mean {r.estimate} · 95% interval {r.interval95?.join(' to ') ?? 'unavailable'}
            <br />
            Session <code>{r.session}</code>
            <br />
            Input SHA-256 <code>{r.spec.input}</code>
          </p>
        ))}
        Method SHA-256 <code>{base.spec.method}</code>
      </details>
      <footer>
        <div>
          {draft && (
            <button
              className="primary"
              onClick={() =>
                draft(
                  summary +
                    '\n\nWhat limits this comparison, including missing observations and possible cohort overlap?',
                )
              }
            >
              Draft follow-up
            </button>
          )}
          <button className="subtle" onClick={svgDownload}>
            <Download size={15} />
            Save SVG
          </button>
          <button
            className="subtle"
            onClick={() =>
              download(
                'cohort-comparison.json',
                JSON.stringify(
                  { comparison: review, view: coverage ? 'missing' : 'mean', reference: base.run },
                  null,
                  2,
                ),
                'application/json',
              )
            }
          >
            Comparison JSON
          </button>
        </div>
      </footer>
    </section>
  )
}
