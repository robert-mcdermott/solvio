import { useRef, type RefObject } from 'react'
import { download } from './api'
import { fmt, interval, rate } from './measurementComparison'
import { value } from './visitComparison'
import { reportMethods, type Report } from './comparisonRecord'
import styles from './reportPrint.css?inline'

export function ComparisonReport({
  report,
  chart,
  notes,
}: {
  report: Report
  chart: RefObject<SVGSVGElement | null>
  notes: string[]
}) {
  const article = useRef<HTMLElement>(null)
  const m = report.cohorts[0].methods
  const visits = report.kind === 'visits'
  const name = visits ? 'visit-report' : 'cohort-report'
  function save() {
    if (!article.current || !chart.current) return
    // Only serialize the application's text, tables and SVG, never an uploaded file.
    const doc = article.current.cloneNode(true) as HTMLElement
    const figure = chart.current.cloneNode(true) as SVGSVGElement
    figure.querySelectorAll('[tabindex]').forEach((node) => {
      node.removeAttribute('tabindex')
      node.removeAttribute('role')
      node.removeAttribute('aria-label')
    })
    doc.querySelector('figure')!.append(figure)
    download(
      name + '.html',
      `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solvio research report</title><style>${styles}</style></head><body>${doc.outerHTML}</body></html>`,
      'text/html',
    )
  }
  return (
    <details className="comparison-report">
      <summary>Research report and reproducible methods</summary>
      <div className="pipeline-input">
        <button className="subtle" onClick={save}>
          Save printable report
        </button>
        <button
          className="subtle"
          onClick={() =>
            download(name + '.json', JSON.stringify(report, null, 2), 'application/json')
          }
        >
          Save replay JSON
        </button>
      </div>
      <small>
        Includes cohort labels, measurement titles and aggregate results. The printable file
        includes the current chart. For offline replay, save each matching input separately from
        project Artifacts. Replay matches files by checksum in any order.
      </small>
      <article ref={article}>
        <small>
          Solvio · {visits ? 'Longitudinal sensitivity analysis' : 'Verified Nextflow results'}
        </small>
        <h3>
          {visits ? m.paired!.schedule!.endpoint : m.column} ({m.unit})
        </h3>
        <p>
          {visits && `Day ${report.day} minus baseline. `}Reference cohort is{' '}
          <strong>{report.reference}</strong>. {report.cohorts.length} input{' '}
          {report.cohorts.length === 1 ? 'version' : 'versions'}.
        </p>
        <figure />
        {report.kind === 'verified' ? (
          <div className="cohort-table">
            <table>
              <caption>Results by cohort · differences from reference</caption>
              <thead>
                <tr>
                  {[
                    'Cohort',
                    'Included / total',
                    'Mean',
                    '95% interval',
                    'Mean difference',
                    'Missing rate',
                    'Rate difference (pp)',
                  ].map((t) => (
                    <th key={t}>{t}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {report.cohorts.map(
                  ({ label, methods: r, meanDifference, missingDifferencePoints }) => {
                    const n = r.included + r.excluded
                    return (
                      <tr key={label}>
                        <th scope="row">{label}</th>
                        <td>
                          {r.included} / {n}
                        </td>
                        <td>{fmt(r.result.estimate)}</td>
                        <td>{interval(r.result)}</td>
                        <td>{label === report.reference ? 'Ref' : fmt(meanDifference)}</td>
                        <td>{rate((100 * r.excluded) / n)}</td>
                        <td>{label === report.reference ? 'Ref' : fmt(missingDifferencePoints)}</td>
                      </tr>
                    )
                  },
                )}
              </tbody>
            </table>
          </div>
        ) : (
          report.cohorts.map(({ label, visits: series, methods: r }) => {
            const selected = series.find((v) => v.day === report.day)!
            return (
              <section key={label}>
                <h4>
                  {label} · {r.included + r.excluded} participants
                </h4>
                <p>
                  Day {report.day} · {selected.paired} of {selected.baseline} baseline participants
                  retained ({rate((100 * selected.paired) / selected.baseline)}).{' '}
                  {selected.completeCount} complete at every visit.{' '}
                  {label !== report.reference &&
                    `Differences from reference were ${value(selected.availableDifference)} for available pairs, ${value(selected.completeDifference)} for complete cases and ${fmt(selected.retentionDifferencePoints)} percentage points for retention.`}
                </p>
                <div className="cohort-table">
                  <table>
                    <caption>
                      Mean changes from baseline · dash indicates fewer than two participants
                    </caption>
                    <thead>
                      <tr>
                        {[
                          'Day',
                          'Absent',
                          'No score',
                          'Paired',
                          'Available',
                          'Complete',
                          'Complete − available',
                        ].map((t) => (
                          <th key={t}>{t}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {series.map((v) => (
                        <tr key={v.day} data-selected={v.day === report.day}>
                          <th scope="row">{v.day}</th>
                          <td>{v.absent}</td>
                          <td>{v.missingScore}</td>
                          <td>{v.paired}</td>
                          <td>{value(v.available)}</td>
                          <td>{value(v.complete)}</td>
                          <td>{value(v.shift)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {series
                  .filter((v) => v.reversal)
                  .map((v) => (
                    <p key={v.day}>
                      <strong>Day {v.day}</strong> · Mean change reverses direction in the complete
                      cases.
                    </p>
                  ))}
              </section>
            )
          })
        )}
        <h4>Methods and limitations</h4>
        {[...reportMethods(report), ...notes].map((text) => (
          <p key={text}>{text}</p>
        ))}
        {!visits && <p>Rate differences are in percentage points (pp).</p>}
        <h4>Source inputs</h4>
        {report.cohorts.map(({ label, methods: r }, i) => (
          <section key={label}>
            <p>
              <strong>
                {i + 1}. {label}
              </strong>{' '}
              · {r.title} v{r.version}
            </p>
            {r.paired && (
              <p>
                Original contrast · {r.paired.followup} minus {r.paired.baseline}. Missing baseline
                only {r.paired.missingBaseline}, follow-up only {r.paired.missingFollowup}, both{' '}
                {r.paired.missingBoth}.
                {r.paired.schedule &&
                  ` Rows outside windows ${r.paired.outside}. Complete at every visit ${r.paired.complete}.`}
              </p>
            )}
            <code>Input SHA-256 {r.input}</code>
            {r.paired && <code>Paired input SHA-256 {r.paired.digest}</code>}
            {r.runtime && (
              <code>
                Nextflow session {r.runtime.session} · Image SHA-256 {r.runtime.image}
              </code>
            )}
          </section>
        ))}
        <code>Method SHA-256 {m.method}</code>
        <code>Comparison snapshot SHA-256 {report.snapshot}</code>
      </article>
    </details>
  )
}
