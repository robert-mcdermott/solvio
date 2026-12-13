import { useState } from 'react'
import { Download, Table2 } from 'lucide-react'
import { download, type Source } from './api'
import {
  fieldCoverage,
  outcomeQuestions,
  type OutcomeField,
  type ReviewField,
  passage,
  reviewCsv,
  type ReviewTable,
} from './reviewTable'
import './study-review.css'

export function StudyReview({
  screened,
  table,
  sources,
  inspect,
}: {
  screened: boolean
  table: ReviewTable
  sources: Source[]
  inspect: (index: number) => void
}) {
  const outcomes = table.template === 'outcomes'
  const [field, pick] = useState<ReviewField>(outcomes ? 'analyzed' : 'outcomes')
  const covered = table.rows.filter((r) => Object.keys(r.quotes).length > 0).length
  return (
    <section className="review-sample" aria-label="Study review">
      <div className="sample-head">
        <Table2 size={18} />
        <strong>{outcomes ? 'Outcomes & follow-up' : 'Study review'}</strong>
        <span>
          v{table.version} · {covered} of {table.rows.length} abstracts with selections
        </span>
        <button
          className="subtle"
          onClick={() => download('solvio-study-review.csv', reviewCsv(table, sources), 'text/csv')}
        >
          <Download size={15} /> CSV
        </button>
      </div>
      <p>
        {screened
          ? 'You selected these abstracts during screening.'
          : 'Solvio sampled up to five abstracts across the searches.'}{' '}
        {outcomes && 'Counts show abstracts with a proposed passage per field. '}Check the proposed
        passages against the original records. A missing selection does not mean the paper omitted
        the detail.
      </p>
      {!!table.rows.length && (
        <>
          <div
            role="group"
            aria-label="Study field"
            className={outcomes ? 'outcome-fields' : 'sample-fields'}
          >
            {fieldCoverage(table).map(({ key, label, count }) => (
              <button key={key} aria-pressed={field === key} onClick={() => pick(key)}>
                {label}
                {outcomes && (
                  <span
                    aria-label={count + ' of ' + table.rows.length + ' abstracts with passages'}
                  >
                    {count}/{table.rows.length}
                  </span>
                )}
              </button>
            ))}
          </div>
          {outcomes && (
            <p className="field-question" aria-live="polite">
              {outcomeQuestions[field as OutcomeField]}
            </p>
          )}
          {table.rows.map((row) => {
            const text = passage(row, field)
            return (
              <div key={row.source} className="sample-row">
                <button className="sample-paper" onClick={() => inspect(row.source - 1)}>
                  <b>[{row.source}]</b> {sources[row.source - 1].title}
                </button>
                {text ? (
                  <div>
                    <b>§{row.fields[field]}</b> {text}
                  </div>
                ) : (
                  <em>No passage selected</em>
                )}
              </div>
            )
          })}
        </>
      )}
      {!!table.skipped.length && (
        <details>
          <summary>Outside the sample · {table.skipped.length}</summary>
          {table.skipped.map((item) => (
            <div key={item.source} className="sample-row">
              <button className="sample-paper" onClick={() => inspect(item.source - 1)}>
                <b>[{item.source}]</b> {sources[item.source - 1].title}
              </button>
              <em>{item.reason}</em>
            </div>
          ))}
        </details>
      )}
    </section>
  )
}
