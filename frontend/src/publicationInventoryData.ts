import type { Bibliography, PublicationGroup, PublicationScreen, Turn } from './api'
import { decisionStatus } from './reviewTable.ts'
import { csvCell } from './csv.ts'
import { alertLabels } from './publications.ts'

export type ReviewSelection = {
  turn: string
  pmids: string[]
  question: string
  combined?: { review: string; pmid: string }[]
  assist: boolean
  template: 'general' | 'outcomes'
}
export type Decisions = Record<
  string,
  { review: string; decision: string; question: string; template?: ReviewSelection['template'] }
>

export function latestDecisions(parent: string, turns: Turn[]): Decisions {
  const decisions: Decisions = {}
  for (const t of turns) {
    const batch = t.plan.inventoryReview
    const choices = t.plan.screening?.choices
    if (batch?.turn !== parent || !choices) continue
    batch.pmids.forEach((pmid, index) => {
      const decision = choices[index + 1]
      if (decision && t.sources[index]?.key === 'PMID ' + pmid) {
        const row = t.plan.studyTable?.rows.find((r) => r.source === index + 1)
        const reusable =
          decision === 'Include' &&
          t.status === 'complete' &&
          t.plan.synthesisSaved &&
          row &&
          Object.keys(row.quotes).length > 0
        decisions[pmid] = {
          review: t.id,
          decision,
          question: t.question,
          ...(reusable ? { template: t.plan.studyTable?.template ?? 'general' } : {}),
        }
      }
    })
  }
  return decisions
}

export function reviewGroups(decisions: Decisions, template: ReviewSelection['template']) {
  const groups = new Map<string, { question: string; pmids: string[] }>()
  for (const [uid, item] of Object.entries(decisions)) {
    if (item.template !== template || item.decision !== 'Include') continue
    const group = groups.get(item.review) ?? { question: item.question, pmids: [] }
    group.pmids.push(uid)
    groups.set(item.review, group)
  }
  return groups
}

export type DecisionFilter = '' | 'Unreviewed' | 'Included' | 'Excluded' | 'Deferred'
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
  decisions: Decisions = {},
  filter: DecisionFilter = '',
) {
  const term = query.trim().toLowerCase()
  return data.rows.filter((r) => {
    if (r.excluded !== (subset === 'excluded')) return false
    if (filter) {
      if (!r.abstract || r.alerts.length || r.excluded) return false
      const saved = decisions[r.pmid]
      if ((saved ? decisionStatus(saved.decision) : 'Unreviewed') !== filter) return false
    }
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
  decisions?: Decisions,
  projects?: Map<string, string[]>,
) {
  const header = [
    'PMID',
    ...(projects?.size ? ['Core projects'] : []),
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
    ...(decisions && Object.keys(decisions).length
      ? ['Latest decision', 'Exclusion reason', 'Review question', 'Review ID']
      : []),
    'Source',
    'Query',
    'Retrieved UTC',
  ]
  const reviewed = decisions && Object.keys(decisions).length
  const rows = data.rows.map((r) => {
    const saved = decisions?.[r.pmid]
    return [
      r.pmid,
      ...(projects?.size ? [(projects.get(r.pmid) ?? []).join(' | ')] : []),
      r.year,
      r.title,
      r.journal,
      r.doi,
      r.abstract ? 'Yes' : 'No',
      r.excluded ? r.exclusion || 'Excluded by publication status' : 'Retained',
      r.alerts
        .map((a) => alertLabels[a.kind] + (a.pmid ? ' (PMID ' + a.pmid + ')' : ''))
        .join(' | '),
      ...(screen
        ? [
            screen.priority,
            screen.flag,
            r.triage ? groupLabels[r.triage.group] : 'Not screened',
            r.triage?.priority.join(' | ') || '',
            r.triage?.flag.join(' | ') || '',
          ]
        : []),
      ...(reviewed
        ? [
            saved ? decisionStatus(saved.decision) : '',
            saved && decisionStatus(saved.decision) === 'Excluded' ? saved.decision : '',
            saved?.question || '',
            saved?.review || '',
          ]
        : []),
      publicationUrl(r.pmid),
      query,
      time,
    ]
  })
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}
