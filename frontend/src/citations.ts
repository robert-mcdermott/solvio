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
  selection?: string
  claim: string
  status: keyof typeof statementLabels
  guidance: string
  citations: { source: number; review?: number; result: keyof typeof checkLabels; resultPassages?: string[] }[]
  omitted: number
}

export type RatioComparison = {
  endpoint: string
  measure: string
  summary: string
  limits: string
  items: { range?: string; level?: string; statement?: number; context?: string | null; source: number; point: string; low: string; high: string; text: string }[]
}

export type ClaimAudit = {
  ratioComparisons?: RatioComparison[]
  rows: Statement[]
  omitted: number
  recoveredEstimates?: { statement: number; source: number; text: string }[]
}

export function claimFocus(row: Statement) {
  if (row.status === 'mixed' || row.status === 'conflict')
    return 'Do the reports cover comparable populations, outcomes and follow-up periods? Look for evidence that supports or challenges the statement.'
  if (row.status === 'partial')
    return 'Which parts of this statement are supported by the primary studies, and which remain uncertain?'
  return 'What published evidence supports or challenges this statement? Identify the study population, measured outcomes and remaining gaps.'
}

export function repeatedSources(turn: Pick<Turn, 'plan' | 'sources'>) {
  const ref = turn.plan.claimRef
  if (!ref) return []
  return turn.sources.flatMap((source, index) =>
    ref.priorKeys.includes(source.key) ? [index + 1] : [],
  )
}

export function claimOrigin(turn: Turn, turns: Turn[]) {
  const ref = turn.plan.claimRef
  if (!ref) return ''
  const index = turns.findIndex((item) => item.id === ref.turn)
  const repeated = repeatedSources(turn)
  return [
    'Claim follow-up · Statement ' +
      ref.statement +
      (index >= 0 ? ' from answer ' + (index + 1) : '') +
      ' · ' +
      statementLabels[ref.status],
    repeated.length
      ? 'Also retrieved in the original search · ' + repeated.map((n) => '[' + n + ']').join(' ')
      : '',
  ]
    .filter(Boolean)
    .join('\n\n')
}

export function auditMarkdown(audit: ClaimAudit) {
  return [
    '### Claim review',
    'Provisional assessments of cited excerpts. Uncited statements are flagged by wording.',
    ...(audit.ratioComparisons ?? []).flatMap(({ measure, endpoint, summary, limits, items }) => [
      'Checked estimates · ' + measure + ' · ' + endpoint,
      summary + ' ' + limits,
      ...items.map(({ statement, source, point, low, high, range, text, level = '95' }) =>
        '- Statement ' + statement + ' [' + source + '] · ' + point + ' (' + level + '% CI ' + low + ' to ' + high + ')' +
        (range ? '\n  The reported interval covers ratios ' + range + '.' : '') + '\n  > ' + text,
      ),
    ]),
    ...(audit.recoveredEstimates ?? []).map(({ statement, source, text }) =>
      'Recovered study estimate · Statement ' + statement + ' [' + source + '] · Broader statement needs review.\n> ' + text,
    ),
    ...audit.rows.map((row) =>
      [
        statementLabels[row.status] + ' — ' + row.claim,
        row.guidance,
        ...row.citations.flatMap((c) => [
          '- [' + c.source + '] ' + checkLabels[c.result],
          ...(c.resultPassages ?? []).map((text) => '  > Result excerpt for review · ' + text),
        ]),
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
    row.relatedPassages?.length &&
      'Unverified text matches for manual review — ' + row.relatedPassages.join(' […] '),
    row.siteContext && 'Adjacent site context — ' + row.siteContext,
  ]
    .filter(Boolean)
    .join('\n')
}

export function citationCsv(turn: Pick<Turn, 'sources' | 'review' | 'reviewer' | 'claimAudit'>) {
  const hasMatches = turn.review.some((row) => row.relatedPassages?.length)
  const hasResults = turn.claimAudit?.rows.some((r) => r.citations.some((c) => c.resultPassages?.length))
  function entry(claim: string, number?: number, row?: Claim, label?: string, results?: string[]) {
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
      ...(hasResults ? [results?.join(' […] ')] : []),
      ...(hasMatches ? [row?.relatedPassages?.join(' […] ')] : []),
    ]
  }
  const audit = turn.claimAudit
  const estimates = audit?.recoveredEstimates
  const rows = audit
    ? audit.rows.flatMap((item, index) => {
        const checks = item.citations.map((c) =>
          entry(
            item.claim,
            c.source,
            c.review === undefined ? undefined : turn.review[c.review],
            checkLabels[c.result],
            c.resultPassages,
          ),
        )
        if (!checks.length)
          checks.push(entry(item.claim, undefined, undefined, statementLabels[item.status]))
        return checks.map((check) => [
          ...check,
          ...(estimates?.length ? [estimates.find((r) =>
            r.statement === index + 1 && r.source === check[0])?.text] : []),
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
    ...(hasResults ? ['Result excerpts for review'] : []),
    ...(hasMatches ? ['Unverified text matches for manual review'] : []),
    ...(estimates?.length ? ['Recovered study estimate · Broader statement needs review'] : []),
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

/**
 * Only link prose citations. Bracketed indexes inside code belong to the program.
 * With `numbered`, each link also says which citation of its source it is, counting every one in
 * the answer, linked or not, as the server does.
 */
export function linkCitations(answer: string, numbered = false) {
  let fence = ''
  const seen: Record<string, number> = {}
  const count = (text: string) => {
    if (numbered)
      for (const [, n] of text.matchAll(/\[(\d{1,8})\]/g)) seen[n] = (seen[n] ?? 0) + 1
  }
  return answer
    .split('\n')
    .map((line) => {
      const token = line.match(/^ {0,3}(`{3,}|~{3,})/)?.[1]
      if (fence) {
        if (token?.startsWith(fence) && line.trim() === token) fence = ''
        count(line)
        return line
      }
      if (token) {
        fence = token
        count(line)
        return line
      }
      return line.replace(/`+[^`\n]*`+|\[(\d{1,8})\](\()?/g, (match, n, target) => {
        count(match)
        return n && !target
          ? '[' + n + '](#record-' + n + (numbered ? '-' + seen[n] : '') + ')'
          : match
      })
    })
    .join('\n')
}
