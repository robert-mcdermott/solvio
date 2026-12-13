import { TriangleAlert } from 'lucide-react'
import type { Source } from './api'
import { alertLabels, linkedPmid } from './publications'

export function PublicationAlerts({ source }: { source: Source }) {
  if (!source.publicationAlerts?.length) return null
  return (
    <div className="publication-alerts">
      <TriangleAlert aria-hidden="true" size={16} />
      <div>
        {source.publicationAlerts.map((alert, i) => {
          const id = linkedPmid(alert)
          return (
            <div key={i}>
              <strong>{alertLabels[alert.kind]}</strong>
              {id && (
                <>
                  {' '}
                  ·{' '}
                  <a
                    href={'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'}
                    target="_blank"
                    rel="noreferrer"
                  >
                    PMID {id}
                  </a>
                </>
              )}
            </div>
          )
        })}
        Check the original and any linked notices before citing.
      </div>
    </div>
  )
}
