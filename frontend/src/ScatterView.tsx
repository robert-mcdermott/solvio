import { memo, useMemo, useRef, useState, type PointerEvent } from 'react'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { displayNumber } from './boxPlot'
import type { Correlation } from './correlation'
import type { Dataset } from './dataset'
import { fit, PlotTools, type FigureProps } from './PlotTools'
import { scatterPlot, nearestPoint } from './scatter'

const axisName = ({ name, unit }: Correlation['report']['column']) =>
  name + (unit ? ' (' + unit + ')' : '')
type Plot = ReturnType<typeof scatterPlot>

const Marks = memo(function Marks({ marks, mono }: { marks: Plot['marks']; mono: boolean }) {
  const radius = marks.length > 1000 ? 1.2 : marks.length > 100 ? 1.9 : 3.1
  return (
    <g
      stroke={mono ? '#111' : '#05685f'}
      strokeWidth={0.6}
      fill={mono ? '#555' : '#07867e'}
      fillOpacity={marks.length > 1000 ? 0.26 : 0.74}
    >
      {marks.map(({ cx, cy }, i) => (
        <circle key={i} cx={cx} cy={cy} r={radius} />
      ))}
    </g>
  )
})

function figureNumber(value: number | null) {
  return value === null ? 'N/A' : String(Number(value.toPrecision(4)))
}

type Coord = { x: number; y: number }
type Selection = { label: string; rows: number[] }
type FigureContext = {
  domain?: Correlation['points']
  filename?: string
  exportLabel?: string
  data: Correlation
  selection?: Selection
  showRows: () => void
  inspect: (s: Selection) => void
}

export function ScatterFigure({
  domain,
  filename = 'solvio-scatter',
  exportLabel,
  data,
  figure,
  onFigure,
  inspect,
  selection,
  showRows,
}: FigureProps & FigureContext) {
  const { points, report: r } = data
  const ref = useRef<SVGSVGElement>(null)
  const fig = useMemo(() => scatterPlot(data, figure.width, domain), [data, figure.width, domain])
  const { width, height, left, right, top, bottom, marks, xTicks, yTicks } = fig
  const highlight = useMemo(() => {
    if (!selection?.rows.length) return ''
    const rows = new Set(selection.rows)
    return marks
      .map(({ cx, cy }, i) =>
        rows.has(points[i].row)
          ? 'M' + (cx - 4.5) + ' ' + cy + 'a4.5 4.5 0 1 0 9 0a4.5 4.5 0 1 0 -9 0'
          : '',
      )
      .join('')
  }, [marks, points, selection])
  const mono = figure.palette === 'mono'
  const ink = mono ? '#171717' : '#172e36'
  const grid = mono ? '#ddd' : '#dae7e6'
  const [focus, setFocus] = useState<number>()
  const [start, setStart] = useState<Coord>()
  const [end, setEnd] = useState<Coord>()
  const xName = axisName(r.column),
    yName = axisName(r.yColumn)
  const xLabel = fit(xName, right - left, 9),
    yLabel = fit(yName, bottom - top, 9)
  const summary =
    'n = ' +
    r.observed +
    '   ·   Missing ' +
    r.missing +
    '   ·   r = ' +
    figureNumber(r.pearson) +
    '   ·   ρ = ' +
    figureNumber(r.spearman)
  const pt = focus === undefined ? undefined : points[focus]
  const mark = focus === undefined ? undefined : marks[focus]

  function position(event: PointerEvent<HTMLDivElement>) {
    const bounds = ref.current!.getBoundingClientRect()
    return {
      x: ((event.clientX - bounds.left) * width) / bounds.width,
      y: ((event.clientY - bounds.top) * height) / bounds.height,
      scale: width / bounds.width,
    }
  }
  function selectPoint(i: number) {
    const point = points[i]
    if (!point) return
    setFocus(i)
    inspect({
      label: 'Selected point',
      rows: points.filter((p) => p.x === point.x && p.y === point.y).map((p) => p.row),
    })
  }
  function finish(event: PointerEvent<HTMLDivElement>) {
    if (!start) return
    const { x, y, scale } = position(event)
    setStart(undefined)
    setEnd(undefined)
    if (Math.hypot(x - start.x, y - start.y) < 5 * scale) {
      selectPoint(nearestPoint(marks, x, y, 14 * scale))
      return
    }
    const rows = points
      .filter((_, i) => {
        const { cx, cy } = marks[i]
        return (
          cx >= Math.min(start.x, x) &&
          cx <= Math.max(start.x, x) &&
          cy >= Math.min(start.y, y) &&
          cy <= Math.max(start.y, y)
        )
      })
      .map((p) => p.row)
    setFocus(undefined)
    inspect({ label: 'Selected area', rows })
  }
  return (
    <>
      <div className="box-proof">
        <div
          className="scatter-surface"
          style={{
            maxWidth: figure.width === 85 ? 418 : undefined,
          }}
          tabIndex={0}
          role="group"
          aria-label="Scatter plot. Use left and right arrows to inspect rows, Enter to select."
          onKeyDown={(e) => {
            if (e.key === 'Enter' && focus !== undefined) selectPoint(focus)
            if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
              e.preventDefault()
              const step = e.key === 'ArrowLeft' ? -1 : 1
              setFocus(((focus ?? (step > 0 ? -1 : 0)) + step + points.length) % points.length)
            }
          }}
          onPointerDown={(e) => {
            if (e.button !== 0 || !e.isPrimary) return
            e.currentTarget.setPointerCapture(e.pointerId)
            setStart(position(e))
            setEnd(undefined)
          }}
          onPointerMove={(e) => {
            if (!e.isPrimary) return
            const pos = position(e)
            if (start) {
              setEnd(pos)
              return
            }
            const i = nearestPoint(marks, pos.x, pos.y, 12 * pos.scale)
            setFocus(i < 0 ? undefined : i)
          }}
          onPointerUp={finish}
          onPointerCancel={() => {
            setStart(undefined)
            setEnd(undefined)
          }}
        >
          <svg
            ref={ref}
            xmlns="http://www.w3.org/2000/svg"
            role="img"
            width={figure.width + 'mm'}
            height={((height * 25.4) / 72).toFixed(2) + 'mm'}
            viewBox={'0 0 ' + width + ' ' + height}
            fontFamily="Arial, Helvetica, sans-serif"
            fontSize="8"
            fill={ink}
          >
            <title>{yName + ' versus ' + xName}</title>
            <desc>
              {'X axis ' +
                xName +
                '. Y axis ' +
                yName +
                '. ' +
                summary +
                '. Pearson r and Spearman rank correlation use all complete pairs. ' +
                (r.reason ?? '')}
            </desc>
            <metadata>
              {JSON.stringify({
                version: r.version,
                sha256: r.input.sha256,
                missingRule: r.missingRule,
                completePairs: r.observed,
                missing: r.missing,
                pearson: r.pearson,
                spearman: r.spearman,
              })}
            </metadata>
            <rect width={width} height={height} fill="#fff" />
            <text
              x={width / 2}
              y="17"
              textAnchor="middle"
              fontWeight="bold"
              fontSize={figure.width === 85 ? 7.5 : 9}
            >
              {summary}
            </text>
            {yTicks.map((t) => (
              <g key={t.label}>
                <line x1={left} x2={right} y1={t.y} y2={t.y} stroke={grid} strokeWidth=".65" />
                <text x={left - 5} y={t.y + 2.6} textAnchor="end">
                  {t.label}
                </text>
              </g>
            ))}
            {xTicks.map((t) => (
              <g key={t.label}>
                <line x1={t.x} x2={t.x} y1={top} y2={bottom} stroke={grid} strokeWidth=".65" />
                <text x={t.labelX} y={bottom + 12 + t.line * 10} textAnchor="middle">
                  {t.label}
                </text>
              </g>
            ))}
            <path
              d={'M' + left + ' ' + top + 'V' + bottom + 'H' + right}
              fill="none"
              stroke={ink}
              strokeWidth=".8"
            />
            <g textAnchor="middle" fontSize="9" fontWeight="bold">
              <text x={(left + right) / 2} y={height - 7}>
                {xLabel}
              </text>
              <text transform={'translate(12 ' + (top + bottom) / 2 + ') rotate(-90)'}>
                {yLabel}
              </text>
            </g>
            <Marks marks={marks} mono={mono} />
          </svg>
          {highlight && !start && (
            <svg
              aria-hidden="true"
              className="scatter-highlight"
              viewBox={'0 0 ' + width + ' ' + height}
            >
              <path d={highlight} fill="none" stroke="#bb560c" strokeWidth="1" />
            </svg>
          )}
          {mark && !start && (
            <span
              className="scatter-focus"
              style={{ left: (mark.cx / width) * 100 + '%', top: (mark.cy / height) * 100 + '%' }}
            />
          )}
          {start && end && (
            <span
              className="scatter-brush"
              style={{
                left: (Math.min(start.x, end.x) / width) * 100 + '%',
                top: (Math.min(start.y, end.y) / height) * 100 + '%',
                width: (Math.abs(end.x - start.x) / width) * 100 + '%',
                height: (Math.abs(end.y - start.y) / height) * 100 + '%',
              }}
            />
          )}
        </div>
      </div>
      <p className="chart-instructions" role="status">
        {selection && (
          <button className="link" onClick={showRows}>
            {selection.rows.length
              ? 'View ' +
                selection.rows.length +
                ' selected ' +
                (selection.rows.length === 1 ? 'row' : 'rows')
              : 'No points selected'}{' '}
            ↓
          </button>
        )}{' '}
        {pt
          ? 'Row ' + pt.row + ' · X = ' + pt.x + ' · Y = ' + pt.y
          : 'Select a point or drag across the plot to inspect rows. Use arrow keys and Enter on the plot.'}
      </p>
      {(xName !== xLabel || yName !== yLabel) && (
        <small>Some axis labels are shortened. The SVG description retains the full names.</small>
      )}
      <PlotTools
        figure={figure}
        onFigure={onFigure}
        svgRef={ref}
        filename={filename}
        exportLabel={exportLabel}
      />
    </>
  )
}

const pageSize = 8

export function ScatterView({
  data,
  table,
  figure,
  onFigure,
}: { data: Correlation; table: Dataset } & FigureProps) {
  const { points, excluded, report: r } = data
  const [selection, setSelection] = useState<Selection>()
  const [page, setPage] = useState(0)
  const rowPanel = useRef<HTMLElement>(null)
  const sets = useMemo(
    () => [
      { label: 'Complete pairs', rows: points.map((p) => p.row) },
      { label: 'Missing X only', rows: excluded.missingXOnly },
      { label: 'Missing Y only', rows: excluded.missingYOnly },
      { label: 'Missing both', rows: excluded.missingBoth },
    ],
    [points, excluded],
  )
  function inspect(s: Selection) {
    setSelection(s)
    setPage(0)
  }
  return (
    <>
      <dl className="summary-stats pair-stats">
        <div>
          <dt>Complete pairs</dt>
          <dd>
            {r.observed} / {r.input.rows}
          </dd>
        </div>
        <div>
          <dt>Missing pairs</dt>
          <dd>{r.missing}</dd>
        </div>
        <div>
          <dt>Pearson r</dt>
          <dd>{displayNumber(r.pearson)}</dd>
        </div>
        <div>
          <dt>Spearman ρ</dt>
          <dd>{displayNumber(r.spearman)}</dd>
        </div>
      </dl>
      {r.reason ? (
        <p role="status">Correlations unavailable. {r.reason}</p>
      ) : (
        r.observed === 2 && (
          <p>Two distinct pairs always give a perfect correlation. Interpret cautiously.</p>
        )
      )}
      {points.length > 0 && (
        <ScatterFigure
          selection={selection && !sets.includes(selection) ? selection : undefined}
          showRows={() => rowPanel.current?.focus()}
          data={data}
          figure={figure}
          onFigure={onFigure}
          inspect={inspect}
        />
      )}
      <div className="pair-filters" role="group" aria-label="Inspect data rows">
        {sets.map((s) => (
          <button
            key={s.label}
            disabled={!s.rows.length}
            aria-pressed={selection === s}
            onClick={() => (selection === s ? setSelection(undefined) : inspect(s))}
          >
            {s.label} <b>{s.rows.length}</b>
          </button>
        ))}
      </div>
      <small>
        Selections inspect rows only. Coefficients and exports always use every complete pair.
      </small>
      {selection && (
        <section className="analysis-rows" ref={rowPanel} tabIndex={-1}>
          <div className="data-review-heading">
            <strong role="status">
              {selection.label} ·{' '}
              {selection.rows.length
                ? page * pageSize +
                  1 +
                  '–' +
                  Math.min((page + 1) * pageSize, selection.rows.length) +
                  ' of ' +
                  selection.rows.length
                : 'No points'}
            </strong>
            {selection.rows.length > pageSize && (
              <div>
                <button
                  className="icon"
                  title="Previous rows"
                  disabled={!page}
                  onClick={() => setPage(page - 1)}
                >
                  <ChevronLeft />
                </button>
                <button
                  className="icon"
                  title="Next rows"
                  disabled={(page + 1) * pageSize >= selection.rows.length}
                  onClick={() => setPage(page + 1)}
                >
                  <ChevronRight />
                </button>
              </div>
            )}
            <button className="link" onClick={() => setSelection(undefined)}>
              Clear
            </button>
          </div>
          {selection.rows.length > 0 && (
            <table aria-label="Selected data rows">
              <thead>
                <tr>
                  <th scope="col">Data row</th>
                  <th scope="col">{r.column.name}</th>
                  <th scope="col">{r.yColumn.name}</th>
                </tr>
              </thead>
              <tbody>
                {selection.rows.slice(page * pageSize, (page + 1) * pageSize).map((n) => (
                  <tr key={n}>
                    <th scope="row">{n}</th>
                    <td>{table.rows[n - 1][r.column.position - 1] || <i>Blank</i>}</td>
                    <td>{table.rows[n - 1][r.yColumn.position - 1] || <i>Blank</i>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}
    </>
  )
}
