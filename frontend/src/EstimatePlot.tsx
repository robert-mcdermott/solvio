import type { RatioComparison } from './citations'

type Props = {
  group: RatioComparison
  sources: { title: string }[]
  inspect: (index: number) => void
}

export function EstimatePlot({ group, sources, inspect }: Props) {
  const { measure, items, summary, limits } = group
  // Symmetric log axis. Equal fold changes lie equally far from the null.
  const extent = Math.max(...items.flatMap(({ low, high }) => [-Math.log(Number(low)), Math.log(Number(high))]))
  const position = (value: string) => 50 + 46 * Math.log(Number(value)) / extent
  return (
    <section className="study-findings estimate-plot" aria-label={'Checked estimates · ' + measure}>
      <strong>Checked estimates · {measure} · {group.endpoint}</strong>
      <p>{summary}</p>
      <p className="fine">Points and reported confidence intervals · Log scale · Center line at 1</p>
      {items.map(({ statement, source, point, low, high, range, text, context, level = '95' }) => (
        <div className="estimate-row" key={source}>
          <button type="button" className="link" onClick={() => inspect(source - 1)}>
            [{source}] {sources[source - 1]?.title}
          </button>
          <div className="estimate-values">
            <div className="estimate-scale" aria-hidden="true">
              <span style={{ left: position(low) + '%', width: position(high) - position(low) + '%' }} />
              <i style={{ left: position(point) + '%' }} />
            </div>
            <span>{point} ({level}% CI {low} to {high})</span>
          </div>
          {range && <p className="fine">The reported interval covers ratios {range}.</p>}
          <details className="fine">
            <summary>{statement ? 'Source passage for statement ' + statement : 'Check the original result'}</summary>
            <blockquote>{text}</blockquote>
            {context && <><strong>Study context</strong><blockquote>{context}</blockquote></>}
          </details>
        </div>
      ))}
      <p className="fine">{limits}</p>
    </section>
  )
}
