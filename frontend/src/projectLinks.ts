import type { Turn, Search } from './api'
import { csvCell } from './csv.ts'
import type { GrantChoice } from './evidenceLinks'

export type LinkedCore = GrantChoice & {
  pmids?: string[]
  linked?: number
  checked?: number
  reported?: number
  time?: string
}
export type ProjectLink = { turn: string; pmids?: string[] } & (
  | { projects: LinkedCore[]; coreProject?: never; applicationId?: never }
  | (GrantChoice & { projects?: never })
)
export type PaperRequest = { pmids: string[]; question: string }
export const abstractLimit = 10

export function linkRows(searches: Search[]) {
  const rows = new Map<string, string[]>()
  for (const search of searches) {
    for (const id of new Set(search.linkedPmids ?? [])) {
      if (!rows.has(id)) rows.set(id, [])
      rows.get(id)!.push(search.query)
    }
  }
  return Array.from(rows, ([pmid, cores]) => ({ pmid, cores }))
}

// Round-robin in saved response order. Shared papers consume one slot.
export function initialPapers(searches: Search[]) {
  const ids = new Set<string>()
  const lists = searches.map((s) => s.linkedPmids ?? [])
  for (let i = 0; lists.some((list) => i < list.length); i++) {
    for (const list of lists) {
      if (list[i]) ids.add(list[i])
      if (ids.size === abstractLimit) return [...ids]
    }
  }
  return [...ids]
}

export function linksCsv(searches: Search[]) {
  const header = ['PMID', 'Core projects', 'Number of projects', 'PubMed URL']
  return (
    [
      header,
      ...linkRows(searches).map(({ pmid, cores }) => [
        pmid,
        cores.join(' | '),
        cores.length,
        'https://pubmed.ncbi.nlm.nih.gov/' + pmid + '/',
      ]),
    ]
      .map((row) => row.map(csvCell).join(','))
      .join('\r\n') + '\r\n'
  )
}

export function paperStatus(t: Turn, id: string) {
  const index = t.sources.findIndex((r) => r.key === 'PMID ' + id)
  if (index >= 0) return '[' + (index + 1) + ']'
  if (t.searches.some((s) => s.excludedPmids?.includes(id))) return 'Excluded'
  if (t.searches.some((s) => s.alertPmids?.includes(id))) return 'Publication alert'
  return 'No separate abstract retained'
}

export function projectMethods(t: Turn) {
  const link = t.plan.projectLink
  if (!link?.projects) return ''
  const methods = link.projects.map((p, i) => {
    const trace = link.pmids ? undefined : t.searches[i]
    const title = p.coreProject + ' · Application ' + p.applicationId
    const date = p.time ?? trace?.time
    if (!date) return title
    if (trace?.error) return title + ' · ' + trace.error
    return (
      title +
      ' · ' +
      date +
      ' · ' +
      (p.checked ?? trace?.checked) +
      ' of ' +
      (p.reported ?? trace?.count) +
      ' links checked · ' +
      (p.linked ?? trace?.kept) +
      ' distinct IDs' +
      (p.pmids
        ? ' · Selected ' +
          (p.pmids.map((id) => 'PMID ' + id + ' ' + paperStatus(t, id)).join(', ') || 'none')
        : '')
    )
  })
  return [
    '### NIH RePORTER publication links',
    ...methods,
    'Exact core projects across award years. Matching PubMed IDs count once across projects. A link does not establish which award funded a finding.',
    ...(link.pmids
      ? [
          t.sources.length +
            ' separate records retained from ' +
            link.pmids.length +
            ' selected IDs. Shared papers are not independent evidence.',
        ]
      : []),
  ].join('\n\n')
}
