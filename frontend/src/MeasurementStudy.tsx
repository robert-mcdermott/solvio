import { useMemo, useState } from 'react'
import { BringToChat, ResultCard } from './ChatResult'
import { tableFigure } from './chatFigures'
import { id } from './dataPlans'
import type { Dataset } from './dataset'
import type { profile } from './descriptive'
import {
  prepareStudy,
  runStudy,
  studyMethods,
  type studyColumns,
  type StudyMethod,
} from './studyAnalysis'
import { StudyDownloads } from './StudyDownloads'

export function MeasurementStudy({
  table,
  columns,
  choices,
  question,
  back,
  exit,
  verified,
}: {
  table: Dataset
  columns: ReturnType<typeof profile>
  choices: NonNullable<ReturnType<typeof studyColumns>>
  question: string
  back: () => void
  exit: () => void
  verified?: StudyMethod
}) {
  const [plan, setPlan] = useState(choices.plan)
  const [method, run] = useState(verified)
  const grouped = plan.operation === 'groups'
  const prepared = useMemo(() => {
    if (!plan.x || !plan.y) return {}
    try {
      return { review: prepareStudy(table, plan, columns) }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [plan, table, columns])
  const { review, error } = prepared
  const output = useMemo(() => {
    if (!method) return
    try {
      const result = runStudy(table, plan, method)
      return {
        ...result,
        figure: tableFigure(result.result, 'effect' in result.report ? result.report.effect : null),
        source: {
          settings: { kind: 'table' as const, plan, method },
          input: table.sha256,
          report: result.report,
        },
      }
    } catch (e) {
      return { error: (e as Error).message }
    }
  }, [method, table, plan])
  const settings = (key: 'x' | 'y', label: string) => (
    <label>
      {label}
      <select value={plan[key] ?? ''} onChange={(e) => setPlan({ ...plan, [key]: e.target.value })}>
        <option value="">Choose a column</option>
        {(key === 'x' ? choices.outcomes : choices.partners).map((c) => (
          <option value={id(c.index)} key={c.index}>
            {c.name}
          </option>
        ))}
      </select>
    </label>
  )
  return (
    <section className="data-analysis analysis-start" aria-label="Study analysis">
      <div className="analysis-actions">
        <button className="link" onClick={exit}>
          Close analysis
        </button>
        <small>
          In this browser · {table.rows.length} rows · {table.columns.length} columns
        </small>
      </div>
      <h2>{question}</h2>
      {!method ? (
        <>
          {(!plan.x || !plan.y) && (
            <p>Which columns should I use? Choose one comparison at a time.</p>
          )}
          <div className="analysis-options">
            {settings('x', grouped ? 'Continuous outcome' : 'First measurement')}
            {settings('y', grouped ? 'Group by' : 'Second measurement')}
          </div>
          {error && <p role="alert">{error}</p>}
          {review && (
            <>
              <h3>{studyMethods[review.method]}</h3>
              {review.reason && (
                <p role="status">
                  {review.reason}{' '}
                  {grouped
                    ? 'I can summarize the groups without testing a difference.'
                    : 'Treat the correlations as descriptive.'}
                </p>
              )}
              {review.method === 'welch' && 'groups' in review.result.report && (
                <p>
                  I found two groups. I’ll compare the means ({review.result.report.groups[1].value}{' '}
                  minus {review.result.report.groups[0].value}) using separate variances, a 95%
                  confidence interval and a two-sided test. Confirm that each row represents an
                  independent observation.
                </p>
              )}
              {!grouped && (
                <p>
                  I’ll check linear and rank association on the same pairs and draw an interactive
                  scatter plot. This estimates association without a significance test.
                </p>
              )}
              <p>
                {review.included} of {table.rows.length} rows have both values. I’ll use all
                complete rows without adjustment. Blanks, NA, N/A and NULL count as missing.
              </p>
              <div className="analysis-actions">
                <button className="primary" onClick={() => run(review.method)}>
                  {review.method === 'welch' ? 'Confirm independent rows and run' : 'Run analysis'}
                </button>
                {review.method === 'welch' && (
                  <button className="subtle" onClick={() => run('distributions')}>
                    Summarize only
                  </button>
                )}
                <button className="link" onClick={back}>
                  Other analyses
                </button>
              </div>
            </>
          )}
          {!review && (
            <button className="link" onClick={back}>
              Other analyses
            </button>
          )}
        </>
      ) : (
        <>
          {output &&
            ('error' in output ? (
              <p role="alert">{output.error}</p>
            ) : (
              <>
                <ResultCard preview result={{ ...output.snapshot, figure: output.figure }} />
                <StudyDownloads
                  snapshot={{ ...output.snapshot, figure: output.figure }}
                  source={output.source}
                />
                <BringToChat
                  build={() => output.snapshot}
                  plot={output.figure ? () => output.figure! : undefined}
                  source={() => output.source}
                />
              </>
            ))}
          <button className="link" onClick={() => run(undefined)}>
            Revise comparison
          </button>
        </>
      )}
    </section>
  )
}
