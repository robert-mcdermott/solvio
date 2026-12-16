import { ChevronDown, Download, Landmark } from 'lucide-react'
import type { Turn, Award } from './api'
import { searchCoverage } from './publications'
import { awards, fundingCsv } from './funding'
import { useEvidenceDownload } from './useEvidenceDownload'
import './funding.css'

export function Funding({
  turn,
  inspect,
  findPapers,
  busy,
}: {
  turn: Turn
  inspect: (i: number) => void
  findPapers?: (award: Pick<Award, 'applicationId' | 'coreProject'>) => void
  busy: boolean
}) {
  const rows = awards(turn.sources)
  const { save, error, exporting } = useEvidenceDownload(turn)
  if (!rows.length) return null
  return (
    <details className="timeline funding">
      <summary>
        <Landmark aria-hidden="true" size={19} />
        <span>NIH RePORTER awards</span>
        <small>{searchCoverage(turn.searches, rows.length) ?? rows.length + ' topic records'}</small>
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
        {findPapers && !rows.some(({ award }) => award.coreProject) && (
          <p>
            Publication lookup requires a core project number. Earlier searches may lack this field.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <p>
          Topic matches may mention partners. This search has no recipient, active status or fiscal
          year filter. Amounts apply to individual records. Related awards and subprojects can
          overlap. Project descriptions alone cannot establish outcomes.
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
                    {findPapers && a.coreProject && (
                      <button
                        className="link find-papers"
                        disabled={busy}
                        aria-label={'Find papers for ' + a.coreProject}
                        onClick={() => findPapers(a)}
                      >
                        Find papers
                      </button>
                    )}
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
