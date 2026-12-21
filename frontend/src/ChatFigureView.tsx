import {TrajectoryPlot} from './TrajectoryPlot'
import { MixedPlot } from './MixedPlot'
import { ExplorePlot } from './ExplorePlot'
import { RegressionPlot } from './RegressionPlot'
import { PathwayTable } from './PathwayTable'
import { CoveragePlot } from './CoveragePlot'
import { IntervalPlot } from './IntervalPlot'
import { AssociationPlots } from './AssociationPlots'
import { ProteinPlots } from './ProteinPlots'
import { CohortChart } from './CohortChart'
import { distribution, type AnnDataFigure } from './anndataChart'
import { memo, useMemo, useState } from 'react'
import { VolcanoPlot } from './VolcanoPlot'
import { ForestFigure } from './ForestFigure'
import { SurvivalFigure } from './SurvivalFigure'
import { nearestPoint, scatterPlot } from './scatter'
import { BoxFigure } from './ComparisonView'
import type { FigureSettings } from './replay'
import {
  boxReport,
  boxLabel,
  type GroupedFigure,
  type FollowupFigure,
  followupTimes,
  type ChatFigure,
} from './chatFigures'
import { fit } from './PlotTools'

type Props = {
  figure: ChatFigure
  synthetic: boolean
  index: number
  select: (index: number) => void
}
export const ChatFigureView = memo(function ChatFigureView({
  figure,
  synthetic,
  index,
  select,
}: Props) {
  const [query, search] = useState('')
  const [bands, showBands] = useState(figure.kind === 'survival' && !!figure.adjusted?.checks)
  const genes = useMemo(
    () => (figure.kind === 'volcano' ? figure.genes.map((gene, row) => ({ ...gene, row })) : []),
    [figure],
  )
  if (figure.kind === 'trajectory') return <TrajectoryPlot figure={figure} index={index} select={select} />
  if (figure.kind === 'mixed') return <MixedPlot figure={figure} index={index} select={select} />
  if (figure.kind === 'exploration') return <ExplorePlot figure={figure} index={index} select={select} />
  if (figure.kind === 'regression')
    return <RegressionPlot figure={figure} index={index} select={select} />
  if (figure.kind === 'coverage')
    return <CoveragePlot data={figure} index={index} select={select} />
  if (figure.kind === 'bootstrap')
    return <IntervalPlot data={figure} synthetic={synthetic} index={index} select={select} />
  if (figure.kind === 'association')
    return <AssociationPlots synthetic={synthetic} data={figure} index={index} select={select} />
  if (figure.kind === 'proteomics')
    return <ProteinPlots synthetic={synthetic} data={figure} index={index} select={select} />
  if (figure.kind === 'cohort') return <CohortChart data={figure} index={index} select={select} />
  if (figure.kind === 'volcano') {
    const matches = genes.filter((g) =>
      g.name.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()),
    )
    return (
      <>
        <VolcanoPlot
          report={{ plan: figure, genes, synthetic, overview: figure.overview }}
          filters={figure}
          selected={genes[index]}
          pick={(g) => {
            search('')
            select(g.row)
          }}
        />
        {figure.pathways && (
          <PathwayTable
            data={figure.pathways}
            title={figure.contrast + ' vs ' + figure.baseline}
            synthetic={synthetic}
          />
        )}
        {figure.overview && (
          <p>
            Search covers {genes.length} of {figure.overview.tested} tested features. Open the
            original analysis or full CSV for other IDs. Cutoffs apply to individual tests before
            binning.
          </p>
        )}
        <div className="chart-controls">
          <input
            type="search"
            placeholder="Find gene"
            aria-label="Find gene in chart"
            value={query}
            onChange={(e) => {
              search(e.target.value)
              const found = genes.find(
                (g) => g.name.toLowerCase() === e.target.value.trim().toLowerCase(),
              )
              if (found) select(found.row)
            }}
          />
          <select
            aria-label="Select gene"
            value={matches.some((g) => g.row === index) ? index : -1}
            onChange={(e) => select(Number(e.target.value))}
          >
            <option value={-1} disabled>
              {matches.length ? 'Choose gene' : 'No matches'}
            </option>
            {matches.map((g) => (
              <option key={g.row} value={g.row}>
                {g.name}
              </option>
            ))}
          </select>
          <span>
            {matches.length} of {genes.length} genes
          </span>
        </div>
      </>
    )
  }
  if (figure.kind === 'forest') {
    return (
      <div className="chat-studies">
        <ForestFigure report={{ data: figure, synthetic }} active={index} select={select} />
      </div>
    )
  }
  if (figure.kind === 'survival') {
    const times = followupTimes(figure)
    const inspect = (target: number) =>
      select(
        times.reduce(
          (best, t, i) => (Math.abs(target - t) < Math.abs(target - times[best]) ? i : best),
          0,
        ),
      )
    return (
      <>
        <SurvivalFigure
          report={{ curves: figure.curves, plan: figure, synthetic }}
          bands={bands}
          time={times[index]}
          inspect={inspect}
        />
        {figure.adjusted && (
          <SurvivalFigure
            report={{ curves: figure.curves, plan: figure, synthetic }}
            adjusted={figure.adjusted}
            bands={bands}
            time={times[index]}
            inspect={inspect}
          />
        )}
        <div className="chart-controls">
          <input
            aria-label="Inspect follow-up"
            type="range"
            min="0"
            max={times.length - 1}
            value={index}
            aria-valuetext={times[index] + ' ' + figure.unit}
            onChange={(e) => select(Number(e.target.value))}
          />
          <label>
            <input type="checkbox" checked={bands} onChange={(e) => showBands(e.target.checked)} />{' '}
            Show 95% intervals
          </label>
        </div>
      </>
    )
  }
  if (figure.kind === 'followup' || figure.kind === 'grouped')
    return <BoxPlot data={figure} index={index} select={select} />
  if (figure.kind === 'anndata') return <GroupPlot figure={figure} index={index} select={select} />
  return <PairPlot figure={figure} synthetic={synthetic} index={index} select={select} />
})

export function PairPlot({
  figure,
  synthetic,
  index = 0,
  select,
}: Pick<Props, 'synthetic'> &
  Partial<Pick<Props, 'select' | 'index'>> & { figure: Extract<ChatFigure, { kind: 'scatter' }> }) {
  const plot = useMemo(
    () => scatterPlot({ points: figure.pairs.map(([x, y], row) => ({ x, y, row })) }, 175),
    [figure],
  )
  const { width, height, left, right, top, bottom, marks, xTicks, yTicks } = plot
  const { cx, cy } = marks[index]
  return (
    <>
      <svg
        xmlns="http://www.w3.org/2000/svg"
        viewBox={'0 0 ' + width + ' ' + height}
        role="img"
        aria-label={'Scatter plot · ' + figure.y + ' vs ' + figure.x}
        fontFamily="Arial, sans-serif"
        fontSize="9"
        fill="#1b3649"
        onClick={
          select &&
          ((e) => {
            const matrix = e.currentTarget.getScreenCTM()
            if (!matrix) return
            const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(matrix.inverse())
            const next = nearestPoint(marks, p.x, p.y, 10)
            if (next >= 0) select(next)
          })
        }
      >
        <rect width={width} height={height} fill="white" />
        <text x={left} y="18" fill="#086e68" fontSize="9" fontWeight="bold" letterSpacing="1">
          {synthetic ? 'SYNTHETIC EXAMPLE  /  ' : ''}COMPLETE PAIRS · n = {marks.length}
        </text>
        {yTicks.map((t) => (
          <g key={t.y}>
            <path d={'M' + left + ' ' + t.y + 'H' + right} stroke="#dce6eb" />
            <text x={left - 5} y={t.y + 3} textAnchor="end">
              {t.label}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <g key={t.x}>
            <path d={'M' + t.x + ' ' + top + 'V' + bottom} stroke="#dce6eb" />
            <text x={t.labelX} y={bottom + 11 + t.line * 10} textAnchor="middle">
              {t.label}
            </text>
          </g>
        ))}
        <path
          d={'M' + left + ' ' + top + 'V' + bottom + 'H' + right}
          fill="none"
          stroke="#8397a8"
        />
        <text x={(left + right) / 2} y={height - 7} textAnchor="middle">
          {fit(figure.x, right - left, 9)}
        </text>
        <text
          transform={'translate(13 ' + (top + bottom) / 2 + ') rotate(-90)'}
          textAnchor="middle"
        >
          {fit(figure.y, bottom - top, 9)}
        </text>
        {marks.map((m, i) => (
          <circle key={i} {...m} r={marks.length > 500 ? 1.7 : 3} fill="#087971" fillOpacity=".7" />
        ))}
        {select && (
          <circle cx={cx} cy={cy} r="5.5" fill="none" stroke="#253c75" strokeWidth="1.6" />
        )}
      </svg>
      {select && (
        <div className="chart-controls">
          <input
            type="range"
            min="0"
            max={marks.length - 1}
            value={index}
            aria-label="Select complete pair"
            onChange={(e) => select(Number(e.target.value))}
          />
          <span>
            Pair {index + 1} of {marks.length}
          </span>
        </div>
      )}
    </>
  )
}

function GroupPlot({
  figure,
  index,
  select,
}: Pick<Props, 'index' | 'select'> & { figure: AnnDataFigure }) {
  const { metric, axis, visits, rows } = figure
  const stats = distribution(metric)
  const values = rows.flatMap((row) => (stats ? (row.quartiles ?? []) : [row.used]))
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values)
  const at = (v: number) => (100 * (v - lo)) / (hi - lo || 1)
  const fmt = (v: number) => String(+v.toPrecision(5))
  return (
    <div className="group-plot" role="group" aria-label={metric + ' chart'}>
      <strong>
        {axis}
        {visits && ' · ' + visits}
      </strong>
      <p>
        {!values.length
          ? 'No group has two usable contributors. Counts only.'
          : stats
            ? 'Dots show medians. Lines span Q1 to Q3. Select a group to see the values and counts.'
            : 'Select a group to inspect its count.'}
      </p>
      {hi !== lo && (
        <div className="group-scale" aria-hidden="true">
          <span>{fmt(lo)}</span>
          <span>{fmt(hi)}</span>
        </div>
      )}
      <div className="group-scroll">
        {rows.map(({ label, used, total, quartiles: q }, i) => (
          <button type="button" key={i} aria-pressed={i === index} onClick={() => select(i)}>
            <span>
              {label}
              {stats && (
                <small>
                  {used} of {total} {visits ? 'pairs' : 'donors'}
                </small>
              )}
            </span>
            <span className="group-track" aria-hidden="true">
              <i style={{ left: at(0) + '%' }} />
              {q ? (
                <>
                  <b style={{ left: at(q[0]) + '%', width: at(q[2]) - at(q[0]) + '%' }} />
                  <em style={{ left: at(q[1]) + '%' }} />
                </>
              ) : (
                !stats && <b style={{ left: 0, width: at(used) + '%' }} />
              )}
            </span>
            <strong>
              {q ? fmt(q[1]) : !stats ? used.toLocaleString() : used ? 'Withheld' : 'No data'}
            </strong>
          </button>
        ))}
      </div>
    </div>
  )
}

function BoxPlot({
  data,
  index,
  select,
}: { data: FollowupFigure | GroupedFigure } & Pick<Props, 'index' | 'select'>) {
  const [style, setStyle] = useState<FigureSettings>({ width: 175, palette: 'teal' })
  return (
    <>
      <BoxFigure report={boxReport(data)} figure={style} onFigure={setStyle} />
      <div className="chart-controls">
        {data.groups.map((g, i) => (
          <button
            key={i}
            className="subtle"
            type="button"
            aria-pressed={index === i}
            onClick={() => select(i)}
          >
            {boxLabel(data, i)} · {g.observed}/{g.count}
          </button>
        ))}
      </div>
    </>
  )
}
