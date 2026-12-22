import { useRef, useState } from 'react'
import { download } from './api'
import type { Snapshot } from './resultSummary'

export function LibraryHistogram({ chart }: { chart: Snapshot['chart'] }) {
  const [active, pick] = useState(0)
  const plot = useRef<SVGSVGElement>(null)
  const peak = Math.max(...chart.rows.map((r) => r.value), 1)
  const width = 528 / chart.rows.length
  const row = chart.rows[active] ?? chart.rows[0]
  const labels = chart.rows.map((r) => r.label.replace(/^\d+\. /, ''))
  const endpoints = labels.map((l) => l.match(/^\[(.+?), (.+)[)\]]$/))
  const lower = endpoints[0]?.[1] ?? labels[0]
  const upper = endpoints.at(-1)?.[2]
  function exportFigure() {
    if (!plot.current) return
    const svg = plot.current.cloneNode(true) as SVGSVGElement
    svg.setAttribute('color', '#172e36')
    svg.querySelectorAll('rect').forEach((bar) => {
      bar.setAttribute('fill', '#08776f')
      bar.removeAttribute('opacity')
    })
    download('histogram.svg', new XMLSerializer().serializeToString(svg), 'image/svg+xml')
  }
  function exportCounts() {
    // Never treat a supplied chart label as a spreadsheet formula.
    const rows = labels.map((label, i) => {
      const value = /^[=+@\s-]/.test(label) && !Number.isFinite(Number(label)) ? "'" + label : label
      return '"' + value.replaceAll('"', '""') + '",' + chart.rows[i].value
    })
    download('histogram.csv', ['interval,records', ...rows].join('\r\n'), 'text/csv')
  }
  return (
    <figure className="library-histogram">
      <svg
        ref={plot}
        viewBox="0 0 560 235"
        role="img"
        aria-label={chart.title + ' · records per interval'}
        fontFamily="sans-serif"
        fill="currentColor"
      >
        <text x={16} y={19} fontSize={13}>
          Records
        </text>
        <line x1="16" x2="544" y1="184" y2="184" stroke="currentColor" />
        {chart.rows.map(({ label, value }, i) => {
          const height = (value / peak) * 135
          return (
            <g
              key={label}
              onMouseEnter={() => pick(i)}
              onFocus={() => pick(i)}
              onClick={() => pick(i)}
              tabIndex={0}
              aria-label={label + ' · ' + value + ' records'}
            >
              <title>
                {labels[i]} · {value} records
              </title>
              <rect
                x={17 + i * width}
                y={184 - height}
                width={width - 2}
                height={height}
                fill="var(--accent)"
                opacity={active === i ? 1 : 0.72}
              />
              <text x={16 + (i + 0.5) * width} y={178 - height} fontSize={11} textAnchor="middle">
                {value}
              </text>
            </g>
          )
        })}
        <text x={upper ? 16 : 280} y={202} fontSize={12} textAnchor={upper ? 'start' : 'middle'}>
          {lower}
        </text>
        {upper && (
          <text x={544} y={202} fontSize={12} textAnchor="end">
            {upper}
          </text>
        )}
        <text
          x={280}
          y={227}
          fontSize={13}
          textAnchor="middle"
          textLength={chart.title.length > 64 ? 524 : undefined}
          lengthAdjust="spacingAndGlyphs"
        >
          {chart.title}
        </text>
      </svg>
      <figcaption aria-live="polite">
        {row.label} · {row.value.toLocaleString()} records
      </figcaption>
      <button className="link" type="button" onClick={exportCounts}>
        Download bin counts
      </button>{' '}
      <button className="link" type="button" onClick={exportFigure}>
        Download histogram SVG
      </button>
    </figure>
  )
}
