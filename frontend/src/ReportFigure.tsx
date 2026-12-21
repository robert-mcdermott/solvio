import {TrajectoryPlot} from './TrajectoryPlot'
import { MixedPlot } from './MixedPlot'
import { ExplorePlot } from './ExplorePlot'
import { RegressionPlot } from './RegressionPlot'
import { PathwayPlot } from './PathwayPlot'
import { CoveragePlot } from './CoveragePlot'
import { IntervalPlot } from './IntervalPlot'
import { AssociationPlots } from './AssociationPlots'
import { ProteinPlots } from './ProteinPlots'
import { PairPlot } from './ChatFigureView'
import { BoxFigure } from './ComparisonView'
import { ForestFigure } from './ForestFigure'
import { SurvivalFigure } from './SurvivalFigure'
import { VolcanoPlot } from './VolcanoPlot'
import { boxReport, type ChatFigure } from './chatFigures'
import { visitCounts, rowName, smd } from './cohort'
import { distribution } from './anndataChart'

type Row = { label: string; value: number | null; range?: number[] }

function Estimates({ axis, rows }: { axis: string; rows: Row[] }) {
  const values = rows.flatMap((r) => r.range ?? (r.value === null ? [] : [r.value]))
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values)
  const x = (v: number) => 4 + (292 * (v - lo)) / (hi - lo || 1)
  return (
    <table className="report-estimates">
      <caption>{axis}</caption>
      <tbody>
        {rows.map(({ label, value, range }, i) => (
          <tr key={i}>
            <th scope="row">{label}</th>
            <td>
              <svg viewBox="0 0 300 18" aria-hidden="true">
                <path d={'M' + x(0) + ' 0v18'} stroke="#9aadb1" />
                {value !== null && (
                  <>
                    <line
                      x1={x(range ? range[0] : 0)}
                      x2={x(range ? range[2] : value)}
                      y1={9}
                      y2={9}
                      stroke="#82bcb6"
                      strokeWidth="6"
                    />
                    <circle cx={x(value)} cy="9" r="4" fill="#065f59" />
                  </>
                )}
              </svg>
            </td>
            <td>{value === null ? 'Unavailable' : Number(value.toPrecision(5))}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function ReportFigure({ figure: f, synthetic }: { figure: ChatFigure; synthetic: boolean }) {
  switch (f.kind) {
    case 'trajectory': return <TrajectoryPlot figure={f} />
    case 'mixed': return <MixedPlot figure={f} />
    case 'exploration': return <ExplorePlot figure={f} />
    case 'regression':
      return <RegressionPlot figure={f} />
    case 'coverage':
      return <CoveragePlot data={f} />
    case 'bootstrap':
      return <IntervalPlot data={f} synthetic={synthetic} />
    case 'association':
      return <AssociationPlots synthetic={synthetic} data={f} index={f.initial} />
    case 'proteomics':
      return <ProteinPlots synthetic={synthetic} data={f} index={f.initial} />
    case 'volcano': {
      const genes = f.genes.map((g, row) => ({ ...g, row }))
      return (
        <>
          <VolcanoPlot
            report={{ plan: f, genes, synthetic, overview: f.overview }}
            filters={f}
            selected={genes[f.initial]}
          />
          {f.pathways && (
            <PathwayPlot
              data={f.pathways}
              title={f.contrast + ' vs ' + f.baseline}
              synthetic={synthetic}
            />
          )}
        </>
      )
    }
    case 'survival':
      return (
        <>
          <SurvivalFigure
            report={{ curves: f.curves, plan: f, synthetic }}
            bands
            time={f.initial}
          />
          {f.adjusted && (
            <SurvivalFigure
              report={{ curves: f.curves, plan: f, synthetic }}
              adjusted={f.adjusted}
              bands
              time={f.initial}
            />
          )}
        </>
      )
    case 'forest':
      return <ForestFigure report={{ data: f, synthetic }} />
    case 'scatter':
      return <PairPlot figure={f} synthetic={synthetic} />
    case 'grouped':
    case 'followup':
      return <BoxFigure report={boxReport(f)} figure={{ width: 175, palette: 'teal' }} />
    case 'cohort':
      return (
        <>
          {!!f.visits.length && (
            <Estimates
              axis={'Missing measurements · out of ' + f.total + ' participants'}
              rows={visitCounts(f).rows.map((v) => ({
                label: v.label,
                value: v.missing,
              }))}
            />
          )}
          {!!f.balance.length && (
            <Estimates
              axis={
                'Standardized difference · ' + f.groups!.names[1] + ' minus ' + f.groups!.names[0]
              }
              rows={f.balance.map((r) => ({
                label: rowName(r),
                value: smd(r),
              }))}
            />
          )}
        </>
      )
    case 'anndata':
      return (
        <Estimates
          axis={f.axis + (distribution(f.metric) ? ' · Median and interquartile range' : '')}
          rows={f.rows.map((r) => ({
            label: r.label,
            value: distribution(f.metric) ? (r.quartiles?.[1] ?? null) : r.used,
            range: r.quartiles ?? undefined,
          }))}
        />
      )
  }
}
