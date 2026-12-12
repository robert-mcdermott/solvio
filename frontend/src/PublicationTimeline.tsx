import { useMemo, useState } from 'react'
import {
  ChartColumn,
  ChevronDown,
  Download,
  PanelRightOpen,
  Columns2,
  ImageDown,
} from 'lucide-react'
import { searchLabel, type Turn } from './api'
import { useEvidenceDownload } from './useEvidenceDownload'
import { ComparePublications } from './ComparePublications'
import { PublicationFigure } from './PublicationFigure'
import { selectedRows, timelineCsv, timelineData, type YearFilter } from './timeline'
import './timeline.css'

function scrollToChart(panel: HTMLDivElement | null) {
  panel?.parentElement?.scrollIntoView({ block: 'start' })
}

export function Timeline({ turn, inspect }: { turn: Turn; inspect: (i: number) => void }) {
  const [filter, setFilter] = useState<YearFilter>('all')
  const [panel, setPanel] = useState<'compare' | 'figure' | null>(null)
  const { save, error, exporting } = useEvidenceDownload(turn)
  const [open, setOpen] = useState(false)
  const data = useMemo(() => timelineData(turn), [turn])
  if (!data.rows.length || !data.searches.length) return null

  const { rows, years, missing, merged, excluded, repeats } = data
  const visible = selectedRows(data, filter)
  const max = Math.max(...years.map(([, count]) => count))
  const dated = years.filter(([year]) => year !== null)
  const range = dated.length > 1 ? dated[0][0] + '–' + dated.at(-1)![0] : dated[0]?.[0]
  const label = filter === 'all' ? 'All years' : (filter ?? 'Unknown year')

  function exportTable() {
    save(
      'solvio-publications-' + (filter ?? 'unknown') + '.csv',
      timelineCsv(data, filter),
      'text/csv',
    )
  }

  return (
    <>
      <details
        className="timeline"
        onToggle={(event) => {
          const panel = event.currentTarget
          if (event.target !== panel) return
          setOpen(panel.open)
        }}
      >
        <summary>
          <ChartColumn aria-hidden="true" size={19} />
          <span>Publication timeline</span>
          <small>
            {rows.length} {rows.length === 1 ? 'record' : 'records'} · {range ?? 'Years unknown'}
          </small>
          <ChevronDown aria-hidden="true" size={17} />
        </summary>
        {open && (
          <div className="timeline-body" ref={scrollToChart}>
            <p>
              Choose a year to filter these records. This limited sample cannot show publication
              trends.
            </p>
            <div className="timeline-heading">
              <strong>Records by publication year</strong>
              <button
                className="link"
                onClick={() => setFilter('all')}
                disabled={exporting || filter === 'all'}
              >
                All years
              </button>
            </div>
            <div
              className="year-chart"
              role="group"
              aria-label="Filter records by publication year"
            >
              {years.map(([year, count]) => (
                <button
                  key={year ?? 'missing'}
                  aria-label={
                    (year ?? 'Unknown year') + ', ' + count + (count === 1 ? ' record' : ' records')
                  }
                  disabled={exporting}
                  aria-pressed={filter === year}
                  onClick={() => setFilter(filter === year ? 'all' : year)}
                >
                  {year ?? 'Unknown'}
                  <span className="year-track" aria-hidden="true">
                    <span
                      className={year === null ? 'undated' : ''}
                      style={{ width: (100 * count) / max + '%' }}
                    />
                  </span>
                  <b>{count}</b>
                </button>
              ))}
            </div>
            <div className="timeline-heading">
              <strong role="status">
                {label} · {visible.length} of {rows.length}
              </strong>
              <div className="publication-tools">
                {rows.length > 1 && (
                  <button
                    className="subtle"
                    disabled={exporting}
                    onClick={() => setPanel('compare')}
                  >
                    <Columns2 aria-hidden="true" />
                    Compare papers
                  </button>
                )}
                <button className="subtle" disabled={exporting} onClick={() => setPanel('figure')}>
                  <ImageDown aria-hidden="true" />
                  Figure
                </button>
                <button className="subtle" onClick={exportTable} disabled={exporting}>
                  <Download aria-hidden="true" />
                  {exporting ? 'Checking access…' : 'Export CSV'}
                </button>
              </div>
            </div>
            <p className="export-hint">
              CSV includes the shown rows and literature search queries.
            </p>
            {error && <p role="alert">{error}</p>}
            <table aria-label={'Publications · ' + label}>
              <thead>
                <tr>
                  <th scope="col">Year</th>
                  <th scope="col">Publication</th>
                </tr>
              </thead>
              <tbody>
                {visible.map(({ source, number, year, also }) => (
                  <tr key={number}>
                    <td>{year ?? 'Unknown'}</td>
                    <td>
                      <button className="publication-link" onClick={() => inspect(number - 1)}>
                        <span>
                          [{number}] {source.title}
                        </span>
                        <PanelRightOpen size={15} aria-hidden="true" />
                      </button>
                      <small>
                        {source.key}
                        {also.map((item) => (
                          <button
                            key={item.number}
                            className="link"
                            onClick={() => inspect(item.number - 1)}
                          >
                            Also [{item.number}] {item.source.key}
                          </button>
                        ))}
                      </small>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <details className="timeline-methods">
              <summary>
                Searches and exclusions · {missing} missing {missing === 1 ? 'year' : 'years'}
              </summary>
              <p>
                Only years present in the retrieved sample appear. The first record supplies the
                year for a match. Older records use saved publication details when available.
              </p>
              <p>
                Non-publication records excluded · {excluded}
                <br />
                Repeat results removed during search · {repeats}
                <br />
                Additional records matched by ID or DOI · {merged}
              </p>
              {data.searches.map((s, i) => (
                <p key={i}>
                  <b>
                    {i + 1}. {searchLabel(s)}
                  </b>
                  <br />
                  {new Date(s.time).toLocaleString()} · Limit {s.limit} ·{' '}
                  {s.count === null
                    ? (s.error ?? 'Unavailable')
                    : s.count.toLocaleString() + ' hits'}
                  <br />
                  {s.query}
                </p>
              ))}
            </details>
          </div>
        )}
      </details>
      {panel === 'compare' && (
        <ComparePublications
          turn={turn}
          data={data}
          filter={filter}
          close={() => setPanel(null)}
          inspect={inspect}
        />
      )}
      {panel === 'figure' && (
        <PublicationFigure turn={turn} data={data} filter={filter} close={() => setPanel(null)} />
      )}
    </>
  )
}
