import type { Claim, Turn } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

export const verdictLabels = {
  support: 'Possible support',
  conflict: 'Potential conflict',
  unclear: 'Needs review',
}

export function reviewQuestions(row: Claim) {
  return [...(row.quantityChecks ?? []), ...(row.interpretationChecks ?? [])]
}

export function claimMarkdown(row: Claim) {
  return [
    row.claim +
      ' — [' +
      row.source +
      '] ' +
      verdictLabels[row.verdict] +
      ' (requires human review)',
    row.quote,
    ...reviewQuestions(row).map((note) => '- ' + note),
    row.candidateQuote && 'Passage to check — ' + row.candidateQuote,
    row.siteContext && 'Adjacent site context — ' + row.siteContext,
  ]
    .filter(Boolean)
    .join('\n')
}

export function citationCsv(turn: Pick<Turn, 'sources' | 'review' | 'reviewer'>) {
  const rows = turn.review.map((row) => {
    const source = turn.sources[row.source - 1]
    return [
      row.source,
      source?.kind,
      source?.key,
      source?.title,
      source?.url,
      source?.doi,
      source ? alertText(source) : '',
      row.claim,
      verdictLabels[row.verdict],
      row.quote,
      row.candidateQuote,
      row.quantityChecks?.join(' | '),
      row.interpretationChecks?.join(' | '),
      row.siteContext,
      turn.reviewer?.route,
      turn.reviewer?.provider,
      turn.reviewer?.model,
      turn.reviewer?.reasoning,
    ]
  })
  const header = [
    'Record',
    'Source',
    'Identifier',
    'Title',
    'URL',
    'DOI',
    'Publication alerts',
    'Claim',
    'Provisional assessment',
    'Matched quotation',
    'Passage to check',
    'Quantitative checks',
    'Interpretation checks',
    'Adjacent site context',
    'Reviewer route',
    'Reviewer provider',
    'Reviewer model',
    'Reviewer reasoning',
  ]
  return (
    [header, ...rows]
      .map((row) => row.map((value) => csvCell(value ?? null)).join(','))
      .join('\r\n') + '\r\n'
  )
}
