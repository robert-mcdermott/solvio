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
export const pairLabels = {
  opposite: 'Opposite directions',
  context: 'Check comparability',
  overlap: 'Possible overlap',
  different: 'Different wording',
  unclear: 'Manual review',
  same: 'Same direction',
}

type StudyPair = {
  left: number
  right: number
  signal: keyof typeof pairLabels
  reason: string
  outcome?: string
  directions?: ('up' | 'down')[]
}
export type ReviewTable = {
  comparison?: {
    version: number
    pairs: StudyPair[]
    groups?: { signal: string; records: number[] }[]
  }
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

export function studyPairs(table: ReviewTable) {
  if (!table.comparison || ![1, 2, 3].includes(table.comparison.version)) return []
  const rows = new Map(table.rows.map((row) => [row.source, row]))
  return table.comparison.pairs.flatMap((pair) => {
    const a = rows.get(pair.left),
      b = rows.get(pair.right)
    if (!a || !b || a === b) return []
    const references = [a, b]
      .map(
        (row) =>
          '[' +
          row.source +
          ']' +
          (row.fields.outcomes ? ' §' + row.fields.outcomes : ' (no selection)'),
      )
      .join(' and ')
    const label = pairLabels[pair.signal]
    return [{ pair, rows: [a, b], label, text: references + ' · ' + label + ' — ' + pair.reason }]
  })
}

export function pairCsv(table: ReviewTable, sources: Source[]) {
  const headers = [
    'Record',
    'Identifier',
    'Title',
    'URL',
    'DOI',
    'Passage',
    'Selected result',
    'Reported direction',
  ]
  const lines: (string | number | null)[][] = [
    [
      'Comparison version',
      'Review signal',
      'Review question',
      ...headers.map((x) => 'A ' + x),
      ...headers.map((x) => 'B ' + x),
    ],
  ]
  for (const { pair, rows, label } of studyPairs(table)) {
    lines.push([
      table.comparison!.version,
      label,
      pair.reason,
      ...rows.flatMap((row, i) => {
        const source = sources[row.source - 1]
        return [
          row.source,
          source.key,
          source.title,
          source.url,
          source.doi,
          row.fields.outcomes ?? null,
          passage(row, 'outcomes') ?? '',
          pair.directions?.[i] ?? '',
        ]
      }),
    ])
  }
  return lines.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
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
  const pairs = studyPairs(table)
  if (pairs.length)
    lines.push(
      '#### Cross-study checks',
      'Provisional comparisons of selected passages. Check the full reports before concluding that studies conflict.',
      ...pairs.map((item) => '- ' + item.text),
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

export type Suggestions = Record<string, { label: string; quote?: string }>

export function suggestionLabel(label: string) {
  return label === 'Include' || label === 'Unclear' ? label : 'Exclude · ' + label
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

export function decisionStatus(choice: string) {
  return choice === 'Include' ? 'Included' : choice === 'Defer' ? 'Deferred' : 'Excluded'
}
export function decisionLabelForPaper(choice: string) {
  return decisionStatus(choice) === 'Excluded' ? 'Excluded · ' + choice : decisionStatus(choice)
}

function decisions(screen: Screening) {
  return [...screen.eligible, ...Object.keys(screen.blocked).map(Number)]
    .sort((a, b) => a - b)
    .map((n) => {
      const reason = screen.blocked[n] || screen.choices?.[n]
      const status = screen.blocked[n] ? 'Ineligible' : decisionStatus(reason || '')
      return {
        n,
        status,
        reason: status === 'Excluded' || status === 'Ineligible' ? reason || '' : '',
      }
    })
}

export function screeningCsv(screen: Screening, sources: Source[], suggestions?: Suggestions) {
  const lines = [
    [
      'Record',
      'Source key',
      'Title',
      'URL',
      'Decision',
      'Reason',
      'Criteria',
      ...(suggestions ? ['AI suggestion', 'Supporting passage'] : []),
    ],
    ...decisions(screen).map(({ n, status, reason }) => {
      const s = sources[n - 1]
      return [
        n,
        s.key,
        s.title,
        s.url,
        status,
        reason,
        screen.criteria || '',
        ...(suggestions
          ? [
              suggestions[n] ? suggestionLabel(suggestions[n].label) : '',
              suggestions[n]?.quote ?? '',
            ]
          : []),
      ]
    }),
  ]
  return lines.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export function screeningMarkdown(screen?: Screening, suggestions?: Suggestions) {
  if (!screen?.choices) return ''
  return [
    '### Study screening',
    screen.criteria && 'Criteria — ' + screen.criteria,
    ...decisions(screen).map(
      ({ n, status, reason }) =>
        '- [' +
        n +
        '] ' +
        status +
        (reason ? ' · ' + reason : '') +
        (suggestions?.[n] ? ' · AI suggested ' + suggestionLabel(suggestions[n].label) : ''),
    ),
  ]
    .filter(Boolean)
    .join('\n')
}
