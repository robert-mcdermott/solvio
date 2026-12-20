import { useRef, useState } from 'react'
import { Download, MessageCircleQuestion } from 'lucide-react'
import { download, type Source } from './api'
import { pathwayPanels, axis, type Panel } from './publishedPathways'
import './publishedPathways.css'

function short(text: string, size: number) {
  return text.length <= size ? text : text.slice(0, size - 1) + '…'
}

export type AskPoint = (point: string, label: string, detail: string) => void

function Comparison({
  panel,
  sources,
  inspect,
  ask,
}: {
  panel: Panel
  sources: Source[]
  ask?: AskPoint
  inspect: (index: number) => void
}) {
  const [active, select] = useState(0)
  const svg = useRef<SVGSVGElement>(null)
  const { rows, name, table, scale } = panel
  const row = rows[active] ?? rows[0]
  const count = new Set(rows.map((r) => r.paper)).size
  const { position, ticks } = axis(panel)
  const bottom = 80 + rows.length * 50
  const ratio = scale === 'ratio'
  const caption = ratio
    ? 'Reported ratios with confidence intervals · Log scale'
    : 'Normalized enrichment score · FDR as printed'
  const status = table ? 'Published table rows · Verify transcription' : 'Checked Results passages'
  const save = () => {
    const copy = svg.current!.cloneNode(true) as SVGSVGElement
    copy.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
    copy.querySelectorAll('[data-highlight]').forEach((el) => el.remove())
    copy.querySelectorAll('g').forEach((g) => {
      g.removeAttribute('role')
      g.removeAttribute('tabindex')
      g.removeAttribute('aria-pressed')
      g.removeAttribute('data-point')
    })
    download(
      'solvio-' + name.replace(/[^\w-]+/g, '-').slice(0, 65) + '.svg',
      copy.outerHTML,
      'image/svg+xml',
    )
  }
  return (
    <section className="pathway-plot" aria-label={'Published comparison · ' + name}>
      <div className="pathway-heading">
        <strong>{table ? 'Published enrichment table' : 'Reported estimates'}</strong>
        <button className="link" onClick={save}>
          <Download size={15} /> Save SVG
        </button>
      </div>
      <div className="pathway-scroll">
        <svg
          ref={svg}
          viewBox={'0 0 710 ' + (bottom + 61)}
          width="710"
          height={bottom + 61}
          fontFamily="Arial, sans-serif"
          fontSize="13"
          fill="#183348"
          aria-label={caption}
        >
          <rect width="100%" height="100%" fill="#ffffff" rx="8" />
          <text x="18" y="25" fontSize="16" fontWeight="bold">
            {short(name, 66)}
          </text>
          <text x="18" y="47">
            {caption}
          </text>
          {ticks.map((t) => (
            <g key={t.x}>
              <line
                x1={t.x}
                x2={t.x}
                y1="78"
                y2={bottom}
                stroke={t.x === 337 ? '#6e8294' : '#dce5eb'}
                strokeDasharray={t.x === 337 ? '4 3' : undefined}
              />
              <text x={t.x} y={bottom + 19} textAnchor="middle">
                {t.label}
              </text>
            </g>
          ))}
          <g fontWeight="bold" fill="#465a6a">
            <text x="18" y="71">
              Publication / group
            </text>
            <text x="337" y="71" textAnchor="middle">
              {ratio ? 'Reference = 1' : 'Zero'}
            </text>
            <text x="487" y="71">
              {ratio ? 'Ratio [interval] · level' : 'NES · FDR'}
            </text>
          </g>
          {rows.map((r, i) => {
            const y = 105 + i * 50
            return (
              <g
                key={i}
                role="button"
                data-point={r.point}
                tabIndex={0}
                aria-pressed={r === row}
                aria-label={r.paper + ' · ' + r.detail}
                onClick={() => select(i)}
                onFocus={() => select(i)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    select(i)
                  }
                }}
              >
                <title>{r.detail}</title>
                <rect
                  data-highlight=""
                  x="7"
                  y={y - 24}
                  width="696"
                  height="48"
                  rx="5"
                  fill="#d4ecfb"
                  opacity={r === row ? 0.55 : 0}
                />
                <text x="18" y={y - 3} fontWeight="bold">
                  {r.paper}
                </text>
                <text x="18" y={y + 14} fill="#465a6a">
                  {short(r.group, 26)}
                </text>
                <line
                  x1={position(r.low ?? 0)}
                  x2={position(r.high ?? r.value)}
                  y1={y}
                  y2={y}
                  stroke="#36758b"
                  strokeWidth="2"
                />
                <circle
                  cx={position(r.value)}
                  cy={y}
                  r="5.5"
                  fill="#145e75"
                  stroke="white"
                  strokeWidth="1.4"
                />
                <text
                  x="487"
                  y={y + 5}
                  fontSize={r.printed.length > 29 ? 10 : 13}
                  {...(r.printed.length > 34
                    ? { textLength: 202, lengthAdjust: 'spacingAndGlyphs' }
                    : {})}
                >
                  {r.printed}
                </text>
              </g>
            )
          })}
          <text x="18" y={bottom + 45} fontSize="12">
            {status} · {count} publication{count === 1 ? '' : 's'} · No pooling
          </text>
        </svg>
      </div>
      <p className="fine">
        {table
          ? 'Selected rows only. Check the original tables for omitted rows, group definitions and ranking before comparing scores.'
          : 'Check populations, reference groups and adjustments before interpreting differences.'}
      </p>
      <div aria-live="polite">
        <button className="link" onClick={() => inspect(row.ref - 1)}>
          Inspect {row.paper} · {sources[row.ref - 1].title}
        </button>
        <p>{row.detail}</p>
        {ask && row.point && (
          <button
            type="button"
            className="link"
            onClick={() =>
              ask(row.point!, row.paper + ' · ' + row.group + ' · ' + row.printed, row.detail)
            }
          >
            <MessageCircleQuestion size={16} /> Ask about this point
          </button>
        )}
      </div>
    </section>
  )
}

export function PathwayFigures({
  topic,
  sources,
  inspect,
  ask,
}: {
  topic: Parameters<typeof pathwayPanels>[0]
  sources: Source[]
  ask?: AskPoint
  inspect: (index: number) => void
}) {
  return pathwayPanels(topic, sources).map((p) => (
    <Comparison
      key={p.name + p.table + p.scale}
      panel={p}
      sources={sources}
      inspect={inspect}
      ask={ask}
    />
  ))
}
