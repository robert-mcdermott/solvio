import type { Registry } from './api'
import { csvCell } from './csv.ts'

// A hint to prepare a review only. The server validates the filters and lab policy.
export function trialSiteRequest(question: string) {
  const text = question.trim().replace(/\s+/g, ' ')
  return (
    /^(?:please )?(?:(?:could|can) you )?(?:what|which|how many|list|show|find|get)\b/i.test(
      text,
    ) &&
    /\b(?:clinical )?(?:trials|studies)\b/i.test(text) &&
    /\b(?:recruiting|enrolling|open) (?:at|(?:clinical )?(?:trials|studies) at) \S/i.test(text) &&
    !/\b(?:outcomes?|eligibility|endpoints?|criteria|patients|participants|why|explain|write|translate)\b/i.test(
      text,
    )
  )
}

export const trialUrl = (id: string) => 'https://clinicaltrials.gov/study/' + id
export const statusText = (status: string) =>
  status.charAt(0) + status.slice(1).replaceAll('_', ' ').toLowerCase()

export function filterStudies(registry: Registry, status: string, query: string) {
  const term = query.trim().toLowerCase()
  return registry.rows.filter(
    (r) =>
      (!status || r.status === status) &&
      (!term ||
        [r.id, r.title, r.lead, r.match, r.start, r.phase].join(' ').toLowerCase().includes(term)),
  )
}

export function trialInventoryCsv(registry: Registry, query: string, time: string) {
  const header = [
    'NCT ID',
    'Title',
    'Overall study status',
    'Lead sponsor',
    'Role filter',
    'Matching organization or facility (site status)',
    'Study type',
    'Phase',
    'Start date',
    'Source',
    'Search',
    'Retrieved UTC',
  ]
  const rows = registry.rows.map((r) => [
    r.id,
    r.title,
    r.status,
    r.lead,
    registry.role,
    r.match,
    r.type,
    r.phase,
    r.start,
    trialUrl(r.id),
    query,
    time,
  ])
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
