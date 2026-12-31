import type { Source, Search } from './api'

export const alertLabels = {
  retracted: 'Retracted',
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

export function sourceLabel(source: Source) {
  if (source.kind === 'Web search') return 'Web'
  if (source.kind === 'ClinicalTrials.gov') return 'Trial registry'
  if (source.kind === 'PubMed Central') return 'PMC'
  if (source.kind === 'File') return 'Your PDF'
  return source.kind
}

export function referenceLine(source: Source, index: number) {
  const origin =
    source.kind === 'Web search'
      ? 'Unverified web snippet · ' + source.service + ' · ' + source.detail
      : sourceLabel(source)
  return (
    '[' + (index + 1) + '] ' + origin + ' · ' + source.title + ' · ' + (source.url || source.key)
  )
}

export function searchCoverage(searches: Search[], retained: number) {
  const last = searches.at(-1)
  if (
    !last ||
    last.count === null ||
    searches.slice(0, -1).some((s) => s.count !== 0 || s.kind !== last.kind || s.focus)
  )
    return null
  if (last.bibliography)
    return last.bibliography.countOnly
      ? last.count.toLocaleString() + ' matches · count only'
      : last.kept.toLocaleString() + ' retained · ' + last.count.toLocaleString() + ' PMIDs checked'
  if (last.registry)
    return (
      last.kept.toLocaleString() +
      ' retained · ' +
      last.count.toLocaleString() +
      ' registry matches checked'
    )
  if (last.portfolio) return last.kept.toLocaleString() + ' award records · exact recipient'
  if (last.kind === 'NIH RePORTER')
    return retained + ' of ' + last.count.toLocaleString() + ' topic matches'
  if (last.kind === 'PubMed' || last.kind === 'ClinicalTrials.gov')
    return retained + ' retained from ' + last.count.toLocaleString() + ' query matches'
  return null
}

// Use the exact executed query, including any date and affiliation filters.
// Linked-ID searches and label-only traces aren't PubMed queries.
export function fullPubMedSearch(searches: Search[]) {
  const records = searches.filter(
    (s) =>
      s.kind === 'PubMed' &&
      s.service === 'NCBI' &&
      !s.focus &&
      s.count !== null &&
      s.count > 0 &&
      !s.error &&
      (s.query.includes('hasabstract') || (s.bibliography && s.query.includes('['))),
  )
  if (records.length !== 1) return
  const { query, count, kept } = records[0]
  return {
    href: 'https://pubmed.ncbi.nlm.nih.gov/?term=' + encodeURIComponent(query),
    count: count!,
    kept,
  }
}
