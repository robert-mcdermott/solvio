import type { Paper } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

export const fields = {
  design: 'Study design',
  population: 'Population',
  size: 'Sample size',
  methods: 'Methods',
  outcomes: 'Outcomes',
  limitations: 'Limitations',
}
export type Field = keyof typeof fields
export const fieldKeys = Object.keys(fields) as Field[]
export type Review = {
  status: 'verified' | 'missing' | 'conflict'
  passage: number | null
  note: string
  by: string
  at: string
}
export type Study = {
  id: string
  version: number
  passages: string[]
  original: Partial<Record<Field, number | null>>
  reviews: Partial<Record<Field, Review>>
  origin: null | {
    provider: string
    model: string
    route: string
    reasoning: string
    at: string
    version: number
  }
}

export function cell(row: Study, key: Field) {
  const review = row.reviews[key]
  const original = row.original[key]
  const passage = review ? review.passage : original
  const label =
    review?.status === 'conflict'
      ? 'Conflict'
      : review?.status === 'verified'
        ? 'Verified'
        : !row.passages.length
          ? 'No excerpt'
          : passage === null
            ? 'Not reported in excerpt'
            : passage
              ? 'Proposed'
              : 'Unreviewed'
  return {
    label,
    passage,
    text: passage ? row.passages[passage - 1] : '',
    originalText: original ? row.passages[original - 1] : '',
  }
}

export function evidenceCsv(papers: Paper[], rows: Study[], skill = '') {
  const header = [
    'Paper ID',
    'Title',
    'Source',
    'Record key',
    'Year',
    'Authors',
    'PMID',
    'URL',
    'DOI',
    'Publication alerts',
    'Revision',
    'Field',
    'Status',
    'Passage',
    'Quote',
    'Original passage',
    'Original quote',
    'Review status',
    'Reviewer note',
    'Reviewer',
    'Reviewed at',
    'Provider',
    'Model',
    'Route',
    'Reasoning',
    'Extracted at',
    'Extraction version',
    'Skill',
  ]
  const body = rows.flatMap((row) => {
    const { source } = papers.find((p) => p.id === row.id)!
    const m = row.origin
    return fieldKeys.map((key) => {
      const { label, passage, text, originalText } = cell(row, key)
      const r = row.reviews[key]
      return [
        row.id,
        source.title,
        source.kind,
        source.key,
        source.publicationYear,
        source.authors,
        source.pmid,
        source.url,
        source.doi,
        alertText(source),
        row.version,
        fields[key],
        label,
        passage,
        text,
        row.original[key],
        originalText,
        r?.status,
        r?.note,
        r?.by,
        r?.at,
        m?.provider,
        m?.model,
        m?.route,
        m?.reasoning,
        m?.at,
        m?.version,
        skill,
      ]
    })
  })
  return (
    [header, ...body]
      .map((line) => line.map((value) => csvCell(value ?? null)).join(','))
      .join('\r\n') + '\r\n'
  )
}
