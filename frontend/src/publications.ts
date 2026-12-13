import type { Source, Search } from './api'

export const alertLabels = {
  concern: 'Expression of concern',
  correction: 'Correction published',
  replacement: 'Corrected republication available',
  update: 'Update published',
  revised: 'Revised publication',
  identifier_conflict: 'Conflicting publication identifiers',
}

export type PublicationAlert = { kind: keyof typeof alertLabels; pmid?: string }

export function linkedPmid(alert: PublicationAlert) {
  return alert.pmid && /^[1-9][0-9]{0,10}$/.test(alert.pmid) ? alert.pmid : ''
}

export function alertText(source: Source) {
  return (source.publicationAlerts ?? [])
    .map((alert) => {
      const id = linkedPmid(alert)
      return alertLabels[alert.kind] + (id ? ' · PMID ' + id : '')
    })
    .join(' / ')
}

export function exclusionText(search: Search) {
  const count = (search.excludedPublications ?? 0) + (search.excludedMatches ?? 0)
  return count ? ' · ' + count + ' excluded by publication status' : ''
}
