import type { Entry, Inventory } from './libraryInput'
import { reference, unscoped } from './fileReferences.ts'

// A PDF in the library, as a question names it.
export type PaperFile = {
  version: string
  file: string
  number: number
  pages?: number | null
  project?: string | null
  // Why Solvio can't read it.
  problem?: string
}
// What the server read in a PDF.
export type ReadPdf = {
  state: 'waiting' | 'ready' | 'failed'
  pages: number | null
  title?: string
  doi?: string
  problem?: string
  citation?: {
    title: string
    authors?: string
    detail?: string
    url?: string
    publicationAlerts?: import('./publications').PublicationAlert[]
  }
  // Whether it is the paper that an answer cites. Null if the file doesn't say enough.
  same?: boolean | null
}

export const MOST_PAPERS = 5
export const FOLDER = 'Papers'
export const isPdf = (name: string) => /\.pdf$/i.test(name)

export const paperFile = (f: Entry): PaperFile => ({
  version: f.versions[0].id,
  file: f.name,
  number: f.versions[0].number,
  pages: f.paper?.pages,
  project: f.project,
  ...(f.paper?.problem ? { problem: f.paper.problem } : {}),
})

// The files that a message names, in its order. An unknown name gives undefined.
const named = (text: string, files: Entry[]) =>
  (text.match(/(?:^|(?<=[\s(]))@[^\s@/]*\/[^\s,;?!)]*/g) ?? []).map((token) =>
    reference(files, token.replace(/[.:]+$/, '')),
  )

export function papersIn(text: string, files: Entry[]) {
  const found = named(text, files).flatMap((f) => (f && isPdf(f.name) ? [f] : []))
  return found.filter((f, i) => found.findIndex((o) => o.versions[0].id === f.versions[0].id) === i)
}

// The PDFs that a message asks about. Without one, or with a name that isn't clear, the message
// goes the usual way, which explains what is missing.
export function paperRequest(text: string, inventory: Inventory, project?: string, fresh = false) {
  const all = named(text, inventory.files)
  const files = papersIn(text, inventory.files)
  if (!files.length || unscoped.test(text) || all.some((f) => !f)) return
  if (all.some((f) => f && !isPdf(f.name)))
    throw Error('Ask about PDFs and other files in separate questions. Nothing was sent.')
  if (files.some((f) => f.project && f.project !== project) && !fresh)
    throw Error('Open a chat in the PDF’s project to ask about it.')
  if (new Set(files.map((f) => f.project).filter(Boolean)).size > 1)
    throw Error('Choose PDFs from one project.')
  if (files.length > MOST_PAPERS) throw Error('One question can use up to ' + MOST_PAPERS + ' PDFs.')
  return files
}

const adds =
  /\b(?:compar\w*|both|versus|vs|than|differ\w*|similar\w*|same|unlike|earlier|previous|also|all (?:of them|papers|three|four|five)|(?:first|last|other) (?:one|paper|study|trial))\b/i

// The PDFs of the next question. Those of the last one stay for a follow-up. A message that names
// a new PDF replaces them, unless it compares.
export function papersFor(text: string, files: Entry[], kept: PaperFile[] = []): PaperFile[] {
  const added = files.map(paperFile)
  if (!added.length) return kept
  if (!adds.test(text)) return added
  const before = kept.filter((k) => !added.some((a) => a.version === k.version))
  const room = MOST_PAPERS - added.length
  return [...(room > 0 ? before.slice(-room) : []), ...added]
}

export const pagesText = (pages?: number | null) =>
  pages ? pages.toLocaleString('en-US') + (pages === 1 ? ' page' : ' pages') : ''

export function fileNames(files: Pick<PaperFile, 'file' | 'pages'>[]) {
  const names = files.map((f) => f.file + (f.pages ? ' (' + pagesText(f.pages) + ')' : ''))
  return names.length < 2 ? names.join() : names.slice(0, -1).join(', ') + ' and ' + names.at(-1)
}

export function numbered(sources: number[]) {
  const list = [...sources].sort((a, b) => a - b)
  return list.length < 2
    ? 'paper ' + list.join()
    : 'papers ' + list.slice(0, -1).join(', ') + ' and ' + list.at(-1)
}
