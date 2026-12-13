import type { Source } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

export type StudyTemplate = 'general' | 'outcomes'
const fields = {
  design: 'Study design',
  population: 'Population',
  size: 'Sample size',
  methods: 'Methods',
  outcomes: 'Outcomes',
  limitations: 'Limitations',
}
export const outcomeLabels = {
  population: 'Population',
  instrument: 'Instrument',
  window: 'Assessment window',
  enrolled: 'Enrolled',
  analyzed: 'Analyzed',
  missing: 'Missing data',
  planned: 'Planned endpoint',
  outcomes: 'Observed result',
}
export type OutcomeField = keyof typeof outcomeLabels
export type ReviewField = keyof typeof fields | OutcomeField
export const outcomeQuestions: Record<OutcomeField, string> = {
  population: 'Who was studied, and how did eligibility differ?',
  instrument: 'Which instrument or scale measured the outcome?',
  window: 'When was the assessment relative to baseline or treatment?',
  enrolled: 'How many people enrolled or were randomized?',
  analyzed: 'How many people contributed to the result at this time point?',
  missing: 'How did the analysis handle missing observations?',
  planned: 'Which endpoint did the authors explicitly plan to measure?',
  outcomes: 'Which results did the authors actually observe?',
}

export function reviewFields(template: StudyTemplate = 'general') {
  return Object.entries(template === 'outcomes' ? outcomeLabels : fields) as [ReviewField, string][]
}

export type MethodCheck = {
  code: string
  question: string
  fields: OutcomeField[]
}

type StudyRow = {
  checks?: MethodCheck[]
  source: number
  fields: Partial<Record<ReviewField, number | null>>
  quotes: Record<string, string>
}
export type ReviewTable = {
  template?: StudyTemplate
  version: number
  rows: StudyRow[]
  skipped: { source: number; reason: string }[]
}

export function passage(row: StudyRow, key: ReviewField) {
  const ref = row.fields[key]
  return ref ? row.quotes[String(ref)] : undefined
}

export function fieldCoverage(table: ReviewTable) {
  return reviewFields(table.template).map(([key, label]) => ({
    key,
    label,
    count: table.rows.filter((row) => !!passage(row, key)).length,
  }))
}

export function methodQuestions(table: ReviewTable) {
  if (table.template !== 'outcomes' || table.version !== 2) return []
  return table.rows.flatMap((row) => (row.checks ?? []).map((check) => ({ row, check })))
}

function reference(row: StudyRow, key: OutcomeField) {
  return outcomeLabels[key] + ' ' + (passage(row, key) ? '§' + row.fields[key] : '(no selection)')
}

function checkText(row: StudyRow, check: MethodCheck) {
  return check.fields.map((key) => reference(row, key)).join(' · ') + ' — ' + check.question
}

export function studyMarkdown(table?: ReviewTable) {
  if (!table) return ''
  const lines = [
    '### Study review · ' +
      (table.template === 'outcomes' ? 'Outcomes & follow-up · ' : '') +
      'v' +
      table.version,
    'Proposed passages from a sample of retrieved abstracts. Check each selection against its source.',
  ]
  for (const row of table.rows) {
    lines.push('#### Record [' + row.source + ']')
    for (const [key, label] of reviewFields(table.template)) {
      const text = passage(row, key)
      lines.push(
        '- ' + label + ' — ' + (text ? '§' + row.fields[key] + ' ' + text : 'No passage selected'),
      )
    }
  }
  const checks = methodQuestions(table)
  if (checks.length)
    lines.push(
      '#### Methods checks',
      'Rule-based questions for manual review. A missing selection does not establish absence in the paper.',
      ...checks.map(({ row, check }) => '- [' + row.source + '] ' + checkText(row, check)),
    )
  if (table.skipped.length)
    lines.push(
      '#### Outside the sample',
      ...table.skipped.map((r) => '- [' + r.source + '] ' + r.reason),
    )
  return lines.join('\n')
}

export function reviewCsv(table: ReviewTable, sources: Source[]) {
  const lines: (string | number | null)[][] = [
    [
      'Review version',
      'Record',
      'Source key',
      'Title',
      'URL',
      'DOI',
      'Publication alerts',
      'Status',
      'Field',
      'Passage',
      'Quote',
    ],
  ]
  const identity = (n: number) => {
    const s = sources[n - 1]
    return [table.version, n, s.key, s.title, s.url, s.doi, alertText(s)]
  }
  const outcomes = table.template === 'outcomes'
  const includeChecks = outcomes && table.version === 2
  if (outcomes) lines[0].push('Template')
  if (includeChecks) lines[0].push('Methods questions for review')
  for (const row of table.rows) {
    for (const [key, label] of reviewFields(table.template)) {
      const text = passage(row, key)
      lines.push([
        ...identity(row.source),
        text ? 'Proposed' : 'No passage selected',
        label,
        row.fields[key] ?? null,
        text ?? '',
        ...(outcomes ? ['Outcomes & follow-up'] : []),
        ...(includeChecks
          ? [
              (row.checks ?? [])
                .filter((check) => check.fields.includes(key as OutcomeField))
                .map((check) => checkText(row, check))
                .join(' | '),
            ]
          : []),
      ])
    }
  }
  for (const item of table.skipped)
    lines.push([
      ...identity(item.source),
      item.reason,
      '',
      null,
      '',
      ...(outcomes ? ['Outcomes & follow-up'] : []),
      ...(includeChecks ? [''] : []),
    ])
  return lines.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export type Screening = {
  eligible: number[]
  blocked: Record<string, string>
  limit: number
  exclusions: string[]
  criteria?: string
  choices?: Record<string, string>
}

export function screeningProgress(screen: Screening, choices: Record<string, string>) {
  const included = screen.eligible.filter((n) => choices[n] === 'Include').length
  const remaining = screen.eligible.filter((n) => !choices[n]).length
  return { included, remaining, ready: remaining === 0 && included <= screen.limit }
}

function decisions(screen: Screening) {
  return [...screen.eligible, ...Object.keys(screen.blocked).map(Number)]
    .sort((a, b) => a - b)
    .map((n) => {
      const reason = screen.blocked[n] || screen.choices?.[n]
      const status = screen.blocked[n]
        ? 'Ineligible'
        : reason === 'Include'
          ? 'Included'
          : 'Excluded'
      return { n, status, reason: reason === 'Include' ? '' : reason || '' }
    })
}

export function screeningCsv(screen: Screening, sources: Source[]) {
  const lines = [
    ['Record', 'Source key', 'Title', 'URL', 'Decision', 'Reason', 'Criteria'],
    ...decisions(screen).map(({ n, status, reason }) => {
      const s = sources[n - 1]
      return [n, s.key, s.title, s.url, status, reason, screen.criteria || '']
    }),
  ]
  return lines.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function screeningMarkdown(screen?: Screening) {
  if (!screen?.choices) return ''
  return [
    '### Study screening',
    screen.criteria && 'Criteria — ' + screen.criteria,
    ...decisions(screen).map(
      ({ n, status, reason }) => '- [' + n + '] ' + status + (reason ? ' · ' + reason : ''),
    ),
  ]
    .filter(Boolean)
    .join('\n')
}
