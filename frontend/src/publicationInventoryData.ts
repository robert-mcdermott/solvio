import type { Bibliography, PublicationGroup, PublicationScreen } from './api'
import { csvCell } from './csv.ts'
import { alertLabels } from './publications.ts'

export const groupLabels: Record<PublicationGroup, string> = {
  priority: 'Priority',
  flag: 'Flagged by phrase',
  review: 'Manual review',
  unmatched: 'Unmatched',
}
export type PublicationSubset = PublicationGroup | 'retained' | 'missing' | 'flagged' | 'excluded'
export const publicationUrl = (id: string) => 'https://pubmed.ncbi.nlm.nih.gov/' + id + '/'
export const pubmedQueryUrl = (query: string) =>
  'https://pubmed.ncbi.nlm.nih.gov/?term=' + encodeURIComponent(query)

export function filterPublications(
  data: Bibliography,
  year: string,
  subset: PublicationSubset,
  query: string,
) {
  const term = query.trim().toLowerCase()
  return data.rows.filter((r) => {
    if (r.excluded !== (subset === 'excluded')) return false
    if (year && String(r.year ?? 'Undated') !== year) return false
    if (subset in groupLabels && r.triage?.group !== subset) return false
    if (subset === 'missing' && r.abstract) return false
    if (subset === 'flagged' && !r.alerts.length) return false
    return !term || [r.pmid, r.title, r.journal, r.doi].join(' ').toLowerCase().includes(term)
  })
}

export function auditCsv(
  data: Bibliography,
  query: string,
  time: string,
  screen?: PublicationScreen,
) {
  const header = [
    'PMID',
    'Publication year',
    'Title',
    'Journal',
    'DOI',
    'Abstract present',
    'Metadata screen',
    'Alerts',
    ...(screen
      ? ['Priority phrases', 'Flag phrases', 'Screening group', 'Priority matches', 'Flag matches']
      : []),
    'Source',
    'Query',
    'Retrieved UTC',
  ]
  const rows = data.rows.map((r) => [
    r.pmid,
    r.year,
    r.title,
    r.journal,
    r.doi,
    r.abstract ? 'Yes' : 'No',
    r.excluded ? r.exclusion || 'Excluded by publication status' : 'Retained',
    r.alerts.map((a) => alertLabels[a.kind] + (a.pmid ? ' (PMID ' + a.pmid + ')' : '')).join(' | '),
    ...(screen
      ? [
          screen.priority,
          screen.flag,
          r.triage ? groupLabels[r.triage.group] : 'Not screened',
          r.triage?.priority.join(' | ') || '',
          r.triage?.flag.join(' | ') || '',
        ]
      : []),
    publicationUrl(r.pmid),
    query,
    time,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
