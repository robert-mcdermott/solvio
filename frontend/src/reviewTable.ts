import type { Source } from './api'
import { fieldKeys, fields, type Field } from './studyEvidence.ts'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

type StudyRow = {
  source: number
  fields: Record<Field, number | null>
  quotes: Record<string, string>
}
export type ReviewTable = {
  version: number
  rows: StudyRow[]
  skipped: { source: number; reason: string }[]
}

export function passage(row: StudyRow, key: Field) {
  const ref = row.fields[key]
  return ref ? row.quotes[String(ref)] : undefined
}

export function studyMarkdown(table?: ReviewTable) {
  if (!table) return ''
  const lines = [
    '### Study review · v' + table.version,
    'Proposed passages from a sample of retrieved abstracts. Check each selection against its source.',
  ]
  for (const row of table.rows) {
    lines.push('#### Record [' + row.source + ']')
    for (const key of fieldKeys) {
      const text = passage(row, key)
      lines.push(
        '- ' +
          fields[key] +
          ' — ' +
          (text ? '§' + row.fields[key] + ' ' + text : 'No passage selected'),
      )
    }
  }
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
  for (const row of table.rows) {
    for (const key of fieldKeys) {
      const text = passage(row, key)
      lines.push([
        ...identity(row.source),
        text ? 'Proposed' : 'No passage selected',
        fields[key],
        row.fields[key],
        text ?? '',
      ])
    }
  }
  for (const item of table.skipped)
    lines.push([...identity(item.source), item.reason, '', null, ''])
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
