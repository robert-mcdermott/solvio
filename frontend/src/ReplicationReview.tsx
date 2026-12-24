import { prediction, propose } from './explanationTest'
import { useState } from 'react'
import { readSources } from './DictionaryCard'
import type { MappingTest } from './mappingTest'
import { bias, brief, findings, gain, share, siteLabels } from './replication'
import './replication.css'

export function ReplicationReview({ test, local }: { test: MappingTest; local: boolean }) {
  const r = test.evaluation!.exploration!
  const hypotheses = propose(r)
  const names = [test.outcome, ...test.factors]
  const [population, missing, calibration, site, next] = findings(
    r,
    names,
    test.metric === 'Brier score',
  )
  const [column, pick] = useState(0)
  const [labels, setLabels] = useState<string[]>()
  const [message, status] = useState('')
  const metrics = ['Score reduction', 'Mean error', 'Coverage']
  const rows = [r.earlier, r.test, ...r.sites]
  const selected = [gain, bias, share][column]
  const domain =
    column === 2 ? 100 : Math.max(...rows.map((v) => Math.abs(selected(v))), Number.EPSILON)
  const label = (i: number) =>
    i === 0 ? 'Earlier B' : i === 1 ? 'Test C' : (labels?.[i - 2] ?? 'Site ' + (i - 1))
  async function identify() {
    if (labels) {
      setLabels(undefined)
      return
    }
    status('Checking…')
    try {
      const [c] = await readSources(test.sources.slice(4))
      if (c.table.sha256 !== test.sources[4].sha256) throw Error('The test version changed.')
      const { unique } = siteLabels(c.table)
      if (unique?.length !== r.sites.length) throw Error('Site labels could not be verified.')
      setLabels(unique)
      status('')
    } catch (e) {
      status((e as Error).message)
    }
  }
  return (
    <section className="replication" aria-label="Exploratory replication checks">
      <small>Exploratory · Locked conclusion unchanged</small>
      <h4>What could explain the difference?</h4>
      <p>{population}</p>
      <div className="mapping-options">
        {metrics.map((m, i) => (
          <button
            key={m}
            type="button"
            className="subtle"
            aria-pressed={column === i}
            onClick={() => pick(i)}
          >
            {m}
          </button>
        ))}
      </div>
      <figure aria-label={metrics[column]}>
        {rows.map((row, i) => {
          const value = selected(row)
          const width = ((column === 2 ? 100 : 50) * Math.abs(value)) / domain
          return (
            <div key={i} className="replication-row">
              <span>
                {i >= 2 && labels ? 'Site ' + (i - 1) + ' · ' : ''}
                <span>{label(i)}</span>
              </span>
              <span className="replication-track" data-zero={column !== 2}>
                <i
                  style={{
                    width: width + '%',
                    left: (column === 2 ? 0 : value >= 0 ? 50 : 50 - width) + '%',
                  }}
                />
              </span>
              <strong>
                {brief(value)}
                {column === 2 ? '%' : ''}
              </strong>
            </div>
          )
        })}
        <figcaption>
          {
            [
              'Positive values favor harmonization. Scores use ' + test.metric + '.',
              'Predicted minus observed mean. Negative values indicate underprediction.',
              'Percentage of participants with all model fields observed.',
            ][column]
          }
        </figcaption>
      </figure>
      <p>{site}</p>
      {r.sites.length > 0 && local && (
        <>
          <button
            className="link"
            type="button"
            onClick={identify}
            disabled={message === 'Checking…'}
          >
            {labels ? 'Hide site names' : 'Show site names locally'}
          </button>{' '}
          <small role="status">{message}</small>
        </>
      )}
      <p>{missing}</p>
      <p>{calibration}</p>
      <p>
        <strong>Next check</strong> · {next}
      </p>
      <details>
        <summary>Compare measurements and population mix</summary>
        <div className="replication-scroll">
          <table>
            <thead>
              <tr>
                <th>Field</th>
                <th>Mean B</th>
                <th>Mean C</th>
                <th>Missing B</th>
                <th>Missing C</th>
                <th>Split</th>
                <th>Reweighted reduction</th>
              </tr>
            </thead>
            <tbody>
              {r.fields.map((f, i) => (
                <tr key={i}>
                  <th>{names[i]}</th>
                  <td>{brief(f.earlierMean)}</td>
                  <td>{brief(f.testMean)}</td>
                  <td>
                    {f.earlierMissing}/{r.earlier.total}
                  </td>
                  <td>
                    {f.testMissing}/{r.test.total}
                  </td>
                  <td>{f.split ?? '—'}</td>
                  <td>{f.standardized === undefined ? '—' : brief(f.standardized)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Means use complete rows. Each check separately gives the two groups in C the proportions
          observed in B. The split is at or below B’s lower median versus above, or 0 versus 1. Each
          group needs ten observations in each cohort. Continuous outcomes are excluded from
          reweighting. Outcome reweighting uses known labels and cannot estimate prospective
          performance.
        </p>
      </details>
      <details>
        <summary>Compare scores, calibration and site omissions</summary>
        <div className="replication-scroll">
          <table>
            <thead>
              <tr>
                <th>Cohort</th>
                <th>Complete</th>
                <th>Original</th>
                <th>Aligned</th>
                <th>Predicted before</th>
                <th>Predicted after</th>
                <th>Observed</th>
                <th>Reduction without site</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((p, i) => (
                <tr key={i}>
                  <th>{label(i)}</th>
                  <td>
                    {p.n}/{p.total}
                  </td>
                  <td>{brief(p.before)}</td>
                  <td>{brief(p.after)}</td>
                  <td>{brief(p.uncorrectedPrediction)}</td>
                  <td>{brief(p.predicted)}</td>
                  <td>{brief(p.observed)}</td>
                  <td>{i >= 2 ? brief(r.sites[i - 2].without) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          Original scores deliberately ignore predictor conversions. Predicted and observed means
          assess average calibration only. Site omissions pool the remaining test participants with
          predictions fixed. These exploratory comparisons cannot establish causes or change the
          registered verdict.
        </p>
      </details>
      {hypotheses.length > 0 && (
        <div>
          <h4>Predictions to test in a fresh cohort D</h4>
          <ol>
            {hypotheses.map((h) => (
              <li key={h.kind}>{prediction(test, h)}</li>
            ))}
          </ol>
          {local && (
            <p>
              To save these predictions before opening the data, ask{' '}
              <strong>“Register these explanations for @me/fresh.csv”</strong> using your library
              file.
            </p>
          )}
        </div>
      )}
      {local && hypotheses.length > 0 && <p>Ask “Compare these explanations with published evidence” to investigate them in PubMed.</p>}
    </section>
  )
}
