import type { Claim, Turn } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

export const verdictLabels = {
  support: 'Possible support',
  conflict: 'Potential conflict',
  unclear: 'Needs review',
}

export const statementLabels = {
  support: 'Possible support',
  conflict: 'Potential conflict',
  mixed: 'Conflicting assessments',
  partial: 'Partial support',
  unclear: 'Needs review',
  uncited: 'No inline citation',
  unchecked: 'Not checked',
}

export const checkLabels = {
  ...verdictLabels,
  missing: 'No matching source',
  web: 'Inspect the original page',
  alert: 'Publication alert',
  empty: 'Excerpt unavailable',
  manual: 'Check the full statement manually',
  unchecked: 'Outside the review sample',
}

export type Statement = {
  claim: string
  status: keyof typeof statementLabels
  guidance: string
  citations: { source: number; review?: number; result: keyof typeof checkLabels }[]
  omitted: number
}

export type ClaimAudit = { rows: Statement[]; omitted: number }

export function auditMarkdown(audit: ClaimAudit) {
  return [
    '### Claim review',
    'Provisional assessments of cited excerpts. Uncited statements are flagged by wording.',
    ...audit.rows.map((row) =>
      [
        statementLabels[row.status] + ' — ' + row.claim,
        row.guidance,
        ...row.citations.map((c) => '- [' + c.source + '] ' + checkLabels[c.result]),
        row.omitted ? '- Additional citations omitted · ' + row.omitted : '',
      ]
        .filter(Boolean)
        .join('\n'),
    ),
    audit.omitted ? 'Additional statements omitted · ' + audit.omitted : '',
  ]
    .filter(Boolean)
    .join('\n\n')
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

export function citationCsv(turn: Pick<Turn, 'sources' | 'review' | 'reviewer' | 'claimAudit'>) {
  function entry(claim: string, number?: number, row?: Claim, label?: string) {
    const source = number ? turn.sources[number - 1] : undefined
    return [
      number,
      source?.kind,
      source?.key,
      source?.title,
      source?.url,
      source?.doi,
      source ? alertText(source) : '',
      claim,
      label ?? (row && verdictLabels[row.verdict]),
      row?.quote,
      row?.candidateQuote,
      row?.quantityChecks?.join(' | '),
      row?.interpretationChecks?.join(' | '),
      row?.siteContext,
      turn.reviewer?.route,
      turn.reviewer?.provider,
      turn.reviewer?.model,
      turn.reviewer?.reasoning,
    ]
  }
  const audit = turn.claimAudit
  const rows = audit
    ? audit.rows.flatMap((item, index) => {
        const checks = item.citations.map((c) =>
          entry(
            item.claim,
            c.source,
            c.review === undefined ? undefined : turn.review[c.review],
            checkLabels[c.result],
          ),
        )
        if (!checks.length)
          checks.push(entry(item.claim, undefined, undefined, statementLabels[item.status]))
        return checks.map((check) => [
          ...check,
          index + 1,
          statementLabels[item.status],
          item.guidance,
          item.omitted,
          audit.omitted,
        ])
      })
    : turn.review.map((row) => entry(row.claim, row.source, row))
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
    ...(audit
      ? [
          'Statement',
          'Statement assessment',
          'Review guidance',
          'Omitted citations',
          'Omitted statements',
        ]
      : []),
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
