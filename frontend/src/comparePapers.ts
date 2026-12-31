import type { Source, Turn } from './api'
import { csvCell } from './csv.ts'
import { counted, paperReason, shortLabel, type PaperNote, type ReadPaper } from './wholePapers.ts'

// A question that is asked of every paper. The model or the researcher wrote it.
export type TableField = { id: string; name: string; ask: string; by: 'model' | 'you' }
export type TableCell = { value?: string; notes?: number[]; state?: 'absent' | 'unchecked' }
export type Comparison = {
  version: number
  question: string
  fields: TableField[]
  // By source and field.
  cells: Record<string, Record<string, TableCell>>
  // Cells such as 3:f2 that a person compared with the paper, and when.
  checked: Record<string, string>
}
/** A paper that can go into a table. */
export type Choice = {
  key: string
  pick: { turn: string; source: number } | { saved: string } | { version: string }
  title: string
  detail: string
  group: string
}

const kinds = ['PubMed', 'PubMed Central', 'OpenAlex', 'Semantic Scholar', 'File']
const open = (paper: ReadPaper) => ['waiting', 'getting', 'reading'].includes(paper.state)

export const isPaper = (source: Pick<Source, 'kind'>) => kinds.includes(source.kind)

/** Tells whether two records are the same paper. */
export const paperKey = (s: Pick<Source, 'key' | 'doi' | 'title'>) =>
  (s.doi || s.key || s.title).toLowerCase()

/** The papers of finished answers, those of the first one first. */
export function choices(turns: Pick<Turn, 'id' | 'status' | 'sources' | 'plan'>[], first?: string): Choice[] {
  const seen = new Set<string>()
  const ordered = [...turns.filter((t) => t.id === first), ...turns.filter((t) => t.id !== first).reverse()]
  return ordered
    .filter((t) => t.status === 'complete')
    .flatMap((t) =>
      t.sources.flatMap((s, i) => {
        const version = s.kind === 'File' ? t.plan.pdfs?.find((p) => p.source === i + 1)?.version : undefined
        // A follow-up about a table lists its PDFs too, but only the table can still open them.
        if (!isPaper(s) || (s.kind === 'File' && !version)) return []
        const key = s.doi ? paperKey(s) : (version ?? paperKey(s))
        if (seen.has(key)) return []
        seen.add(key)
        return {
          key,
          pick: { turn: t.id, source: i + 1 },
          title: s.title,
          detail: [s.authors.split(/,\s*/)[0], s.publicationYear].filter(Boolean).join(', '),
          group: t.id === first ? 'Papers of this answer' : 'Other papers in this chat',
        }
      }),
    )
}

export const cellOf = (table: Comparison, source: number, field: string): TableCell | undefined =>
  table.cells[source]?.[field]

export function notesOf(paper: ReadPaper, cell?: TableCell): PaperNote[] {
  return (cell?.notes ?? []).flatMap((id) => paper.notes?.find((n) => n.id === id) ?? [])
}

/** Why a cell has no value. */
export function emptyText(paper: ReadPaper, cell: TableCell | undefined, running: boolean) {
  if (paper.state === 'out') return paper.version ? 'The PDF can’t be read' : 'No text or abstract'
  if (!cell) return running ? '' : 'Not read yet'
  if (cell.state === 'unchecked') return 'Couldn’t be matched with the paper'
  if (paper.state === 'abstract') return 'Only the abstract was read'
  if (paper.state === 'part') return 'Not in the parts that were read'
  return paper.blank?.length ? 'Not found. Some pages have no readable text' : 'Not in the paper'
}

/** Where the passages of a cell are, such as “Results, Table 2”. */
export function places(notes: PaperNote[]) {
  return [...new Set(notes.map((n) => shortLabel(n.label)))].join(', ')
}

export function paperLabel(paper: ReadPaper, running: boolean) {
  if (open(paper)) {
    if (!running) return 'Not read yet'
    return paper.state === 'waiting' ? 'Waiting' : paper.state === 'getting' ? 'Getting the text' : 'Reading'
  }
  if (paper.state === 'whole') return paper.version ? 'Your PDF' : 'Read whole'
  if (paper.state === 'part') return paper.version ? 'Your PDF, in part' : 'Read in part'
  const why = paperReason(paper)
  return (paper.state === 'out' ? 'Left out' : 'Only the abstract') + (why ? ' · ' + why : '')
}

/** The papers that still have an empty column, without those that can't be read at all. */
export function unread(turn: Pick<Turn, 'plan'>) {
  const table = turn.plan.comparison
  if (!table) return []
  return (turn.plan.reading?.papers ?? []).filter(
    (p) => p.state !== 'out' && table.fields.some((f) => !cellOf(table, p.source, f.id)),
  )
}

/** Papers whose text may be there now. */
export const retriable = (turn: Pick<Turn, 'plan'>) =>
  (turn.plan.reading?.papers ?? []).filter((p) => p.state === 'abstract' && p.why === 'failed')

export function tally(turn: Pick<Turn, 'plan'>) {
  const table = turn.plan.comparison
  let values = 0
  // Values whose table row was hard to tell apart in a PDF.
  let unsure = 0
  for (const [source, row] of Object.entries(table?.cells ?? {})) {
    const paper = turn.plan.reading?.papers.find((p) => String(p.source) === source)
    for (const cell of Object.values(row)) {
      if (!cell.value) continue
      values++
      if (paper && notesOf(paper, cell).some((n) => n.check)) unsure++
    }
  }
  return { values, unsure, checked: Object.keys(table?.checked ?? {}).length }
}

export function tallyLine(turn: Pick<Turn, 'plan' | 'model'>) {
  const { values, unsure, checked } = tally(turn)
  if (!values) return ''
  const start = checked + ' of ' + counted(values, 'value') + ' checked by you. ' + turn.model
  const sure = values - unsure
  if (!unsure)
    return start + (values === 1 ? ' found the value, and its quote matches the paper.' : ' found the values, and each quote matches its paper.')
  return (
    start + (values === 1 ? ' found the value. ' : ' found the values. ') +
    (sure ? (sure === 1 ? 'The quote of 1 matches its paper. ' : 'The quotes of ' + sure + ' match their papers. ') : '') +
    'Check ' + (values === 1 ? 'it' : unsure) + ' on the page.'
  )
}

/** Papers, their values, then the passage and check behind each value. */
export function tableCsv(turn: Pick<Turn, 'plan' | 'sources'>) {
  const table = turn.plan.comparison!
  const papers = turn.plan.reading?.papers ?? []
  const header = [
    'Paper', 'Title', 'Authors', 'Year', 'DOI', 'Link', 'Read',
    ...table.fields.map((f) => f.ask),
    ...table.fields.flatMap((f) => ['Passage: ' + f.name, 'Place: ' + f.name, 'Checked: ' + f.name]),
  ]
  const rows = papers.map((paper) => {
    const s = turn.sources[paper.source - 1]
    const cells = table.fields.map((f) => ({ f, cell: cellOf(table, paper.source, f.id) }))
    return [
      String(paper.source), s.title, s.authors, String(s.publicationYear ?? ''), s.doi ?? '',
      s.url, paperLabel(paper, false),
      ...cells.map(({ cell }) => cell?.value ?? '(' + emptyText(paper, cell, false) + ')'),
      ...cells.flatMap(({ f, cell }) => {
        const notes = notesOf(paper, cell)
        return [
          notes.map((n) => n.quote).join(' … '),
          notes.map((n) => n.where + (n.check ? ' (check on the page)' : '')).join('; '),
          table.checked[paper.source + ':' + f.id]?.slice(0, 10) ?? '',
        ]
      }),
    ]
  })
  return [header, ...rows].map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

/** Whether a message is about the papers of the table before it, and not a request for others. */
export function aboutTable(text: string, elsewhere: boolean) {
  if (/^\s*\//.test(text)) return false
  if (/\b(?:search|pubmed|web|internet|look (?:up|for)|newer|latest|(?:new|other|additional|more|further) (?:papers?|stud(?:y|ies)|trials?|reviews?|evidence|sources?|articles?)|find (?:me|us|some|any|papers|studies|trials|reviews|evidence))\b|^\s*(?:please\s+)?find\b/i.test(text))
    return false
  return (
    !elsewhere ||
    /\b(?:these|those|them|they|their|the (?:table|columns?|rows?|values?|papers|studies|trials)|(?:which|each|every|both|all) (?:of|one|papers?|stud(?:y|ies)|trials?)|(?:paper|study|trial)s? \d+)\b/i.test(text)
  )
}

/** The questions a researcher typed, one per line. */
export function questionsIn(text: string) {
  const seen = new Set<string>()
  return text
    .split('\n')
    .map((line) => line.replace(/^\s*(?:[-*•]|\d+[.)])\s+/, '').trim())
    .filter((line) => line && !seen.has(line.toLowerCase()) && seen.add(line.toLowerCase()))
}

/** Whether “Read more papers” has something to go on with. */
export function morePapers(turn: Pick<Turn, 'plan' | 'sources' | 'searches' | 'mode'>, limit: number) {
  const reading = turn.plan.reading
  if (!reading || reading.held || turn.plan.task || !['research', 'papers'].includes(turn.mode)) return 0
  const room = Math.min(limit, 20 - turn.sources.length)
  if (room < 1) return 0
  const waiting = reading.papers.filter((p) => p.why === 'limit').length
  const next = new Set<string>()
  const ids = turn.sources.map((s) => /^PMID (\d+)$/.exec(s.key)?.[1])
  for (const search of turn.searches)
    for (const row of search.service === 'NCBI' ? (search.topicScreen ?? []) : [])
      if (row.match !== 'partial' && !row.flagged && !ids.includes(row.pmid)) next.add(row.pmid)
  return Math.min(limit, waiting + Math.min(room, next.size))
}
