import { useState } from 'react'
import { Download, Plus, X, PanelRightOpen } from 'lucide-react'
import { Modal } from './Dialogs'
import { searchLabel, type Turn } from './api'
import {
  comparisonCsv,
  publicationAlerts,
  selectedRows,
  type Publication,
  type TimelineData,
  type YearFilter,
} from './timeline'
import { useEvidenceDownload } from './useEvidenceDownload'

export function ComparePublications({
  turn,
  data,
  filter,
  close,
  inspect,
}: {
  turn: Turn
  data: TimelineData
  filter: YearFilter
  close: () => void
  inspect: (index: number) => void
}) {
  // Start with the filtered records, allowing comparison across years.
  const candidates = [...new Set([...selectedRows(data, filter), ...data.rows])]
  const [numbers, setNumbers] = useState(() => candidates.slice(0, 2).map((r) => r.number))
  const [expanded, setExpanded] = useState(false)
  const { save, error, exporting } = useEvidenceDownload(turn)
  const selected = numbers.map((n) => data.rows.find((r) => r.number === n)!)
  const next = candidates.find((r) => !numbers.includes(r.number))
  const fields: [string, (row: Publication) => string][] = [
    ['Year', (r) => String(r.year ?? 'Unknown')],
    ['Authors', (r) => r.source.authors],
    ['Record type', (r) => r.source.type],
    ['Publication alerts', publicationAlerts],
    ['Details', (r) => r.source.detail],
    ['DOI', (r) => r.source.doi],
    [
      'Found by',
      (r) =>
        r.attempts.map((i) => i + '. ' + searchLabel(data.searches[i - 1])).join('\n') ||
        'Search link unavailable',
    ],
    ['Excerpt', (r) => r.source.excerpt],
  ]

  return (
    <Modal title="Compare publications" close={close}>
      <div className="paper-comparison">
        <p>
          Choose from all years in this search. Records may contain partial abstracts or excerpts.
          Check the originals before drawing conclusions.
        </p>
        <div className="comparison-actions">
          {selected.some((row) => row.source.excerpt?.length > 360) && (
            <button className="subtle" onClick={() => setExpanded(!expanded)}>
              {expanded ? 'Shorten excerpts' : 'Show full excerpts'}
            </button>
          )}
          {numbers.length === 2 && next && (
            <button
              className="subtle"
              disabled={exporting}
              onClick={() => setNumbers([...numbers, next.number])}
            >
              <Plus aria-hidden="true" />
              Add third paper
            </button>
          )}
          {numbers.length === 3 && (
            <button
              className="subtle"
              disabled={exporting}
              onClick={() => setNumbers(numbers.slice(0, 2))}
            >
              <X aria-hidden="true" />
              Remove third paper
            </button>
          )}
        </div>
        {numbers.length === 3 && (
          <small className="scroll-hint">Scroll sideways to see all three papers.</small>
        )}
        <div
          className="comparison-scroll"
          tabIndex={0}
          role="region"
          aria-label="Side-by-side publication details"
        >
          <table aria-label="Publication comparison">
            <thead>
              <tr>
                <th scope="col">Paper</th>
                {selected.map((row, i) => (
                  <th scope="col" key={i}>
                    <select
                      aria-label={'Paper ' + (i + 1)}
                      value={row.number}
                      disabled={exporting}
                      onChange={(event) =>
                        setNumbers(
                          numbers.map((n, j) => (j === i ? Number(event.target.value) : n)),
                        )
                      }
                    >
                      {data.rows.map((r) => (
                        <option
                          key={r.number}
                          value={r.number}
                          disabled={numbers.includes(r.number) && r !== row}
                        >
                          [{r.number}] {r.year ?? 'Unknown'}
                          {r !== row && ' · ' + r.source.title}
                        </option>
                      ))}
                    </select>
                    <button
                      className="publication-link"
                      title={row.source.title}
                      onClick={() => {
                        close()
                        inspect(row.number - 1)
                      }}
                    >
                      <span>{row.source.title}</span>
                      <PanelRightOpen size={15} aria-hidden="true" />
                    </button>
                    <small>
                      {row.source.kind} · {row.source.key}
                    </small>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {fields.map(([name, value]) => (
                <tr key={name}>
                  <th scope="row">{name}</th>
                  {selected.map((row) => {
                    const text = value(row) || 'Not reported'
                    return (
                      <td key={row.number}>
                        {name === 'Excerpt' && !expanded && text.length > 360
                          ? text.slice(0, 360) + '…'
                          : text}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="evidence-actions">
          <small>CSV includes the selected papers, saved excerpts and literature queries.</small>
          <button
            className="primary"
            disabled={exporting}
            onClick={() => save('solvio-comparison.csv', comparisonCsv(data, selected), 'text/csv')}
          >
            <Download aria-hidden="true" />
            {exporting ? 'Checking access…' : 'Export comparison CSV'}
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
      </div>
    </Modal>
  )
}
