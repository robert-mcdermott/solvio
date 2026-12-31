import type { Source, Turn } from './api'

export type PaperNote = {
  id: number
  // The number of the passage in the paper.
  p: number
  where: string
  label: string
  kind: 'text' | 'row' | 'title' | 'note' | 'figure'
  // The paper’s own words, and the whole passage where an answer cites it.
  quote: string
  text?: string
  // What the model wrote about it.
  says: string
  others?: boolean
  // The rows of this table of a PDF were hard to tell apart.
  check?: boolean
  // The quote is a row of column names of the table.
  columns?: boolean
}

export type ReadPaper = {
  source: number
  state: 'waiting' | 'getting' | 'reading' | 'whole' | 'part' | 'abstract' | 'out'
  why?: string
  pmcid?: string
  service?: string
  license?: string
  manuscript?: boolean
  passages?: number
  tables?: number
  notes?: PaperNote[]
  // How many notes there are, while the notes themselves are not sent.
  found?: number
  failed?: number
  missing?: string[]
  parts?: string[]
  // The researcher's own PDF: its version, its name and the number of that version.
  version?: string
  file?: string
  number?: number
  pages?: number
  // Pages of the PDF without any text to read.
  blank?: number[]
}

export type PaperReading = {
  step: number
  papers: ReadPaper[]
  // The workspace wants to review such searches first.
  held?: boolean
  // For each source, the note of its first, second, … citation in the answer.
  cites?: Record<string, (number | null)[]>
}

export type Cell = { t: string; c?: number; r?: number; h?: boolean }
export type Block =
  | { k: 'h'; t: string; d: number }
  | { k: 'p'; n: number; t: string; item?: string; formula?: boolean; file?: boolean }
  | { k: 'f'; n: number; label: string; t: string }
  | {
      k: 't'
      n: number
      label: string
      caption: string
      head: Cell[][]
      rows: { n: number; c: Cell[]; u?: number }[]
      notes: { n: number; t: string }[]
      picture?: boolean
    }
// All text of a paper, without the layout.
export const textsOf = (blocks: Block[]) =>
  blocks.flatMap((b) =>
    b.k === 't'
      ? [b.caption, ...[...b.head, ...b.rows.map((r) => r.c)].flat().map((c) => c.t), ...b.notes.map((n) => n.t)]
      : [b.t],
  )
export type PaperText = {
  title: string
  authors: string
  journal: string
  year: number | string | null
  license: string
  manuscript: boolean
  pmcid: string
  service?: string
  fetched?: string
  blocks: Block[]
  // For a PDF: the file, and where each passage is, as page, left, top, right and bottom of its lines.
  file?: { version: string; number: number; pages: number; name: string }
  places?: Record<string, number[][]>
}

const reasons: Record<string, string> = {
  none: 'No open copy',
  closed: 'The text isn’t open',
  limit: 'More papers than one question reads',
  failed: 'The text couldn’t be retrieved',
  expired: 'The text is no longer stored',
  other: 'The text belongs to another paper',
  time: 'Reading took too long',
  budget: 'Not enough lab budget',
  model: 'The model couldn’t read it',
  window: 'Too long for this model',
  scan: 'The PDF has no readable text',
  locked: 'The PDF needs a password',
  damaged: 'The PDF is damaged',
  long: 'The PDF is too long',
  large: 'The PDF is too large',
  slow: 'Reading the PDF took too long',
  heavy: 'The PDF needs too much memory',
  setup: 'This server can’t read PDFs yet',
  storage: 'The PDF couldn’t be opened',
  gone: 'The PDF is no longer available',
}

export const wasRead = (paper?: ReadPaper) => paper?.state === 'whole' || paper?.state === 'part'

export function readPaper(turn: Pick<Turn, 'plan'>, source: number) {
  const paper = turn.plan.reading?.papers.find((p) => p.source === source)
  return wasRead(paper) ? paper : undefined
}

/** The passage behind one citation. `at` counts the citations of this source from 1. */
export function noteAt(reading: PaperReading | undefined, source: number, at: number) {
  const id = reading?.cites?.[source]?.[at - 1]
  return id
    ? reading?.papers.find((p) => p.source === source)?.notes?.find((n) => n.id === id)
    : undefined
}

/** Each passage of a paper that the answer cites, once, with its first citation. */
export function citedNotes(reading: PaperReading | undefined, source: number) {
  const seen = new Map<number, { note: PaperNote; at: number }>()
  reading?.cites?.[source]?.forEach((id, i) => {
    const note = noteAt(reading, source, i + 1)
    if (id && note && !seen.has(id)) seen.set(id, { note, at: i + 1 })
  })
  return [...seen.values()]
}

/** The passages to mark in a paper: those of the table, or those the answer cites and the one that is open. */
export function usedNotes(turn: Pick<Turn, 'plan'>, source: number, open?: number) {
  const { reading, comparison } = turn.plan
  const notes = reading?.papers.find((p) => p.source === source)?.notes ?? []
  const all = (ids: number[]) =>
    [...new Set(ids)].flatMap((id) => {
      const note = notes.find((n) => n.id === id)
      return note ? [{ note, at: undefined as number | undefined }] : []
    })
  if (comparison)
    return all(comparison.fields.flatMap((f) => comparison.cells[source]?.[f.id]?.notes ?? []))
  const cited: { note: PaperNote; at?: number }[] = citedNotes(reading, source)
  return open && !cited.some((c) => c.note.id === open) ? [...cited, ...all([open])] : cited
}

export function shortLabel(label: string) {
  let plain = label.replace(/^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+/, '').replace(/[\s.:]+$/, '')
  // “RESULTS AND DISCUSSION” and “TABLE 3”, but not “DNA extraction”.
  if (/^(?:(?:[A-Z]{4,}|AND|OF|THE|FOR|IN|FIG\.?|&|\d+)\s?)+$/.test(plain))
    plain = plain[0] + plain.slice(1).toLowerCase()
  if (plain.length <= 24) return plain
  const cut = plain.slice(0, 23)
  return cut.slice(0, cut.lastIndexOf(' ') > 10 ? cut.lastIndexOf(' ') : 23) + '…'
}

/** How much of a paper the answer rests on. */
export function stateLabel(paper: ReadPaper) {
  const own = paper.version && wasRead(paper) ? 'Your PDF, ' : ''
  if (paper.state === 'whole') return own ? own + 'whole' : 'Read whole'
  if (paper.state === 'part') return own ? own + 'in part' : 'Read in part'
  return paper.state === 'out' ? 'Left out' : 'Only the abstract'
}

/** Where the cited passages are on the pages of a PDF. */
export function pageMarks(places: PaperText['places'], notes: PaperNote[], current?: PaperNote) {
  return [...new Set(notes.map((note) => note.p))].flatMap((p) =>
    (places?.[p] ?? []).map(([page, left, top, right, bottom]) => ({
      page, left, top, right, bottom, now: current?.p === p,
    })),
  )
}

export function paperReason(paper: ReadPaper) {
  return paper.why ? (reasons[paper.why] ?? '') : ''
}

/** Pages of a PDF that nothing could be read from. */
export function blankPages(paper: ReadPaper) {
  const pages = paper.blank ?? []
  if (!pages.length || !wasRead(paper)) return ''
  const some = pages.slice(0, 6).map(String)
  if (pages.length > 6) some.push((pages.length - 6) + ' more')
  const list = some.length < 2 ? some.join() : some.slice(0, -1).join(', ') + ' and ' + some.at(-1)
  return 'No readable text on page' + (pages.length === 1 ? ' ' : 's ') + list + '.'
}

export function progressLine(paper: ReadPaper) {
  if (paper.state === 'waiting') return 'Waiting'
  if (paper.state === 'getting') return 'Getting the text'
  if (paper.state === 'reading')
    return (
      'Reading ' +
      counted(paper.passages ?? 0, 'passage') +
      (paper.tables ? ' and ' + counted(paper.tables, 'table') : '')
    )
  if (paper.state === 'abstract') return paperReason(paper) + '. Using the abstract'
  if (paper.state === 'out') return paperReason(paper) + '. Left out'
  return counted(paper.notes?.length ?? paper.found ?? 0, 'passage') + ' noted for the answer'
}

export const counted = (n: number, word: string) =>
  n.toLocaleString('en-US') + ' ' + word + (n === 1 ? '' : 's')

export function readingSummary(reading: PaperReading) {
  const whole = reading.papers.filter((p) => p.state === 'whole').length
  const part = reading.papers.filter((p) => p.state === 'part').length
  const out = reading.papers.filter((p) => p.state === 'out').length
  const rest = reading.papers.length - whole - part - out
  return [
    whole && whole + ' read whole',
    part && part + ' read in part',
    rest && counted(rest, 'abstract'),
    out && out + ' left out',
  ]
    .filter(Boolean)
    .join(', ')
}

export function quotesLine(turn: Pick<Turn, 'plan'>) {
  const reading = turn.plan.reading
  const notes = reading?.papers.flatMap((p) => citedNotes(reading, p.source)) ?? []
  const n = notes.filter(({ note }) => !note.check).length
  const check = notes.length - n
  const look = check ? counted(check, 'table row') + ' to check on the page' : ''
  if (!n) return look
  if (look) return counted(n, 'cited passage') + (n === 1 ? ' matches its paper, ' : ' match their papers, ') + look
  return n === 1 ? 'The cited passage matches its paper' : 'All ' + n + ' cited passages match their papers'
}

const placeOf = (note: PaperNote) => note.where + (note.check ? ' (check on the page)' : '')

/** The cited passages in plain text, for copies and exports. */
export function passageLines(turn: Pick<Turn, 'plan'>) {
  const reading = turn.plan.reading
  if (!reading) return []
  if (turn.plan.comparison)
    return reading.papers.flatMap((p) =>
      usedNotes(turn, p.source).map(({ note }) => '[' + p.source + '] ' + placeOf(note) + ' · “' + note.quote + '”'),
    )
  return reading.papers.flatMap((p) =>
    citedNotes(reading, p.source).map(
      ({ note }) =>
        '[' + p.source + '] ' + placeOf(note) + ' · “' +
        (note.kind === 'row' && note.text ? note.text : note.quote) + '”',
    ),
  )
}

export function passageExport(turn: Pick<Turn, 'plan' | 'model'>) {
  const lines = passageLines(turn)
  return lines.length
    ? ['### Cited passages', 'Noted by ' + turn.model + '. Papers: ' + readingSummary(turn.plan.reading!) + '.', ...lines.map((l) => '> ' + l)]
    : []
}

/** A row of column names as a note quotes it. */
export const headLine = (cells: Pick<Cell, 't'>[]) => cells.map((c) => c.t.replaceAll('\n', ' / ')).join(' | ')

/** Split a passage at its quotes. `now` is the quote that is being looked at. */
export function highlights(text: string, notes: PaperNote[], current?: PaperNote) {
  const ranges = notes
    .flatMap((note) => {
      const start = text.indexOf(note.quote)
      return start < 0 ? [] : [{ start, end: start + note.quote.length, now: note === current }]
    })
    .sort((a, b) => a.start - b.start || b.end - a.end)
  const edges = [...new Set([0, text.length, ...ranges.flatMap((r) => [r.start, r.end])])].sort(
    (a, b) => a - b,
  )
  return edges.slice(0, -1).map((start, i) => {
    const inside = ranges.filter((r) => r.start <= start && r.end >= edges[i + 1])
    return {
      text: text.slice(start, edges[i + 1]),
      mark: inside.length > 0,
      now: inside.some((r) => r.now),
    }
  })
}

export function byline(source: Pick<Source, 'authors' | 'publicationYear'>) {
  const names = source.authors.split(/,\s*/).filter(Boolean)
  const who = names.length > 2 ? names[0] + ' and others' : names.join(' and ')
  return [who.replace(/\.$/, ''), source.publicationYear].filter(Boolean).join(', ')
}
