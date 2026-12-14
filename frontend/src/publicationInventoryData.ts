import type { Bibliography } from './api'
import { csvCell } from './csv.ts'
import { alertLabels } from './publications.ts'

export type PublicationSubset = 'retained' | 'missing' | 'flagged' | 'excluded'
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
    if (subset === 'missing' && r.abstract) return false
    if (subset === 'flagged' && !r.alerts.length) return false
    return !term || [r.pmid, r.title, r.journal, r.doi].join(' ').toLowerCase().includes(term)
  })
}

export function auditCsv(data: Bibliography, query: string, time: string) {
  const header = [
    'PMID',
    'Publication year',
    'Title',
    'Journal',
    'DOI',
    'Abstract present',
    'Metadata screen',
    'Alerts',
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
    publicationUrl(r.pmid),
    query,
    time,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
