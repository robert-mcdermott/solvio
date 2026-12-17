import { alertText } from './publications.ts'
import { csvCell } from './csv.ts'
import type { Search, Source, Turn } from './api'

const publications = new Set(['PubMed', 'PubMed Central', 'OpenAlex', 'Semantic Scholar'])
const yearPattern = /^(?:1\d|20)\d{2}$/

export type YearFilter = number | null | 'all'

function publicationYear(source: Source) {
  // Explicitly missing dates stay missing. Only pre-timeline records use display metadata.
  if (source.publicationYear !== undefined) {
    const year = source.publicationYear
    return typeof year === 'number' && yearPattern.test(String(year)) ? year : null
  }
  const fields = (source.detail ?? '').split(' · ')
  const candidate = source.kind === 'PubMed' ? fields.at(-1) : fields[0]
  return candidate && yearPattern.test(candidate) ? Number(candidate) : null
}

function pmid(source: Source) {
  return source.pmid ?? source.key.match(/^PMID ([1-9][0-9]{0,10})$/)?.[1] ?? ''
}

function identifiers(source: Source) {
  const doi = source.doi
    ?.trim()
    .toLowerCase()
    .replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/, '')
  const ids = ['key:' + source.key]
  if (source.publicationAlerts?.some((a) => a.kind === 'identifier_conflict')) return ids
  if (pmid(source)) ids.push('pmid:' + pmid(source))
  if (doi && /^10\.\d{4,9}\/\S+$/.test(doi) && !doi.endsWith('…')) ids.push('doi:' + doi)
  return ids
}

type Entry = { number: number; source: Source; year: number | null }

export function timelineData(turn: Pick<Turn, 'sources' | 'searches'>) {
  const searches = turn.searches.filter((s) => publications.has(s.kind))
  const entries = turn.sources.flatMap((source, index) =>
    publications.has(source.kind)
      ? [{ source, number: index + 1, year: publicationYear(source) }]
      : [],
  )
  // Keep original citation numbers. A PMC excerpt can bridge a PMID and a DOI.
  const groups: Entry[][] = []
  const seen = new Map<string, Entry[]>()
  for (const entry of entries) {
    const ids = identifiers(entry.source)
    const matches = new Set(ids.map((id) => seen.get(id)).filter((group) => group !== undefined))
    const group = [...matches][0] ?? []
    if (!matches.size) groups.push(group)
    for (const other of matches) {
      if (other === group) continue
      groups.splice(groups.indexOf(other), 1)
      group.push(...other)
      for (const item of other) for (const id of identifiers(item.source)) seen.set(id, group)
    }
    group.push(entry)
    for (const id of ids) seen.set(id, group)
  }

  const counts = new Map<number | null, number>()
  const rows = groups
    .map((group) => {
      group.sort((a, b) => a.number - b.number)
      const [first, ...also] = group
      counts.set(first.year, (counts.get(first.year) ?? 0) + 1)
      const attempts = searches.flatMap((search, i) =>
        group.some((item) => search.citations?.includes(item.number)) ? [i + 1] : [],
      )
      return { ...first, also, attempts }
    })
    .sort((a, b) => (a.year ?? Infinity) - (b.year ?? Infinity) || a.number - b.number)
  const years = [...counts].sort(([a], [b]) => (a ?? Infinity) - (b ?? Infinity))
  return {
    rows,
    years,
    searches,
    missing: counts.get(null) ?? 0,
    excluded: turn.sources.length - entries.length,
    repeats: searches.reduce((n, s) => n + (s.duplicates ?? 0), 0),
    merged: entries.length - rows.length,
  }
}

export type TimelineData = ReturnType<typeof timelineData>
export type Publication = TimelineData['rows'][number]

export function selectedRows(data: TimelineData, filter: YearFilter) {
  return data.rows.filter((row) => filter === 'all' || row.year === filter)
}

function searchMetadata(s: Search, index: number) {
  return {
    attempt: index + 1,
    kind: s.kind,
    service: s.service,
    focus: s.focus,
    query: s.query,
    retrieved: s.time,
    limit: s.limit,
    hits: s.count,
    error: s.error,
    excludedByStatus: (s.excludedPublications ?? 0) + (s.excludedMatches ?? 0),
  }
}

export function timelineCsv(data: TimelineData, filter: YearFilter) {
  return recordsCsv(data, selectedRows(data, filter), filter ?? 'unknown')
}

export function comparisonCsv(data: TimelineData, selection: Publication[]) {
  return recordsCsv(data, selection, 'comparison')
}

function recordsCsv(
  data: TimelineData,
  selection: Publication[],
  scope: number | 'all' | 'unknown' | 'comparison',
) {
  const metadata = JSON.stringify(data.searches.map(searchMetadata))
  const header = [
    'record',
    'publication_year',
    'year_source',
    'title',
    'source',
    'identifier',
    'pmid',
    'doi',
    'url',
    'also_record_numbers',
    'matched_attempts',
    'year_filter',
    'total_publications',
    'missing_years',
    'non_publication_records',
    'repeats_removed_during_search',
    'additional_records_merged',
    'search_attempts_json',
    'publication_alerts',
    ...(scope === 'comparison' ? ['authors', 'record_type', 'details', 'saved_excerpt'] : []),
  ]
  const rows = selection.map(({ source, year, number, also, attempts }) => [
    number,
    year ?? '',
    year === null
      ? 'unknown'
      : source.publicationYear === undefined
        ? 'legacy metadata'
        : 'provider',
    source.title,
    source.kind,
    source.key,
    pmid(source),
    source.doi,
    source.url,
    also.map((r) => r.number).join(' '),
    attempts.join(' '),
    scope === 'comparison' ? 'all' : scope,
    data.rows.length,
    data.missing,
    data.excluded,
    data.repeats,
    data.merged,
    metadata,
    publicationAlerts({ source, also }),
    ...(scope === 'comparison' ? [source.authors, source.type, source.detail, source.excerpt] : []),
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function publicationAlerts(row: Pick<Publication, 'source' | 'also'>) {
  return [
    ...new Set([row.source, ...row.also.map((item) => item.source)].map(alertText).filter(Boolean)),
  ].join(' / ')
}
