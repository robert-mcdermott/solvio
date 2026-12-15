import { BringToChat } from './ChatResult'
import { groupFigure, groupSummary } from './anndataChart'
import { useRef, useState, useEffect } from 'react'
import { Download, FileChartColumn } from 'lucide-react'
import { download, request } from './api'
import { hash } from './visits'
import {
  coverageIssue,
  verifyCoverage,
  type Coverage,
  type CoveragePlan,
  type VisitPair,
  type Mapping,
  type Inspection,
} from './anndata'
import {
  received,
  manualPlan,
  confirmInventory,
  summaryCheckpoint,
  type Metric,
} from './anndataHistory'
import { SaveAnnData } from './SaveAnnData'
import { workflow, type Proposal } from './anndataPlan'
import './coverage.css'
import { DonorFigure, DonorTable, ChangeTable } from './DonorSummary'
import { BundleExport, renderReview } from './BundleExport'

type Props = {
  report: Inspection
  mapping: Mapping
  file: File
  proposal?: Proposal
  checkpoint?: { preview: Coverage; path: string }
}

export function CoverageReview({ report, mapping, file, proposal, checkpoint }: Props) {
  const paired = proposal?.intent.steps.includes('paired_change')
  const [preview, setPreview] = useState<Coverage | undefined>(checkpoint?.preview)
  const [baseline, setBaseline] = useState('')
  const [followup, setFollowup] = useState('')
  const [result, setResult] = useState<Coverage>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const active = useRef<AbortController | null>(null)
  const issue = coverageIssue(report, mapping)
  useEffect(() => () => active.current?.abort(), [])

  async function run(pair?: VisitPair) {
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
        ...(pair && { pair }),
        operation: pair
          ? 'anndata.paired_change.v1'
          : mapping.measurement
            ? 'anndata.donor_summary.v1'
            : 'anndata.coverage.v1',
        sha256,
        image: report.image,
        mapping,
      }
      const body = await new Blob([JSON.stringify(plan), '\n', input]).arrayBuffer()
      const path = checkpoint ? checkpoint.path + '/paired-change' : 'analysis/anndata/coverage'
      const response = await request(path, 'POST', body, controller.signal)
      const data = await response.json()
      if (data.plan?.operation !== plan.operation)
        throw Error('The returned operation differs from the approved analysis.')
      const checked = received(verifyCoverage(data, report, mapping, pair), response)
      if (checkpoint) confirmInventory(report, response)
      if (paired && !pair) setPreview(checked)
      else setResult(checked)
    } catch (e) {
      if (!controller.signal.aborted)
        setError(e instanceof Error ? e.message : 'Coverage checks failed.')
    } finally {
      active.current = null
      setBusy(false)
    }
  }
  if (result)
    return (
      <>
        <CoverageResults proposal={proposal} data={result} report={report} />
        {preview && (
          <button className="subtle" onClick={() => setResult(undefined)}>
            Review another visit pair
          </button>
        )}
      </>
    )
  if (preview) {
    const levels = preview.groups[0].visits.flatMap((v) => (v.visit === null ? [] : [v.visit]))
    const units = report.inventory.fields[mapping.visit].units
    const ready = baseline && followup && baseline !== followup
    return (
      <section className="ad-notice">
        <strong>Choose two visits for paired change</strong>
        {proposal && !checkpoint && (
          <SaveAnnData checkpoint snapshot={summaryCheckpoint(report, preview, proposal)} />
        )}
        <p>
          Recorded levels of <b>{mapping.visit}</b> ({units ?? 'units unspecified'}). Confirm the
          visit order from the study schedule. The missing category cannot be an endpoint.
        </p>
        <div className="ad-mapping">
          <label>
            Baseline visit
            <select disabled={busy} value={baseline} onChange={(e) => setBaseline(e.target.value)}>
              <option value="">Choose baseline</option>
              {levels.map((level) => (
                <option key={level} disabled={level === followup} value={level}>
                  {level}
                </option>
              ))}
            </select>
          </label>
          <label>
            Follow-up visit
            <select disabled={busy} value={followup} onChange={(e) => setFollowup(e.target.value)}>
              <option value="">Choose follow-up</option>
              {levels.map((level) => (
                <option key={level} disabled={level === baseline} value={level}>
                  {level}
                </option>
              ))}
            </select>
          </label>
        </div>
        {ready && (
          <p>
            For each matched donor, compute median <b>{mapping.measurement}</b> at <b>{followup}</b>{' '}
            minus the median at <b>{baseline}</b>.
          </p>
        )}
        <p>
          Match recorded IDs in <b>{mapping.donor}</b>{' '}
          {mapping.condition
            ? 'within each recorded condition. Exclude missing conditions.'
            : 'across the whole file. Confirm IDs are unique across cohorts.'}{' '}
          Require a usable value at both visits. Approval resends the complete file and selected
          visits to local Podman.
        </p>
        <button
          className="primary"
          disabled={busy || !ready}
          onClick={() => run({ baseline, followup })}
        >
          {busy ? 'Computing…' : 'Approve & run paired change'}
        </button>
        {error && <p role="alert">{error}</p>}
        <DonorTable data={preview} report={report} />
      </section>
    )
  }
  return (
    <section className="ad-notice">
      <strong>
        <FileChartColumn size={18} />
        {mapping.measurement ? 'Review donor summary' : 'Check donor coverage'}
      </strong>
      {issue ? (
        <p>{issue}</p>
      ) : (
        <>
          <p>
            Count distinct IDs in <b>{mapping.donor}</b> by{' '}
            <b>{[mapping.condition, mapping.visit].filter(Boolean).join(' and ')}</b>. Check missing
            annotations
            {mapping.sample ? ' and sample IDs linked to multiple donors' : ''}.
          </p>
          {mapping.measurement && (
            <p>
              Summarize <b>{mapping.measurement}</b> (
              {report.inventory.fields[mapping.measurement].units ?? 'units unspecified'}) using the
              median of recorded values per donor within each group. Omit rows missing a donor ID or
              measurement from these statistics. Donors receive equal weight. Summary values for
              small groups can be identifying. Use public or synthetic measurements only.
            </p>
          )}
          <p>
            Approval resends the complete file and mapping to local Podman. Group labels appear in
            results and exports. Confirm that the grouping fields contain public categories without
            identifiers. No model is used.
          </p>
          <button className="primary" onClick={() => run()} disabled={busy}>
            {busy
              ? 'Computing…'
              : mapping.measurement
                ? 'Approve & run donor summary'
                : 'Approve & run coverage checks'}
          </button>
          {error && <p role="alert">{error}</p>}
        </>
      )}
    </section>
  )
}

type View = {
  data: Coverage
  report: Inspection
  metric: Metric
  proposal?: Proposal
}
function groupName(name: string | null, field: string) {
  return name ?? (field ? '[Missing]' : 'All')
}

function Figure({ data, metric, report }: View) {
  if (metric === 'Paired change') return <DonorFigure data={data} report={report} paired />
  if (metric === 'Donor medians') return <DonorFigure data={data} report={report} />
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
      <title>{title + ' by group'}</title>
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
  return n.toLocaleString('en-US') + ' ' + (n === 1 ? singular : plural)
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
      {mapping.measurement && (
        <p>
          Each donor ID should identify one individual across samples and visits. Each individual
          contributes at most one value per group to these summaries.
        </p>
      )}
      {showPlot && (
        <div className="ad-figure">
          <Figure data={data} report={report} metric={metric} />
        </div>
      )}
      {data.plan.pair && <ChangeTable data={data} report={report} />}
      {mapping.measurement && <DonorTable data={data} report={report} />}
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
      (proposal?.intent.steps.includes('change_plot')
        ? 'Paired change'
        : proposal?.intent.steps.includes('summary_plot')
          ? 'Donor medians'
          : proposal?.intent.steps.includes('observation_plot')
            ? 'Observations'
            : 'Donors'),
  )
  const [error, setError] = useState('')
  const ref = useRef<HTMLElement>(null)
  useEffect(() => {
    if (savedMetric === undefined) ref.current?.scrollIntoView({ block: 'start' })
  }, [])
  const props = { data, metric, report, proposal }
  const review = {
    report,
    coverage: data,
    metric: showPlot ? metric : null,
    proposal: proposal ?? manualPlan(data),
  }
  const findings = <Findings {...props} />
  const chart = groupFigure(
    data,
    report,
    showPlot
      ? metric
      : data.plan.pair
        ? 'Paired change'
        : data.plan.mapping.measurement
          ? 'Donor medians'
          : 'Donors',
  )
  const measures: Metric[] = ['Donors', 'Observations']
  if (data.plan.mapping.measurement) measures.unshift('Donor medians')
  if (data.plan.pair) measures.unshift('Paired change')
  const stem =
    (data.plan.pair
      ? 'solvio-paired-change-'
      : data.plan.mapping.measurement
        ? 'solvio-donor-summary-'
        : 'solvio-coverage-') + data.plan.sha256.slice(0, 8)
  function svg() {
    const figure = ref.current?.querySelector('svg[role="img"]')
    if (figure)
      download(
        stem + '-' + metric.toLowerCase().replace(' ', '-') + '.svg',
        new XMLSerializer().serializeToString(figure),
        'image/svg+xml',
      )
  }
  async function printable() {
    try {
      const { html } = await renderReview({ review, findings })
      download(stem + '.html', html, 'text/html')
    } catch {
      setError('Unable to prepare the printable report. Download the JSON to keep the results.')
    }
  }
  return (
    <section ref={ref} className="ad-results">
      <h2>
        {data.plan.pair
          ? 'Within-donor change'
          : data.plan.mapping.measurement
            ? 'Donor-level summary'
            : 'Donor coverage'}
      </h2>
      <div className="ad-actions">
        {showPlot && (
          <>
            {measures.map((m) => (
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
          {data.plan.mapping.measurement ? 'Summary JSON' : 'Coverage JSON'}
        </button>
        <BundleExport
          key={'bundle-' + metric}
          review={review}
          findings={findings}
          figure={showPlot ? <Figure {...props} /> : undefined}
        />
        {savedMetric === undefined && <SaveAnnData key={metric} snapshot={review} />}
      </div>
      {error && <p role="alert">{error}</p>}
      <BringToChat
        allowSynthetic
        build={() => groupSummary(chart, data, report)}
        plot={showPlot ? () => chart : undefined}
        note={
          savedMetric === undefined
            ? 'Chat excludes the file, inventory and draft.'
            : 'Saving starts a new project chat without the original file.'
        }
      />
      {findings}
    </section>
  )
}
