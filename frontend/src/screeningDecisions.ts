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

export type ScreeningOrigin = {
  id: string
  finalized: string
  total: number
  included: number
  resolved: number
  assisted: boolean
  pmids: string[]
}

export function screeningScope(origin: ScreeningOrigin) {
  const count = origin.pmids.length
  return [
    count +
      ' of ' +
      origin.included +
      ' final inclusions selected from ' +
      origin.total +
      ' screened.',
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
