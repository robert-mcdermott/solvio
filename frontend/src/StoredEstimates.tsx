import { ReleaseComparison, type Sensitivity } from './ReleaseComparison'
import { StoredSites } from './StoredSites'
import { comparisons, investigationSections, effectScale, limitations } from './storedInvestigation'
import { storedReport } from './storedReport'
import type { Trajectory } from './storedInvestigation'
import { useRef, useState } from 'react'
import { download, type Attachment } from './api'
import type { Fit } from './storageSummary'

function MeanCurve({ model, clock, field }: { model: Trajectory; clock: string; field: string }) {
  const min = Math.min(...model.curve.map((p) => p.low))
  const max = Math.max(...model.curve.map((p) => p.high))
  const x = (i: number) => 88 + i * 23
  const y = (v: number) => 205 - (145 * (v - min)) / (max - min || 1)
  const fmt = (v: number) => String(+v.toPrecision(4))
  const points = (key: 'low' | 'value' | 'high') =>
    model.curve.map((p, i) => x(i) + ',' + y(p[key]))
  const time = (i: number) => fmt(model.start + ((model.end - model.start) * i) / 20)
  return (
    <g>
      <text x={12} y={18} fontWeight="bold">
        Adjusted mean · {field.slice(0, 40)}
      </text>
      <text x={12} y={39}>
        Observed time range · pointwise 95% confidence interval
      </text>
      {[min, (min + max) / 2, max].map((v) => (
        <g key={v}>
          <line x1={88} x2={548} y1={y(v)} y2={y(v)} stroke="currentColor" opacity=".2" />
          <text x={80} y={y(v) + 4} textAnchor="end">
            {fmt(v)}
          </text>
        </g>
      ))}
      <polygon
        points={[...points('low'), ...points('high').reverse()].join(' ')}
        fill="#159c98"
        opacity=".22"
      />
      <polyline
        points={points('value').join(' ')}
        stroke="currentColor"
        strokeWidth={2}
        fill="none"
      />
      {model.curve.map((p, i) => (
        <circle key={i} cx={x(i)} cy={y(p.value)} r={3} fill="var(--accent)">
          <title>
            {clock} {time(i)} · {fmt(p.value)} [{fmt(p.low)}, {fmt(p.high)}]
          </title>
        </circle>
      ))}
      {[0, 5, 10, 15, 20].map((i) => (
        <text key={i} x={x(i)} y={228} textAnchor="middle">
          {time(i)}
        </text>
      ))}
      <text x={318} y={249} textAnchor="middle">
        {clock}
      </text>
    </g>
  )
}

export function StoredEstimates({
  fit,
  sensitivity,
  siteFindings,
  title,
  summary,
  plan,
  sources,
  printOnly,
}: {
  printOnly?: boolean
  fit: Fit
  sensitivity?: Sensitivity
  siteFindings?: import('./api').Turn['plan']['siteFindings']
  title: string
  summary: string
  plan?: Attachment['storedPlan']
  sources: NonNullable<Attachment['inspection']>[]
}) {
  const [expanded, setExpanded] = useState(false)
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
    plot.setAttribute('viewBox', '0 0 580 ' + (space + fullBottom + 28))
    plot.querySelectorAll('[display="none"]').forEach((row) => row.removeAttribute('display'))
    plot.querySelector('line[data-null]')?.setAttribute('y2', String(fullBottom))
    plot
      .querySelectorAll('text[data-limit]')
      .forEach((label) => label.setAttribute('y', String(fullBottom + 15)))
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
        storedReport(title, summary, sources, fit, plot, plan, plots, siteFindings, sensitivity,
          ref.current.closest('figure')?.querySelector<SVGSVGElement>('svg[data-release]')),
        'text/html',
      )
      return
    }
    download('estimates.svg', new XMLSerializer().serializeToString(plot), 'image/svg+xml')
  }
  const m = fit.investigation?.longitudinal
  const space = m?.trajectory ? 275 : 0
  const compact = !!(m?.trajectory || fit.investigation?.updated) && !printOnly
  const visible = compact && !expanded ? Math.min(4, terms.length) : terms.length
  const bottom = visible * 65 + 55
  const fullBottom = terms.length * 65 + 55
  return (
    <figure className="library-histogram">
      {sensitivity && <ReleaseComparison data={sensitivity} ratio={ratio} scale={scale}/> }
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
        viewBox={'0 0 580 ' + (bottom + space + 28)}
        fill="currentColor"
        fontFamily="sans-serif"
        fontSize={13}
      >
        <desc>{summary.split('\n')[0]}</desc>
        {m?.trajectory && (
          <MeanCurve model={m.trajectory} clock={m.time} field={plan?.field ?? subtitle} />
        )}
        <g transform={'translate(0 ' + space + ')'}>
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
            data-null=""
            x1={x(reference)}
            x2={x(reference)}
            y1="47"
            y2={bottom}
            stroke="currentColor"
            opacity=".4"
            strokeDasharray="3 4"
          />
          {terms.map((t, i) => (
            <g
              key={t.label}
              display={i >= visible ? 'none' : undefined}
              transform={'translate(0 ' + (i * 65 + 66) + ')'}
            >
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
          <text data-limit="" x="12" y={bottom + 15}>
            {fmt(min)}
          </text>
          <text data-limit="" x="568" y={bottom + 15} textAnchor="end">
            {fmt(max)}
          </text>
        </g>
      </svg>
      {compact && terms.length > 4 && (
        <button
          type="button"
          className="link"
          aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}
        >
          {expanded ? 'Show key estimates' : 'Show all ' + terms.length + ' estimates'}
        </button>
      )}
      {fit.investigation && (
        <details>
          <summary>
            {fit.investigation.longitudinal
              ? 'Marginal model coefficients'
              : fit.investigation.updated
                ? 'Baseline model coefficients'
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
      {sections.slice(1).map((s) =>
        compact &&
        s.title !== 'Which records contributed?' &&
        !(s.title === 'Data quality' && fit.investigation?.longitudinal?.quality?.flagged) &&
        s.title !== 'Laboratory timing and missing results' &&
        !s.title.startsWith('Mixed-effects analysis') ? (
          <details key={s.title}>
            <summary>{s.title}</summary>
            {s.lines.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </details>
        ) : (
          <section key={s.title}>
            <h4>{s.title}</h4>
            {s.lines.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </section>
        ),
      )}
      {sections.length > 0 && <p>These are exploratory associations. {limitations(fit)}</p>}
      {plan && !fit.investigation?.updated && (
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
