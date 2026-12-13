import { ChevronDown, Download, Landmark } from 'lucide-react'
import type { Turn } from './api'
import { awards, fundingCsv } from './funding'
import { useEvidenceDownload } from './useEvidenceDownload'
import './funding.css'

export function Funding({ turn, inspect }: { turn: Turn; inspect: (i: number) => void }) {
  const rows = awards(turn.sources)
  const { save, error, exporting } = useEvidenceDownload(turn)
  if (!rows.length) return null
  return (
    <details className="timeline funding">
      <summary>
        <Landmark aria-hidden="true" size={19} />
        <span>NIH RePORTER awards</span>
        <small>
          {rows.length} {rows.length === 1 ? 'record' : 'records'}
        </small>
        <ChevronDown aria-hidden="true" size={17} />
      </summary>
      <div className="timeline-body">
        <div className="timeline-heading">
          <strong>Funding by fiscal year</strong>
          <button
            className="subtle"
            disabled={exporting}
            onClick={() => save('solvio-awards.csv', fundingCsv(rows), 'text/csv')}
          >
            <Download aria-hidden="true" /> Award CSV
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
        <p>
          Amounts apply to individual records. Related awards and subprojects can overlap. Project
          descriptions alone cannot establish outcomes.
        </p>
        <div className="award-scroll" tabIndex={0} role="region" aria-label="Award records">
          <table aria-label="Project funding">
            <thead>
              <tr>
                <th>Project</th>
                <th>Recipient and contact PI</th>
                <th>FY</th>
                <th>Amount (USD)</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(({ number, source, award: a }) => (
                <tr key={source.key}>
                  <th scope="row">
                    <button className="link" onClick={() => inspect(number - 1)}>
                      [{number}] {source.title}
                    </button>
                    <small>
                      {a.subproject && 'Subproject · '}
                      {a.projectNumber}
                    </small>
                  </th>
                  <td>
                    {a.institution || 'Recipient unavailable'}
                    <small>{a.contactPi || 'PI unavailable'}</small>
                  </td>
                  <td>{a.fiscalYear}</td>
                  <td>
                    {a.amountUsd === null
                      ? 'Unreported'
                      : '$' + a.amountUsd.toLocaleString('en-US')}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </details>
  )
}
