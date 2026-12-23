import { StoredSites } from './StoredSites'
import { comparisons, investigationSections, effectScale, limitations } from './storedInvestigation'
import { storedReport } from './storedReport'
import { useRef } from 'react'
import { download, type Attachment } from './api'
import type { Fit } from './storageSummary'

export function StoredEstimates({
  fit,
  siteFindings,
  title,
  summary,
  plan,
  sources,
  printOnly,
}: {
  printOnly?: boolean
  fit: Fit
  siteFindings?: import('./api').Turn['plan']['siteFindings']
  title: string
  summary: string
  plan?: Attachment['storedPlan']
  sources: NonNullable<Attachment['inspection']>[]
}) {
  const ref = useRef<SVGSVGElement>(null)
  const sites = fit.investigation?.sites
  const terms = comparisons(fit)
  const sections = investigationSections(fit)
  const subtitle = summary.split(' · ').slice(0, 2).join(' · ')
  const scale = effectScale(fit)
  const ratio = scale !== 'Estimate'
  const reference = ratio ? 1 : 0
  const transform = ratio ? Math.log : (n: number) => n
  const min = Math.min(reference, ...terms.map((t) => t.low))
  const max = Math.max(reference, ...terms.map((t) => t.high))
  const x = (n: number) =>
    20 + (540 * (transform(n) - transform(min))) / (transform(max) - transform(min) || 1)
  const fmt = (n: number) => String(+n.toPrecision(5))
  function save(report = false) {
    if (!ref.current) return
    const plot = ref.current.cloneNode(true) as SVGSVGElement
    plot.setAttribute('color', '#20344c')
    plot.querySelectorAll('circle').forEach((dot) => dot.setAttribute('fill', '#077770'))
    if (report) {
      const plots = Array.from(
        ref.current.closest('figure')!.querySelectorAll<SVGSVGElement>('svg[data-sites]'),
        (node) => {
          const svg = node.cloneNode(true) as SVGSVGElement
          svg.setAttribute('color', '#20344c')
          svg.querySelectorAll('rect').forEach((el) => el.remove())
          svg.querySelectorAll('g').forEach((el) => el.removeAttribute('style'))
          return svg
        },
      )
      download(
        'analysis-report.html',
        storedReport(title, summary, sources, fit, plot, plan, plots, siteFindings),
        'text/html',
      )
      return
    }
    download('estimates.svg', new XMLSerializer().serializeToString(plot), 'image/svg+xml')
  }
  const bottom = terms.length * 65 + 55
  return (
    <figure className="library-histogram">
      {sections.length > 0 && (
        <>
          <h4>{sections[0].title}</h4>
          {sites && (
            <>
              <p>{siteFindings?.influence ?? sections[0].lines[0]}</p>
              {siteFindings && (
                <details className="site-profiles">
                  <summary>How much do exclusions and adjustment explain?</summary>
                  <p>{siteFindings.missing}</p>
                  <p>{siteFindings.model}</p>
                  <p>{siteFindings.population}</p>
                </details>
              )}
              <StoredSites
                outcome={plan?.field}
                key={summary}
                sites={sites}
                fit={fit}
                printOnly={printOnly}
              />
            </>
          )}
          {sections[0].lines.slice(sites ? 1 : 0).map((line) => (
            <p key={line}>{line}</p>
          ))}
        </>
      )}
      <svg
        width={printOnly ? '100%' : undefined}
        ref={ref}
        role="img"
        aria-label={title + ' with 95% confidence intervals'}
        viewBox={'0 0 580 ' + (bottom + 28)}
        fill="currentColor"
        fontFamily="sans-serif"
        fontSize={13}
      >
        <desc>{summary.split('\n')[0]}</desc>
        <text x="12" y="17" fontWeight="bold">
          {fit.investigation
            ? scale +
              ' for ' +
              fit.terms[0].label.slice(0, 30) +
              ' · 95% CI' +
              (ratio ? ' · log scale' : '')
            : title + ' · 95% CI · n = ' + fit.used}
        </text>
        <text x="12" y="36">
          {subtitle.length > 66 ? subtitle.slice(0, 63) + '…' : subtitle}
        </text>
        <line
          x1={x(reference)}
          x2={x(reference)}
          y1="47"
          y2={bottom}
          stroke="currentColor"
          opacity=".4"
          strokeDasharray="3 4"
        />
        {terms.map((t, i) => (
          <g key={t.label} transform={'translate(0 ' + (i * 65 + 66) + ')'}>
            <title>
              {t.label} · {t.value} [{t.low}, {t.high}]
            </title>
            <text
              x="12"
              textLength={t.label.length > 30 ? 230 : undefined}
              lengthAdjust="spacingAndGlyphs"
            >
              {t.label}
            </text>
            <text x="568" textAnchor="end">
              {fmt(t.value)} [{fmt(t.low)}, {fmt(t.high)}]
            </text>
            <line
              x1={x(t.low)}
              x2={x(t.high)}
              y1="24"
              y2="24"
              stroke="currentColor"
              strokeWidth="2"
            />
            <circle cx={x(t.value)} cy="24" r="5" fill="var(--accent)" />
          </g>
        ))}
        <text x="12" y={bottom + 15}>
          {fmt(min)}
        </text>
        <text x="568" y={bottom + 15} textAnchor="end">
          {fmt(max)}
        </text>
      </svg>
      {fit.investigation && (
        <details>
          <summary>
            {fit.investigation.longitudinal
              ? 'Marginal model coefficients'
              : 'Full model coefficients'}
          </summary>
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>{scale}</th>
                <th>95% CI</th>
              </tr>
            </thead>
            <tbody>
              {fit.terms.map((t) => (
                <tr key={t.label}>
                  <th scope="row">{t.label}</th>
                  <td>{fmt(t.value)}</td>
                  <td>
                    {fmt(t.low)} to {fmt(t.high)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
      {sections.slice(1).map((s) => (
        <section key={s.title}>
          <h4>{s.title}</h4>
          {s.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </section>
      ))}
      {sections.length > 0 && <p>These are exploratory associations. {limitations(fit)}</p>}
      {plan && (
        <p>
          <small>
            Continue in chat to add or remove adjustments, test a subgroup, compare sites or compare
            models using these file versions.
          </small>
        </p>
      )}
      {!printOnly && (
        <>
          <button type="button" className="subtle" onClick={() => save(true)}>
            Download research report
          </button>{' '}
          <button type="button" className="link" onClick={() => save()}>
            Download estimates SVG
          </button>{' '}
          <button
            type="button"
            className="link"
            onClick={() =>
              download(
                'estimates.json',
                JSON.stringify(
                  { method: title, confidenceLevel: 0.95, sources, summary, fit, plan },
                  null,
                  2,
                ),
                'application/json',
              )
            }
          >
            Download estimates JSON
          </button>
        </>
      )}
    </figure>
  )
}
