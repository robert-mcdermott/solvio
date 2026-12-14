import type { Claim, Turn } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

export const verdictLabels = {
  support: 'Possible support',
  conflict: 'Potential conflict',
  unclear: 'Needs review',
}

export function hasReviewableClaims(turn: Turn) {
  if (!turn.reviewer || turn.plan.reviewOf || turn.status !== 'complete' || !turn.plan.policy)
    return false
  const table = turn.plan.studyTable
  return turn.review.some(({ source }) => {
    const record = turn.sources[source - 1]
    return (
      record?.excerpt &&
      record.kind !== 'Web search' &&
      !record.publicationAlerts?.length &&
      (!table || table.rows.some((row) => row.source === source && Object.keys(row.quotes).length))
    )
  })
}

export function previousVerdict(row: Claim, previous?: Claim) {
  if (
    !previous ||
    row.source !== previous.source ||
    row.claim !== previous.claim ||
    row.verdict === previous.verdict
  )
    return ''
  return verdictLabels[previous.verdict]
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

/** Only link prose citations. Bracketed indexes inside code belong to the program. */
export function linkCitations(answer: string) {
  let fence = ''
  return answer
    .split('\n')
    .map((line) => {
      const token = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1]
      if (fence) {
        if (token?.startsWith(fence) && line.trim() === token) fence = ''
        return line
      }
      if (token) {
        fence = token
        return line
      }
      return line.replace(/`+[^`\n]*`+|\[(\d{1,8})\](?!\()/g, (match, n) =>
        n ? '[' + n + '](#record-' + n + ')' : match,
      )
    })
    .join('\n')
}
