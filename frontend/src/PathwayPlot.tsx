import { useRef } from 'react'
import type { PathwaySummary } from './expressionPathways'
import { download } from './api'

// Set a physical print width and keep all labels as editable vector text.
function wrap(text: string) {
  const lines: string[] = []
  while (text.length > 36) {
    const space = text.lastIndexOf(' ', 36)
    const cut = space > 12 ? space : 36
    lines.push(text.slice(0, cut))
    text = text.slice(cut).trimStart()
  }
  return [...lines, text]
}

export function PathwayPlot({
  data,
  title,
  synthetic,
  save = false,
}: {
  data: PathwaySummary
  title: string
  synthetic: boolean
  save?: boolean
}) {
  const ref = useRef<SVGSVGElement>(null)
  const ink = '#183449'
  const dark = '#006c68'
  const left = 330
  const width = 230
  const ceiling = Math.max(2, Math.ceil(-Math.log10(data.rows[0].q)))
  const x = (p: number) => left - (Math.log10(p) * width) / ceiling
  const threshold = x(0.05)
  let y = 85
  const marks = data.rows.map((row) => {
    const labels = wrap(row.name.split(' · ').slice(1).join(' · '))
    const height = 20 + labels.length * 16
    const center = y + height / 2
    y += height
    return { row, labels, center, height }
  })
  const h = y + 87
  return (
    <>
      <svg
        ref={ref}
        role="img"
        aria-label="Reactome pathway enrichment"
        viewBox={`0 0 760 ${h}`}
        width="175mm"
        height={(175 * h) / 760 + 'mm'}
        xmlns="http://www.w3.org/2000/svg"
        fontFamily="Arial, sans-serif"
        fontSize="13"
        fill={ink}
      >
        <title>
          {title} · {data.library.source} pathway enrichment
        </title>
        <desc>
          Both expression directions pooled. Filled points meet BH adjusted p ≤ 0.05. Open points
          exceed that threshold.
        </desc>
        <rect width="760" height={h} fill="white" />
        <text x="16" y="25" fontWeight="bold" fontSize="16">
          {synthetic ? 'Synthetic · ' : ''}
          {title}
        </text>
        <text x="16" y="48">
          {data.library.source} · {data.hits} hits among {data.background} mapped genes · Both
          directions pooled
        </text>
        <g fontWeight="bold">
          <text x="16" y="75">
            Leading pathways
          </text>
          <text x="445" y="75" textAnchor="middle">
            −log₁₀(BH adjusted p)
          </text>
          <text x="650" y="75" textAnchor="end">
            Hits / set
          </text>
          <text x="744" y="75" textAnchor="end">
            Adjusted p
          </text>
        </g>
        {Array.from({ length: 5 }, (_, i) => (
          <g key={i} transform={`translate(${left + (width * i) / 4} 0)`}>
            <path d={`M0 85V${y}`} stroke="#ccd9df" />
            <text textAnchor="middle" y={y + 18}>
              {(ceiling * i) / 4}
            </text>
          </g>
        ))}
        <path d={`M${threshold} 85V${y}`} stroke="#994822" strokeDasharray="4 3" />
        {marks.map(({ row, labels, center, height }) => (
          <g key={row.name} transform={`translate(0 ${center})`}>
            <title>{row.name}</title>
            <path d={`M16 ${-height / 2}H744`} stroke="#e0e7eb" />
            {labels.map((line, i) => (
              <text x="16" y={4 + 16 * i - 8 * (labels.length - 1)} key={i}>
                {line}
              </text>
            ))}
            <path d={`M${left} 0H${x(row.q)}`} stroke={dark} strokeWidth="2" />
            <circle
              cx={x(row.q)}
              r="5"
              fill={row.q <= 0.05 ? dark : 'white'}
              stroke={dark}
              strokeWidth="2"
            />
            <text textAnchor="end" x="650" y="4">
              {row.overlap} / {row.size}
            </text>
            <text textAnchor="end" x="744" y="4">
              {row.q < 0.001 ? row.q.toExponential(2) : +row.q.toPrecision(4)}
            </text>
          </g>
        ))}
        <text x="16" y={y + 46}>
          Filled points meet the dashed threshold (adjusted p ≤ 0.05). Set size counts mapped genes
          only.
        </text>
        <text x="16" y={y + 69}>
          Upper-tail hypergeometric test · BH across {data.library.count} pathways · Ranked by raw p
        </text>
      </svg>
      {save && (
        <button
          type="button"
          className="subtle"
          onClick={() => {
            if (ref.current)
              download(
                'solvio-pathways.svg',
                new XMLSerializer().serializeToString(ref.current),
                'image/svg+xml',
              )
          }}
        >
          Download pathway SVG
        </button>
      )}
    </>
  )
}
