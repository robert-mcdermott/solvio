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
