import type { Inventory } from './libraryInput'

// What Solvio found out about one study while it answered a question.
export type FoundStudy = {
  // Its number in the list of sources, counted from 1.
  source: number
  accession: string
  title: string
  state: 'waiting' | 'ready' | 'failed'
  samples?: number
  method?: string
  year?: string
  size?: number
  // Why it can't be used, as a key and in words.
  problem?: string
  said?: string
  fit?: 'yes' | 'partly' | 'no'
  // The program counted the samples. Without a count, the record didn't have every group.
  groups?: { name: string; samples?: number }[]
  why?: string
  note?: string
  // The facts of the record that make the groups.
  uses?: string[]
  shares?: { with: string; samples: number; saved?: boolean }[]
  // The finding that should be checked came from this study.
  first?: boolean
}
export type FoundStudies = { step: number; need?: string; unjudged?: boolean; studies: FoundStudy[] }

export type Fact = {
  name: string
  known: number
  range?: [number, number]
  words?: number
  different?: number
  example?: string
  values?: [string, number][]
  more?: number
  // The words of titles or descriptions, with # in place of numbers.
  pattern?: boolean
}
export type Study = {
  accession: string
  title: string
  summary: string
  design: string
  kinds: string[]
  released: string
  updated: string
  pubmed: string[]
  url: string
  organisms: string[]
  platforms: string[]
  count: number
  facts: Fact[]
  columns: string[]
  rows: string[][]
  problem: string
  tables: {
    source: 'matrix' | 'counts' | 'authors'
    platform: string
    samples: number
    lacking: number
    size: number
    name: string
  }[]
  without: number
  size: number
  tooLarge: boolean
}
export type StudyAnswer =
  | { state: 'reading' }
  | { state: 'failed'; problem: string }
  | { state: 'ready'; read: string; study: Study }

// A study on its way to Files.
export type StudyCopy = {
  id: string
  accession: string
  title: string
  project: string | null
  folder: string
  state: 'waiting' | 'ready' | 'failed'
  stage: '' | 'copying' | 'genes' | 'checking' | 'saving' | 'away'
  done: number
  size: number
  problem: string
  result: { files: { file: string; name: string; new: boolean }[]; without: number } | null
}
export type SavedStudy = {
  accession: string
  title: string
  project: string | null
  folder: string
  count: number
  files: { file: string; name: string }[]
}
export type StudyList = { copies: StudyCopy[]; saved: SavedStudy[] }

// What made a table that was saved from GEO.
export type DatasetOrigin = {
  kind: 'dataset'
  accession: string
  title: string
  url: string
  pubmed: string[]
  released: string
  platform: string
  source: Study['tables'][number]['source']
  from: string
  changed?: string
  read: string
  count: number
  lacking: number
  table: 'samples' | 'values'
  rows?: number
  first?: string
  named?: number
  // The list of gene names couldn't be read.
  trouble?: boolean
  genes?: string | null
}

const words = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']
const inWords = (n: number) => words[n] ?? String(n)
export const amount = (n: number, word: string) => n.toLocaleString('en-US') + ' ' + word + (n === 1 ? '' : 's')

export const isStudy = (key = '') => /^GSE\d{1,9}$/i.test(key)

// The text in parts, so that the GEO numbers in it can be opened.
export const studiesIn = (text: string) =>
  text.split(/\b(GSE\d{2,8})\b/).flatMap((part, i) => (part ? [i % 2 ? { text: part, study: part } : { text: part }] : []))
export const studiesNamed = (texts: string[]) => [...new Set(texts.flatMap((t) => t.match(/\bGSE\d{2,8}\b/g) ?? []))]

// Accepts a number, or the address of its page.
export function studyNumber(text: string) {
  const found = /\bGSE\s?(\d{1,9})\b/i.exec(text) ?? /^\s*(\d{1,9})\s*$/.exec(text)
  return found ? 'GSE' + found[1] : ''
}

const usable = (s: FoundStudy) => s.state === 'ready' && !s.problem && !s.first

export function studiesHeading({ studies, unjudged }: FoundStudies) {
  const n = studies.length
  if (studies.some((s) => s.state === 'waiting')) return 'Reading ' + n + (n === 1 ? ' study' : ' studies')
  const all = n === 1 ? 'One study' : inWords(n) + ' studies'
  if (unjudged || !studies.some((s) => s.fit)) return all + ' in GEO'
  const fits = studies.filter((s) => usable(s) && s.fit === 'yes').length
  const partly = studies.filter((s) => usable(s) && s.fit === 'partly').length
  if (n === 1) return fits ? 'One study fits' : partly ? 'One study fits partly' : 'One study looked close, but doesn’t fit'
  const looked = all + ' looked close. '
  if (fits) return looked + inWords(fits) + (fits === 1 ? ' fits.' : ' fit.')
  if (partly) return looked + inWords(partly) + (partly === 1 ? ' fits partly.' : ' fit partly.')
  return looked + 'None fits.'
}

export type Pill = { text: string; look: 'good' | 'warn' | 'plain' }
export function studyPill(s: FoundStudy, saved = false): Pill | undefined {
  if (s.state === 'waiting') return
  if (s.state === 'failed' || s.problem)
    return s.problem === 'away' ? { text: 'Not read', look: 'warn' } : { text: 'Can’t be used', look: 'plain' }
  if (s.first) return { text: 'The first data', look: 'plain' }
  if (saved) return { text: 'In Files', look: 'good' }
  if (s.fit && s.fit !== 'no' && s.shares?.length) return { text: 'Shares samples', look: 'warn' }
  if (s.fit === 'yes') return { text: 'Fits', look: 'good' }
  if (s.fit === 'partly') return { text: 'Partly fits', look: 'warn' }
  if (s.fit === 'no') return { text: 'Doesn’t fit', look: 'plain' }
}

export const studyFacts = (s: Pick<FoundStudy, 'accession' | 'samples' | 'method' | 'year'>) =>
  [s.accession, s.samples !== undefined && amount(s.samples, 'sample'), s.method, s.year].filter(Boolean).join(' · ')

// Names such as mRNA or p53 keep their first letter.
function sentence(text: string) {
  const plain = text.trim().replace(/^[a-z]{2,}(?![A-Za-z0-9])/, (word) => word[0].toUpperCase() + word.slice(1))
  return /[.!?]$/.test(plain) || !plain ? plain : plain + '.'
}

export const groupText = (groups: NonNullable<FoundStudy['groups']>) =>
  groups.map((g) => (g.samples === undefined ? g.name : g.name + ' (' + g.samples.toLocaleString('en-US') + ')')).join(', ')

export function sharedText({ shares }: FoundStudy) {
  return (shares ?? [])
    .map((s) =>
      s.saved
        ? amount(s.samples, 'sample') + (s.samples === 1 ? ' is' : ' are') + ' also in ' + s.with + ', which is in Files.'
        : amount(s.samples, 'sample') + (s.samples === 1 ? ' is' : ' are') + ' also in ' + s.with + '. Don’t count both.',
    )
    .join(' ')
}

// One or two short sentences: the groups with their sizes, then the reason.
export function studyReason(s: FoundStudy) {
  if (s.said) return s.said
  if (s.first) return 'The finding comes from this study, so it can’t show whether it holds in other people.'
  return [sentence(groupText(s.groups ?? [])), sentence(s.why ?? ''), sharedText(s)].filter(Boolean).join(' ')
}

// A date without a time, such as 2013-01-28, is the same day everywhere.
export const dayText = (value: string) =>
  /^\d{4}-\d\d-\d\d$/.test(value)
    ? new Date(value + 'T12:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
    : value

const shown = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 6 })
export function factText(f: Fact, count: number) {
  const parts = f.range
    ? [shown(f.range[0]) + ' to ' + shown(f.range[1]), f.words && amount(f.words, 'sample') + ' with words instead']
    : f.different
      ? [f.different.toLocaleString('en-US') + ' different values, such as “' + f.example + '”']
      : [
          (f.values ?? []).map(([v, n]) => (f.pattern ? v.replaceAll('#', '…') : v) + ' (' + n.toLocaleString('en-US') + ')').join(', ') +
            (f.more ? ' and ' + amount(f.more, 'more value') : ''),
        ]
  if (f.known < count) parts.push('blank for ' + amount(count - f.known, 'sample'))
  return parts.filter(Boolean).join('; ')
}

// The names of facts are the authors' own. Those of the program get a capital and plain words.
export const factName = (f: Fact) =>
  f.name === 'title' ? 'Sample titles' : f.name === 'description' ? 'Descriptions' : f.name === 'source' ? 'Source' : f.name

const from = {
  matrix: 'From the study record',
  counts: 'Read counts by NCBI',
  authors: 'The authors’ own file',
}
export function tableText(study: Study) {
  const n = study.tables.length
  if (!n) return 'None that Solvio can use'
  const text = from[study.tables[0].source]
  return n === 1 ? text : amount(n, 'table') + ', one for each kind of chip. ' + text
}

// What a person should know before they save the study.
export function studyGaps(study: Study) {
  const lacking = study.tables.reduce((n, t) => n + t.lacking, 0)
  return [
    study.without &&
      amount(study.without, 'sample') + ' of this study ' + (study.without === 1 ? 'has' : 'have') + ' no values and won’t be saved.',
    lacking && amount(lacking, 'sample') + ' in the table ' + (lacking === 1 ? 'has' : 'have') + ' no values. The samples file marks them.',
    study.tables.length > 1 &&
      'The study used ' + study.tables.length + ' kinds of chip. Each gets its own two files, because their values can’t be compared directly.',
  ].filter((t): t is string => !!t)
}

const stages = {
  '': 'Waiting for its turn',
  copying: 'Copying from NCBI',
  genes: 'Copying the gene names',
  checking: 'Checking every sample and value',
  saving: 'Adding to Files',
  away: 'NCBI doesn’t answer. Solvio tries again by itself.',
}
export const stageText = (c: Pick<StudyCopy, 'stage'>) => stages[c.stage] ?? stages.checking
// Only the copying has a known size.
export const copyShare = (c: Pick<StudyCopy, 'stage' | 'done' | 'size'>) =>
  c.stage === 'copying' && c.size ? Math.min(100, Math.floor((c.done / c.size) * 100)) : undefined

export const defaultFolder = (accession: string) => 'Public data/' + accession

// What a repeat can read: a saved study, or one kind of chip of it. Files of other projects stay out.
export type Repeatable = { key: string; accession: string; title: string; files: { file: string; name: string }[] }
export function repeatable(saved: SavedStudy[], project: string, first: string[] = []): Repeatable[] {
  const found = new Map<string, Repeatable>()
  for (const s of saved) {
    if (first.includes(s.accession) || (s.project && s.project !== 'lab' && s.project !== project)) continue
    for (const f of s.files) {
      const stem = f.name.replace(/_(samples\.csv|values\.csv\.gz)$/, '')
      const key = [s.project ?? '', s.folder, stem].join('/')
      const one = found.get(key) ?? { key, accession: s.accession, title: (stem === s.accession ? '' : stem.replace('_', ' ') + ' · ') + s.title, files: [] }
      one.files.push(f)
      found.set(key, one)
    }
  }
  return [...found.values()].filter((s) => s.files.length > 1)
}

// The files of a saved study, the samples first, as mentions for a question.
/** The files of a study for a question. The values need a program, so without one it is about the samples. */
export function mentionsOf(files: { file: string }[], data: Inventory, programs: boolean) {
  const ids = new Set(files.map((f) => f.file))
  return data.files
    .filter((f) => ids.has(f.id) && (programs || f.name.endsWith('_samples.csv')))
    .sort((a, b) => (a.name < b.name ? -1 : 1))
}

/** Where the values and the gene names of a saved table came from. */
export function valuesText(from: DatasetOrigin) {
  const file = decodeURIComponent(from.from.split('/').at(-1) ?? '')
  const source = {
    matrix: 'from the table in the GEO record',
    counts: 'counted by NCBI from the sequencing reads',
    authors: 'from the authors’ file ' + file,
  }[from.source]
  const genes = /\/platforms\/.*\/annot\//.test(from.genes ?? '')
    ? 'Solvio added gene names from NCBI’s list for this chip.'
    : from.genes?.includes('/platforms/')
      ? 'Solvio added gene names from the maker’s list for this chip.'
      : from.genes
        ? 'Solvio added gene names from NCBI’s list of human genes.'
        : from.trouble && !from.named
          ? 'NCBI’s list of gene names is damaged, so there are none.'
          : from.first === 'probe' && !from.named
            ? 'There is no list of gene names for this chip.'
            : ''
  const rows = (from.rows ?? 0).toLocaleString('en-US') + (from.first === 'probe' ? ' probes' : ' genes')
  return `${rows}, ${source}. ${genes}`.trim()
}
