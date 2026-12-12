import { useRef, useState } from 'react'
import { Download, ZoomIn, ZoomOut } from 'lucide-react'
import { Modal } from './Dialogs'
import type { Turn } from './api'
import { publicationFigure, type ColumnWidth } from './figure'
import type { TimelineData, YearFilter } from './timeline'
import { useEvidenceDownload } from './useEvidenceDownload'

export function PublicationFigure({
  turn,
  data,
  filter,
  close,
}: {
  turn: Turn
  data: TimelineData
  filter: YearFilter
  close: () => void
}) {
  const [mm, setWidth] = useState<ColumnWidth>(85)
  const [zoom, setZoom] = useState(false)
  const [mono, setMono] = useState(false)
  const { save, error, exporting } = useEvidenceDownload(turn)
  const ref = useRef<SVGSVGElement>(null)
  const fig = publicationFigure(data, filter, mm)
  const ink = mono ? '#171717' : '#172e36'
  const fill = mono ? '#343434' : '#08776f'
  const heightMm = ((fig.height * 25.4) / 72).toFixed(2)

  function exportSvg() {
    if (!ref.current) return
    const svg = new XMLSerializer().serializeToString(ref.current)
    save('solvio-publications-' + (filter ?? 'unknown') + '-' + mm + 'mm.svg', svg, 'image/svg+xml')
  }

  return (
    <Modal title="Publication figure" close={close}>
      <div className="publication-figure">
        <div className="figure-controls">
          <label>
            Print width
            <select
              disabled={exporting}
              value={mm}
              onChange={(e) => setWidth(e.target.value === '85' ? 85 : 175)}
            >
              <option value="85">Single column · 85 mm</option>
              <option value="175">Double column · 175 mm</option>
            </select>
          </label>
          <label>
            Palette
            <select
              disabled={exporting}
              value={mono ? 'mono' : 'teal'}
              onChange={(e) => setMono(e.target.value === 'mono')}
            >
              <option value="teal">Teal</option>
              <option value="mono">Monochrome</option>
            </select>
          </label>
        </div>
        <div className="proof-tools">
          <small>
            {mm} × {heightMm} mm · Editable vector text
          </small>
          <button className="link" onClick={() => setZoom(!zoom)}>
            {zoom ? (
              <ZoomOut aria-hidden="true" size={16} />
            ) : (
              <ZoomIn aria-hidden="true" size={16} />
            )}
            {zoom ? 'Fit preview' : 'Enlarge'}
          </button>
        </div>
        <div
          className={'figure-proof' + (zoom ? ' enlarged' : '')}
          tabIndex={0}
          role="region"
          aria-label="Figure preview"
        >
          <svg
            ref={ref}
            xmlns="http://www.w3.org/2000/svg"
            role="img"
            width={mm + 'mm'}
            height={heightMm + 'mm'}
            viewBox={'0 0 ' + fig.width + ' ' + fig.height}
            fontFamily="Arial, Helvetica, sans-serif"
            fontSize="8"
            fill={ink}
          >
            <title>{fig.title}</title>
            <desc>{fig.description}</desc>
            <metadata>{JSON.stringify(fig.metadata)}</metadata>
            <rect width={fig.width} height={fig.height} fill="#ffffff" />
            <text x="9" y="16" fontWeight="bold" fontSize="11">
              {fig.title}
            </text>
            <text x="9" y="30">
              {fig.subtitle}
            </text>
            {fig.ticks.map((tick) => (
              <g key={tick.value}>
                <line
                  x1={tick.x}
                  x2={tick.x}
                  y1="41"
                  y2={fig.baseline}
                  stroke={tick.value ? '#d9d9d9' : ink}
                  strokeWidth="0.5"
                />
                <text x={tick.x} y={fig.baseline + 10} textAnchor="middle">
                  {tick.value}
                </text>
              </g>
            ))}
            {fig.bars.map((bar) => (
              <g key={bar.label}>
                <text x={fig.left - 6} y={bar.y + 2.7} textAnchor="end">
                  {bar.label}
                </text>
                <rect
                  x={fig.left}
                  y={bar.y - 5}
                  width={bar.width}
                  height="10"
                  fill={bar.year === null ? '#fff' : fill}
                  stroke={bar.year === null ? ink : 'none'}
                  strokeWidth="0.75"
                />
                <text x={fig.left + bar.width + 4} y={bar.y + 2.7} fontWeight="bold">
                  {bar.count}
                </text>
              </g>
            ))}
            <text
              x={fig.left + fig.plotWidth / 2}
              y={fig.baseline + 22}
              textAnchor="middle"
              fontWeight="bold"
            >
              Records
            </text>
            <line
              x1="9"
              x2={fig.width - 9}
              y1={fig.baseline + 29}
              y2={fig.baseline + 29}
              stroke="#cccccc"
              strokeWidth="0.5"
            />
            <text x="9" y={fig.baseline + 40} fontSize="7.5">
              {fig.retrieval}
            </text>
            <text x="9" y={fig.baseline + 50} fontSize="7.5">
              {fig.limitation}
            </text>
          </svg>
        </div>
        <details>
          <summary>Alternative text</summary>
          <p>{fig.description}</p>
        </details>
        <p>
          Check the figure at its intended print size. The file includes counts and citation
          numbers. Queries, titles and excerpts stay out of the SVG.
        </p>
        <div className="evidence-actions">
          <small>{fig.subtitle}</small>
          <button className="primary" disabled={exporting} onClick={exportSvg}>
            <Download aria-hidden="true" />
            {exporting ? 'Checking access…' : 'Download SVG'}
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
