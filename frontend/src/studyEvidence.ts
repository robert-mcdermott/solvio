import type { Paper } from './api'
import { csvCell } from './csv.ts'
import { alertText } from './publications.ts'

import { reviewFields, type StudyTemplate, type ReviewField as Field } from './reviewTable.ts'

export function columns(rows: Study[]) {
  return [...new Map(rows.flatMap((row) => reviewFields(row.template)))]
}
export type Review = {
  status: 'verified' | 'missing' | 'conflict'
  passage: number | null
  note: string
  by: string
  at: string
}
export type ReviewPair =
  | { state: 'pending'; canSecond: boolean }
  | { state: 'agreed' | 'disputed' | 'resolved'; first: Review; second: Review }

export function decisions(pair?: ReviewPair) {
  return pair && pair.state !== 'pending' ? [pair.first, pair.second] : []
}

export type Study = {
  collaborative?: boolean
  pairs?: Partial<Record<Field, ReviewPair>>
  id: string
  template?: StudyTemplate
  version: number
  passages: string[]
  original: Partial<Record<Field, number | null>>
  reviews: Partial<Record<Field, Review>>
  origin: null | {
    record?: number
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
  const pair = row.pairs?.[key]
  if (pair?.state === 'pending' || pair?.state === 'disputed') {
    return {
      label: pair.state === 'pending' ? 'Awaiting second review' : 'Disagreement',
      passage: undefined,
      text: '',
      originalText: original ? row.passages[original - 1] : '',
    }
  }
  const passage = review ? review.passage : original
  const label =
    review?.status === 'conflict'
      ? 'Conflict'
      : review?.status === 'verified'
        ? 'Verified'
        : !row.passages.length
          ? 'No excerpt'
          : passage === null
            ? review || !row.origin?.record
              ? 'Not reported in excerpt'
              : 'No passage selected'
            : passage
              ? 'Proposed'
              : 'Unreviewed'
  return {
    label: pair ? (pair.state === 'agreed' ? 'Agreed' : 'Resolved') + ' · ' + label : label,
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
    'Review run started or extracted at',
    'Extraction version',
    'Skill',
    'Template',
    'Source record',
    'Paired review',
    ...['First', 'Second'].flatMap((who) =>
      ['reviewer', 'decision', 'passage', 'quote', 'note', 'time'].map(
        (field) => who + ' ' + field,
      ),
    ),
  ]
  const body = rows.flatMap((row) => {
    const { source } = papers.find((p) => p.id === row.id)!
    const m = row.origin
    return reviewFields(row.template).map(([key, name]) => {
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
        name,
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
        row.template ?? 'general',
        m?.record,
        row.pairs?.[key]?.state,
        ...[0, 1].flatMap((i) => {
          const item = decisions(row.pairs?.[key])[i]
          return [
            item?.by,
            item?.status,
            item?.passage,
            item?.passage ? row.passages[item.passage - 1] : '',
            item?.note,
            item?.at,
          ]
        }),
      ]
    })
  })
  return (
    [header, ...body]
      .map((line) => line.map((value) => csvCell(value ?? null)).join(','))
      .join('\r\n') + '\r\n'
  )
}
