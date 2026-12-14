import type { Breakdown } from './screeningCounts.ts'
import type { CohortLabel } from './cohortReviews.ts'
import type { ReviewTable } from './reviewTable'
import { csvCell } from './csv.ts'

type Vote = { name: string; choices: Record<string, string>; assisted?: boolean }
type Decision = { choice: string; reason: string }
export type Votes = {
  disputed: string[]
  final?: Record<string, string>
  resolution?: { name: string; created: string; decisions: Record<string, Decision> }
  first: Vote
  second: Vote
}

export function screeningCsv(
  item: Votes & { question: string; papers: { pmid: string; title: string }[] },
) {
  const { final, resolution } = item
  if (!final) throw new Error('Resolve the screening before exporting decisions.')
  const rows = [
    [
      'Question',
      'PMID',
      'Title',
      'First reviewer',
      'First vote',
      'AI suggestions shown',
      'Second reviewer',
      'Second vote',
      'Final decision',
      'Resolver',
      'Resolved at',
      'Rationale',
    ],
    ...item.papers.map(({ pmid, title }) => {
      const d = resolution?.decisions[pmid]
      return [
        item.question,
        pmid,
        title,
        item.first.name,
        item.first.choices[pmid],
        item.first.assisted ? 'Yes' : 'No',
        item.second.name,
        item.second.choices[pmid],
        final[pmid],
        d && resolution ? resolution.name : '',
        d && resolution ? resolution.created : '',
        d?.reason ?? 'Agreement',
      ]
    }),
  ]

  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}

type SingleScreening = {
  flow?: Breakdown
  cohortReviews?: CohortLabel[]
  cohortEvidence?: Record<string, string>
  id: string
  finalized: string
  total: number
  included: number
  resolved: number
  assisted: boolean
  pmids: string[]
}

export type ScreeningOrigin =
  | (SingleScreening & { rounds?: never })
  | (Omit<SingleScreening, 'id' | 'finalized'> & {
      rounds: SingleScreening[]
      records: number
      conflicts: number
      excluded: number
    })

export function screeningHistory(origin: ScreeningOrigin) {
  if (!origin.rounds) return ['Screening ' + origin.id + ' · Finalized ' + origin.finalized]
  return origin.rounds.map(
    (r, i) =>
      'Screening ' +
      (i + 1) +
      ' · ' +
      r.id +
      ' · Finalized ' +
      r.finalized +
      ' · ' +
      r.included +
      ' of ' +
      r.total +
      ' included · ' +
      (r.pmids.length ? 'Selected PMIDs ' + r.pmids.join(', ') : 'No selected papers'),
  )
}

export function screeningScope(origin: ScreeningOrigin, table?: ReviewTable) {
  const count = origin.pmids.length
  const coverage = table
    ? 'Passages selected for ' +
      table.rows.filter((row) => Object.keys(row.quotes).length).length +
      ' of ' +
      count +
      ' papers.'
    : ''
  if (origin.rounds)
    return [
      origin.records +
        ' entries across ' +
        origin.rounds.length +
        ' screenings yielded ' +
        origin.total +
        ' distinct PMIDs (' +
        (origin.records - origin.total) +
        ' repeated entries).',
      origin.excluded +
        ' excluded, ' +
        origin.conflicts +
        ' held out for conflicting decisions or text.',
      count + ' of ' + origin.included + ' eligible papers selected.',
      coverage,
      origin.resolved
        ? 'Disputed or deferred entries resolved across screenings: ' + origin.resolved + '.'
        : '',
      origin.assisted ? 'AI suggestions were shown in at least one screening.' : '',
      'Saved excerpts only. No new search or publication status check. Distinct publications can report overlapping cohorts.',
    ]
      .filter(Boolean)
      .join(' ')
  return [
    count +
      ' of ' +
      origin.included +
      ' final inclusions selected from ' +
      origin.total +
      ' screened.',
    coverage,
    origin.included > count
      ? origin.included - count + ' included but outside this synthesis.'
      : '',
    origin.resolved
      ? 'Decisions resolved by a reviewer for ' + origin.resolved + ' of ' + origin.total + '.'
      : 'Both reviewers agreed on all decisions.',
    origin.assisted ? 'The first reviewer saw AI suggestions.' : '',
    'Saved PubMed excerpts only. No new search or publication status check.',
  ]
    .filter(Boolean)
    .join(' ')
}
