import { useRef, useState, useEffect } from 'react'
import { Download, FileChartColumn } from 'lucide-react'
import { download, request } from './api'
import { hash } from './visits'
import {
  coverageIssue,
  verifyCoverage,
  type Coverage,
  type CoveragePlan,
  type Mapping,
  type Inspection,
} from './anndata'
import { received, manualPlan, type Metric } from './anndataHistory'
import { SaveAnnData } from './SaveAnnData'
import { stepNames, workflow, type Proposal } from './anndataPlan'
import './coverage.css'
import styles from './coverage.css?inline'

type Props = { report: Inspection; mapping: Mapping; file: File; proposal?: Proposal }

export function CoverageReview({ report, mapping, file, proposal }: Props) {
  const [result, setResult] = useState<Coverage>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const active = useRef<AbortController | null>(null)
  const issue = coverageIssue(report, mapping)
  useEffect(() => () => active.current?.abort(), [])

  async function run() {
    if (issue || active.current) return
    const controller = new AbortController()
    active.current = controller
    setBusy(true)
    setError('')
    try {
      const input = await file.arrayBuffer()
      const sha256 = await hash(input)
      if (sha256 !== report.inventory.sha256)
        throw Error('File changed. Inspect the original again.')
      const plan: CoveragePlan = {
        operation: 'anndata.coverage.v1',
        sha256,
        image: report.image,
        mapping,
      }
      const body = await new Blob([JSON.stringify(plan), '\n', input]).arrayBuffer()
      const response = await request('analysis/anndata/coverage', 'POST', body, controller.signal)
      setResult(received(verifyCoverage(await response.json(), report, mapping), response))
    } catch (e) {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : 'Coverage checks failed.')
    } finally {
      active.current = null
      setBusy(false)
    }
  }
  if (result) return <CoverageResults proposal={proposal} data={result} report={report} />
  return (
    <section className="ad-notice">
      <strong>
        <FileChartColumn size={18} />
        Check donor coverage
      </strong>
      {issue ? (
        <p>{issue}</p>
      ) : (
        <>
          <p>
            Count distinct IDs in <b>{mapping.donor}</b> by{' '}
            <b>{[mapping.condition, mapping.visit].filter(Boolean).join(' and ')}</b>. Check missing
            annotations{mapping.sample ? ' and sample IDs linked to multiple donors' : ''}.
          </p>
          <p>
            Approval resends the complete file and mapping to local Podman. Group labels appear in
            results and exports. Confirm that the grouping fields contain public categories without
            identifiers. No model is used.
          </p>
          <button className="primary" onClick={run} disabled={busy}>
            {busy ? 'Checking coverage…' : 'Approve & run coverage checks'}
          </button>
          {error && <p role="alert">{error}</p>}
        </>
      )}
    </section>
  )
}

type View = { data: Coverage; report: Inspection; metric: Metric; proposal?: Proposal }
function groupName(name: string | null, field: string) {
  return name ?? (field ? '[Missing]' : 'All')
}

function Figure({ data, metric, report }: View) {
  const { mapping } = data.plan
  const rows = data.groups.flatMap((group) =>
    group.visits.map((v, i) => ({
      condition: groupName(group.condition, mapping.condition),
      visit: groupName(v.visit, mapping.visit),
      value: metric === 'Donors' ? v.counts.donor.distinct : v.counts.observations,
      missing:
        (mapping.condition && group.condition === null) || (mapping.visit && v.visit === null),
      first: i === 0,
    })),
  )
  const peak = Math.max(1, ...rows.map((r) => r.value))
  const step = Math.max(1, Math.ceil(peak / 4))
  const stop = Math.ceil(peak / step)
  const widthFor = (labels: string[]) => Math.max(105, ...labels.map((s) => s.length * 11 + 25))
  const visitX = 18 + widthFor(rows.map((r) => r.condition))
  const left = visitX + widthFor(rows.map((r) => r.visit))
  const plot = 390
  const unit = report.inventory.fields[mapping.visit]?.units
  const width = Math.max(left + plot + 78, (unit?.length ?? 0) * 9 + 200)
  const height = rows.length * 31 + 113

  const title = metric === 'Donors' ? 'Distinct donor IDs' : 'Observations'
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={'0 0 ' + width + ' ' + height}
      width={width}
      height={height}
      role="img"
      aria-label={title + ' by group'}
      fontFamily="Arial, sans-serif"
      fontSize="13"
      fill="#1e3146"
    >
      <title>{title} by group</title>
      <desc>
        Counts include recorded group labels and a separate missing category. Input SHA-256{' '}
        {data.plan.sha256}
      </desc>
      <rect width={width} height={height} fill="#fff" />
      {unit && (
        <text x={width - 18} y={26} textAnchor="end">
          Visit unit · {unit}
        </text>
      )}
      <g fontWeight="bold">
        <text x="18" y="26" fontSize="17">
          {title}
        </text>
        <text x="18" y="53">
          Condition
        </text>
        <text x={visitX} y="53">
          Visit
        </text>
      </g>
      {Array.from({ length: stop + 1 }, (_, i) => {
        const x = left + (i * plot) / stop
        return (
          <g key={i}>
            <path d={'M' + x + ' 62V' + (height - 46)} stroke="#d4dce2" />
            <text x={x} y={53} textAnchor="middle">
              {step * i}
            </text>
          </g>
        )
      })}
      {rows.map((row, i) => {
        const extent = (row.value / (stop * step)) * plot
        return (
          <g key={i} transform={'translate(0 ' + (80 + i * 31) + ')'}>
            {row.first && <path d={'M18 -17H' + (width - 16)} stroke="#ccd6df" />}
            <text x={18} y={4}>
              {row.first ? row.condition : ''}
            </text>
            <text x={visitX} y={4}>
              {row.visit}
            </text>
            <rect
              x={left}
              y={-9}
              width={extent}
              height={18}
              fill={row.missing ? '#687785' : '#186697'}
            />
            <text x={left + extent + 8} y={4} fontWeight="bold">
              {row.value}
            </text>
          </g>
        )
      })}
      <text x={18} y={height - 23} fontSize="12" fill="#465768">
        {metric === 'Donors'
          ? 'Each ID counts once per row. Missing IDs are excluded.'
          : 'Each observation counts once, including those without donor IDs.'}
      </text>
    </svg>
  )
}

function numberOf(n: number, singular: string, plural = singular + 's') {
  return n.toLocaleString() + ' ' + (n === 1 ? singular : plural)
}

function Findings({ data, report, metric, proposal }: View) {
  const showVisits = !proposal || proposal.intent.steps.includes('complete_visits')
  const showPlot = !proposal || proposal.intent.steps.some((s) => s.endsWith('_plot'))
  const { mapping } = data.plan
  const { counts, groups } = data
  const empty = groups.flatMap((g) =>
    g.visits.filter(
      (v) =>
        !v.counts.observations &&
        (!mapping.condition || g.condition !== null) &&
        (!mapping.visit || v.visit !== null),
    ),
  )
  const sizes = groups.filter((g) => g.condition !== null).map((g) => g.counts.donor.distinct)
  return (
    <article className="ad-findings">
      <p>
        <b>{numberOf(counts.donor.distinct, 'distinct donor ID')}</b> across{' '}
        {numberOf(counts.observations, 'observation')}.{' '}
        {numberOf(counts.donor.missing, 'observation')}{' '}
        {counts.donor.missing === 1 ? 'lacks' : 'lack'} a donor ID.
        {sizes.length > 1 && (
          <>
            {' '}
            Donor counts range from {Math.min(...sizes)} to {Math.max(...sizes)} across named
            conditions.
          </>
        )}
      </p>
      {showPlot && (
        <div className="ad-figure">
          <Figure data={data} report={report} metric={metric} />
        </div>
      )}
      <h4>Coverage by condition</h4>
      <div className="ad-grid">
        <table>
          <thead>
            <tr>
              <th>Condition</th>
              <th>Observations</th>
              <th>Donors</th>
              {showVisits && <th>At every visit</th>}
            </tr>
          </thead>
          <tbody>
            {groups.map((g, i) => (
              <tr key={i}>
                <th>{groupName(g.condition, mapping.condition)}</th>
                <td>{g.counts.observations}</td>
                <td>{g.counts.donor.distinct}</td>
                {showVisits && <td>{g.at_all_visits ?? '—'}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {showVisits && (
        <p>
          For each condition, “At every visit” counts donors present at all visit levels recorded in
          the file. Missing visits are excluded. A dash means fewer than two visit levels were
          available. Check the study schedule before interpreting gaps.
        </p>
      )}
      <ul>
        {!!empty.length && (
          <li>
            {numberOf(empty.length, 'condition and visit combination')}{' '}
            {empty.length === 1 ? 'has' : 'have'} no observations.
          </li>
        )}
        {!!data.shared_donors && (
          <li>
            {numberOf(data.shared_donors, 'donor ID')}{' '}
            {data.shared_donors === 1 ? 'occurs' : 'occur'} in multiple named conditions. Avoid
            adding group counts.
          </li>
        )}
        {!!data.conflicting_samples && (
          <li>
            {numberOf(data.conflicting_samples, 'sample ID')}{' '}
            {data.conflicting_samples === 1 ? 'maps' : 'map'} to multiple donors. Review sample
            identity before comparing groups.
          </li>
        )}
        {(['condition', 'visit', 'sample'] as const)
          .filter((role) => mapping[role] && report.inventory.fields[mapping[role]].missing > 0)
          .map((role) => (
            <li key={role}>
              Missing {role} annotations ·{' '}
              {numberOf(report.inventory.fields[mapping[role]].missing, 'observation')}
            </li>
          ))}
      </ul>
      <h4>Observation breakdown</h4>
      <div className="ad-grid">
        <table>
          <thead>
            <tr>
              <th>Condition</th>
              <th>Visit</th>
              <th>Observations</th>
              <th>Donors</th>
              <th>No donor ID</th>
              {mapping.sample && (
                <>
                  <th>Samples</th>
                  <th>No sample ID</th>
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {groups.flatMap((g, i) =>
              g.visits.map((v, j) => (
                <tr key={i + '-' + j}>
                  <th>{groupName(g.condition, mapping.condition)}</th>
                  <td>{groupName(v.visit, mapping.visit)}</td>
                  <td>{v.counts.observations}</td>
                  <td>{v.counts.donor.distinct}</td>
                  <td>{v.counts.donor.missing}</td>
                  {v.counts.sample && (
                    <>
                      <td>{v.counts.sample.distinct}</td>
                      <td>{v.counts.sample.missing}</td>
                    </>
                  )}
                </tr>
              )),
            )}
          </tbody>
        </table>
      </div>
      <p>
        Donors and samples are distinct recorded IDs within each row. Missing IDs contribute
        observations only. All counts are descriptive. They cannot establish independent replicates,
        dropout or treatment effects.
      </p>
    </article>
  )
}

export function CoverageResults({
  savedMetric,
  data,
  report,
  proposal,
}: {
  savedMetric?: Metric | null
  data: Coverage
  report: Inspection
  proposal?: Proposal
}) {
  const showPlot = !proposal || proposal.intent.steps.some((s) => s.endsWith('_plot'))
  const [metric, setMetric] = useState<Metric>(
    savedMetric ??
      (proposal?.intent.steps.includes('observation_plot') ? 'Observations' : 'Donors'),
  )
  const [error, setError] = useState('')
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    if (savedMetric === undefined) ref.current?.scrollIntoView({ block: 'start' })
  }, [])
  const props = { data, metric, report, proposal }
  const stem = 'solvio-coverage-' + data.plan.sha256.slice(0, 8)
  function svg() {
    const figure = ref.current?.querySelector('svg[role="img"]')
    if (figure)
      download(
        stem + '-' + metric.toLowerCase() + '.svg',
        new XMLSerializer().serializeToString(figure),
        'image/svg+xml',
      )
  }
  async function printable() {
    try {
      const { renderToStaticMarkup } = await import('react-dom/server')
      const content = renderToStaticMarkup(
        <main className="ad-print">
          <h1>Solvio · Donor coverage</h1>
          <Findings {...props} />
          <h2>Methods and provenance</h2>
          {proposal && (
            <p>
              Analysis plan v1 · {proposal.source}
              {proposal.edited ? ' · Edited' : ''}
              <br />
              {proposal.intent.steps.map((step) => stepNames[step]).join(' → ')}
            </p>
          )}
          {proposal?.reusedWorkflowSha256 && (
            <p>Workflow SHA-256 · {proposal.reusedWorkflowSha256}</p>
          )}
          <p>
            AnnData observation annotations only. Blank, masked and nonfinite values and missing
            categorical codes are excluded from distinct counts. Unmapped dimensions are pooled.
            Group labels come from the selected fields.
          </p>
          <p>
            {Object.entries(data.plan.mapping)
              .map(([key, name]) => key + ' · ' + (name || 'unmapped'))
              .join(' / ')}
          </p>
          <p>
            {data.plan.operation} · Python {report.environment.python} · h5py{' '}
            {report.environment.h5py} · NumPy {report.environment.numpy}
          </p>
          <p>Input SHA-256 · {data.plan.sha256}</p>
          <p>Image · {data.plan.image}</p>
          <p>Script · {report.environment.script}</p>
          <p>Lockfile · {report.environment.lock}</p>
        </main>,
      )
      download(
        stem + '.html',
        `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Solvio · Donor coverage</title><style>${styles}</style></head><body>${content}</body></html>`,
        'text/html',
      )
    } catch {
      setError('Unable to prepare the printable report. Download the JSON to keep the results.')
    }
  }
  return (
    <section ref={ref} className="ad-results">
      <h2>Donor coverage</h2>
      <div className="ad-actions">
        {showPlot && (
          <>
            {(['Donors', 'Observations'] as const).map((m) => (
              <button
                key={m}
                className={m === metric ? 'primary' : 'subtle'}
                aria-pressed={m === metric}
                onClick={() => setMetric(m)}
              >
                {m}
              </button>
            ))}
            <button className="subtle" onClick={svg}>
              <Download size={16} />
              Figure SVG
            </button>
          </>
        )}
        <button className="subtle" onClick={printable}>
          Printable report
        </button>
        <button
          className="subtle"
          onClick={() =>
            download(
              stem + '.json',
              JSON.stringify(
                {
                  report,
                  coverage: data,
                  workflow: proposal ? workflow(proposal) : undefined,
                  displayedFigure: showPlot ? metric : null,
                },
                null,
                2,
              ),
              'application/json',
            )
          }
        >
          Coverage JSON
        </button>
        {savedMetric === undefined && (
          <SaveAnnData
            key={metric}
            snapshot={{
              report,
              coverage: data,
              proposal: proposal ?? manualPlan(data),
              metric: showPlot ? metric : null,
            }}
          />
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <Findings {...props} />
    </section>
  )
}
