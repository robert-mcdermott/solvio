import { siteProfiles } from './siteProfiles'
import { useState, useRef } from 'react'
import { download } from './api'
import { effectScale, siteReasons, type SiteChecks } from './storedInvestigation'
import type { Fit } from './storageSummary'

const fmt = (n: number) => String(+n.toPrecision(4))
const views = { local: 'Site estimates', omitted: 'Leave one site out' }
type View = keyof typeof views

export function StoredSites({
  fit,
  sites,
  outcome,
  printOnly,
}: {
  fit: Fit
  outcome?: string | null
  sites: SiteChecks
  printOnly?: boolean
}) {
  const [view, setView] = useState<View>(
    sites.heterogeneity || !sites.rows.some((row) => typeof row.omitted !== 'string')
      ? 'local'
      : 'omitted',
  )
  const [index, setIndex] = useState(0)
  const [metric, setMetric] = useState(0)
  const profiles = siteProfiles(fit, outcome)
  const table = profiles[metric]
  const node = useRef<HTMLDivElement>(null)
  const scale = effectScale(fit)
  const ratio = scale !== 'Estimate'
  const ref = ratio ? 1 : 0
  const overall = fit.terms[0]
  const active = sites.rows[index]
  const modes: View[] = ['local', 'omitted']
  function save() {
    const svg = node.current
      ?.querySelector('svg[data-sites="' + view + '"]')
      ?.cloneNode(true) as SVGSVGElement
    svg.setAttribute('color', '#20344c')
    svg.querySelectorAll('g').forEach((el) => el.removeAttribute('style'))
    download('sites-' + view + '.svg', new XMLSerializer().serializeToString(svg), 'image/svg+xml')
  }
  function plot(mode: View) {
    const data = [
      { name: 'Overall', n: fit.used, term: overall },
      ...sites.rows.map((r, i) => ({
        name: (mode === 'local' ? 'Site ' : 'Omit Site ') + (i + 1),
        n: mode === 'local' ? r.used : fit.used - r.used,
        term: r[mode],
      })),
    ]
    const terms = data.flatMap((d) => (typeof d.term === 'string' ? [] : [d.term]))
    const min = Math.min(ref, ...terms.map((t) => t.low))
    const max = Math.max(ref, ...terms.map((t) => t.high))
    const f = ratio ? Math.log : (n: number) => n
    const x = (n: number) => 165 + (224 * (f(n) - f(min))) / (f(max) - f(min) || 1)
    const bottom = 62 + data.length * 32
    const midpoint = ratio ? Math.sqrt(min * max) : (min + max) / 2
    return (
      <div key={mode} className="site-plot" hidden={!printOnly && view !== mode}>
        <svg
          role="img"
          aria-label={views[mode] + ' with 95% confidence intervals'}
          data-sites={mode}
          fill="currentColor"
          fontSize="13"
          fontFamily="sans-serif"
          viewBox={'0 0 620 ' + (bottom + 30)}
          width="100%"
        >
          <text x="8" y="16" fontWeight="bold">
            {views[mode]} · {overall.label.slice(0, 32)}
          </text>
          <text x="8" y="37">
            {scale} · 95% CI{ratio ? ' · log scale' : ''} · Dashed line at {ref} · Dotted line at
            overall estimate
          </text>
          {[ref, overall.value].map((v, i) => (
            <line
              key={i}
              x1={x(v)}
              x2={x(v)}
              y1="52"
              y2={bottom}
              stroke="currentColor"
              opacity=".45"
              strokeDasharray={i ? '1 3' : '6 5'}
            />
          ))}
          {data.map(({ name, n, term: t }, i) => (
            <g
              key={name}
              transform={'translate(0 ' + (70 + i * 32) + ')'}
              onClick={() => i && setIndex(i - 1)}
              style={{ cursor: i ? 'pointer' : undefined }}
            >
              <title>
                {name} ·{' '}
                {typeof t === 'string'
                  ? siteReasons[t]
                  : t.value + ' [' + t.low + ', ' + t.high + ']'}
              </title>
              <rect
                x="0"
                y="-16"
                width="620"
                height="32"
                opacity={!printOnly && index + 1 === i ? 0.09 : 0}
              />
              <text x="8" y="5">
                {name}
              </text>
              <text x="145" y="5" textAnchor="end">
                n={n}
              </text>
              {typeof t === 'string' ? (
                <text x="612" y="5" textAnchor="end" fontSize="12">
                  {siteReasons[t]}
                </text>
              ) : (
                <>
                  <line x1={x(t.low)} x2={x(t.high)} stroke="currentColor" strokeWidth="2" />
                  <circle cx={x(t.value)} r={i ? 4 : 6} fill={i ? '#148783' : 'currentColor'} />
                  <text x="612" y="5" textAnchor="end">
                    {fmt(t.value)} [{fmt(t.low)}, {fmt(t.high)}]
                  </text>
                </>
              )}
            </g>
          ))}
          <text x="165" y={bottom + 16}>
            {fmt(min)}
          </text>
          <text x="277" textAnchor="middle" y={bottom + 16}>
            {fmt(midpoint)}
          </text>
          <text x="389" textAnchor="end" y={bottom + 16}>
            {fmt(max)}
          </text>
        </svg>
      </div>
    )
  }
  return (
    <div ref={node} className="stored-sites">
      {!printOnly && (
        <div role="group" aria-label="Site comparison view">
          {modes.map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={view === m}
              className={view === m ? 'primary' : 'subtle'}
              onClick={() => setView(m)}
            >
              {views[m]}
            </button>
          ))}
        </div>
      )}
      {modes.map(plot)}
      {!printOnly && table && (
        <details className="site-profiles">
          <summary>What differs across sites?</summary>
          <label>
            Compare{' '}
            <select value={metric} onChange={(e) => setMetric(Number(e.target.value))}>
              {profiles.map((p, i) => (
                <option key={i} value={i}>
                  {p.title}
                </option>
              ))}
            </select>
          </label>
          <div>
            <table aria-label={table.title}>
              <thead>
                <tr>
                  {table.headers.map((h) => (
                    <th key={h} scope="col">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {table.rows.map(([site, ...values]) => (
                  <tr key={site}>
                    <th scope="row">{site}</th>
                    {values.map((value, i) => (
                      <td key={i}>{value}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <small>{table.note}</small>
        </details>
      )}
      {!printOnly && (
        <>
          <label>
            Inspect site{' '}
            <select value={index} onChange={(e) => setIndex(Number(e.target.value))}>
              {sites.rows.map((_, i) => (
                <option key={i} value={i}>
                  Site {i + 1}
                </option>
              ))}
            </select>
          </label>{' '}
          <button type="button" className="link" onClick={save}>
            Download site SVG
          </button>
          <div aria-live="polite">
            <strong>
              Site {index + 1} · {active.used} of {active.total} rows complete
            </strong>
            {modes.map((m) => {
              const t = active[m]
              return (
                <div key={m}>
                  {m === 'local' ? 'This site alone' : 'All other sites'} ·{' '}
                  {typeof t === 'string'
                    ? siteReasons[t]
                    : t.value.toPrecision(6) +
                      ' (95% CI ' +
                      t.low.toPrecision(6) +
                      ' to ' +
                      t.high.toPrecision(6) +
                      ')'}
                </div>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}
