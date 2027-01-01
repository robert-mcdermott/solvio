import type { Inventory } from './libraryInput'

// The public collections. A number says itself which one it is from.
export const collections = ['GEO', 'cBioPortal', 'CELLxGENE'] as const
export type Collection = (typeof collections)[number]
const uuid = /[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/
export function collectionOf(key = ''): Collection | undefined {
  if (/^GSE\d{1,9}$/i.test(key)) return 'GEO'
  if (new RegExp('^' + uuid.source + '$').test(key)) return 'CELLxGENE'
  if (/^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/.test(key)) return 'cBioPortal'
}
// What a study is called in a sentence. A long number of a dataset tells a reader nothing.
export const studyLabel = (key: string, title?: string) => (collectionOf(key) === 'CELLxGENE' && title ? title : key)
// Who sends the files.
const sender = (key: string) => (collectionOf(key) === 'GEO' ? 'NCBI' : (collectionOf(key) ?? 'The service'))

// What Solvio found out about one study while it answered a question.
export type FoundStudy = {
  // Its number in the list of sources, counted from 1.
  source: number
  accession: string
  title: string
  state: 'waiting' | 'ready' | 'failed'
  samples?: number
  // Of single cells, the donors are counted.
  donors?: number
  cells?: number
  method?: string
  year?: string
  paper?: string
  // Genes of the question: how many of the tested tumors have a mutation in them.
  genes?: [string, number, number][]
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
  shares?: { with: string; name?: string; unit?: string; samples: number; saved?: boolean }[]
  // The finding that should be checked came from this study.
  first?: boolean
}
export type FoundStudies = {
  step: number
  need?: string
  unjudged?: boolean
  studies: FoundStudy[]
  // The genes that the question needs from a tumor study.
  genes?: string[]
}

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
export type Measured = { name: string; about: string; scaled: boolean }
export type Study = {
  accession: string
  collection: Collection
  // What a row of the samples table is.
  unit: 'sample' | 'donor'
  // The folder in which it is saved.
  folder: string
  paper?: string
  year?: string
  doi?: string
  group?: string
  cells?: number
  donors?: number
  // All cells are also in another dataset.
  copy?: boolean
  // Name, cells and donors.
  cellTypes?: [string, number, number][]
  // Gene, samples with a mutation and samples that were tested.
  often?: [string, number, number][]
  measured?: Partial<Record<'mutations' | 'copies' | 'expression', Measured>>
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
    source: 'matrix' | 'counts' | 'authors' | 'portal' | 'h5ad'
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
  result: { files: { file: string; name: string; new: boolean }[]; without: number; unknown?: string[] } | null
  genes?: string[]
}
export type SavedStudy = {
  accession: string
  title: string
  project: string | null
  folder: string
  count: number
  files: { file: string; name: string }[]
  // The genes of a tumor study that are in its tables, and those that cBioPortal doesn't know.
  genes?: string[]
  unknown?: string[]
}
export type StudyList = { copies: StudyCopy[]; saved: SavedStudy[] }

// What made a table of a public study.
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
  // Values that are -Inf or Inf.
  infinite?: number
  // The list of gene names couldn't be read.
  trouble?: boolean
  genes?: string | null
  paper?: string
  doi?: string
  // Of a tumor study: the saved genes, those that cBioPortal doesn't know, and the names of the measurements there.
  chosen?: string[]
  unknown?: string[]
  // Saved genes for which the study has no value of any kind.
  unmeasured?: string[]
  measured?: Partial<Record<'mutations' | 'copies' | 'expression', string>>
  scaled?: boolean
  cells?: number
  donors?: number
}

const words = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']
const inWords = (n: number) => words[n] ?? String(n)
export const amount = (n: number, word: string) => n.toLocaleString('en-US') + ' ' + word + (n === 1 ? '' : 's')

export const isStudy = (key = '') => !!collectionOf(key)

/** What a researcher can do with these studies once they are in Files. Only GEO studies can be used for a repeat. */
export function afterSaving(keys: string[]) {
  const repeats = keys.filter((k) => collectionOf(k) === 'GEO').length
  if (repeats === keys.length) return 'You can then repeat the finding on it from the study record.'
  const ask = 'You can then ask the same question about it.'
  return repeats ? ask + ' On a study from GEO, you can also repeat the finding from the study record.' : ask
}

// The text in parts, so that the GEO numbers in it can be opened.
export const studiesIn = (text: string) =>
  text.split(/\b(GSE\d{2,8})\b/).flatMap((part, i) => (part ? [i % 2 ? { text: part, study: part } : { text: part }] : []))
export const studiesNamed = (texts: string[]) => [...new Set(texts.flatMap((t) => t.match(/\bGSE\d{2,8}\b/g) ?? []))]

// Accepts a number, or the address of its page.
export function studyNumber(text: string) {
  const found = /\bGSE\s?(\d{1,9})\b/i.exec(text) ?? /^\s*(\d{1,9})\s*$/.exec(text)
  if (found) return 'GSE' + found[1]
  const cells = uuid.exec(text.toLowerCase())
  if (cells) return cells[0]
  const tumors = /cbioportal\.org\/.*[?&](?:id|cancer_study_list|studyId)=([a-z0-9_]+)/i.exec(text)?.[1] ?? text.trim().toLowerCase()
  return collectionOf(tumors) ? tumors : ''
}

const usable = (s: FoundStudy) => s.state === 'ready' && !s.problem && !s.first

export function studiesHeading({ studies, unjudged }: FoundStudies) {
  const n = studies.length
  if (studies.some((s) => s.state === 'waiting')) return 'Reading ' + n + (n === 1 ? ' study' : ' studies')
  const all = n === 1 ? 'One study' : inWords(n) + ' studies'
  if (unjudged || !studies.some((s) => s.fit)) {
    const from = [...new Set(studies.map((s) => collectionOf(s.accession) ?? 'GEO'))]
    return all + ' in ' + (from.length > 2 ? from.slice(0, -1).join(', ') + ' and ' + from.at(-1) : from.join(' and '))
  }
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

export const studyFacts = (s: Pick<FoundStudy, 'accession' | 'samples' | 'donors' | 'cells' | 'method' | 'year' | 'paper'>) =>
  (s.donors !== undefined || collectionOf(s.accession) === 'CELLxGENE'
    ? // The number of such a dataset says nothing to a reader, and its paper has the year.
      [
        'CELLxGENE',
        s.donors !== undefined && amount(s.donors, 'donor'),
        s.cells && amount(s.cells, 'cell'),
        s.paper || s.year,
      ]
    : [s.accession, s.samples !== undefined && amount(s.samples, 'sample'), s.method, s.year]
  )
    .filter(Boolean)
    .join(' · ')

// Names such as mRNA or p53 keep their first letter.
function sentence(text: string) {
  const plain = text.trim().replace(/^[a-z]{2,}(?![A-Za-z0-9])/, (word) => word[0].toUpperCase() + word.slice(1))
  return /[.!?]$/.test(plain) || !plain ? plain : plain + '.'
}

export const groupText = (groups: NonNullable<FoundStudy['groups']>, unit = '') =>
  groups
    .map((g) =>
      g.samples === undefined
        ? g.name
        : g.name + ' (' + (unit ? amount(g.samples, unit) : g.samples.toLocaleString('en-US')) + ')',
    )
    .join(', ')

export function sharedText({ shares }: FoundStudy) {
  return (shares ?? [])
    .map(
      (s) =>
        amount(s.samples, s.unit ?? 'sample') + (s.samples === 1 ? ' is' : ' are') + ' also in ' +
        (s.name ? '“' + s.name + '”' : s.with) + (s.saved ? ', which is in Files.' : '. Don’t count both.'),
    )
    .join(' ')
}

export const mutatedText = (genes: [string, number, number][]) =>
  genes
    .map(
      ([gene, n, tested]) =>
        gene + ' is mutated in ' + n.toLocaleString('en-US') + ' of ' + tested.toLocaleString('en-US') + ' tested samples.',
    )
    .join(' ')

// One or two short sentences: the groups with their sizes, then the reason.
export function studyReason(s: FoundStudy) {
  if (s.said) return s.said
  if (s.first) return 'The finding comes from this study, so it can’t show whether it holds in other people.'
  const unit = s.donors === undefined ? '' : 'donor'
  return [sentence(groupText(s.groups ?? [], unit)), sentence(s.why ?? ''), mutatedText(s.genes ?? []), sharedText(s)]
    .filter(Boolean)
    .join(' ')
}

// A date without a time, such as 2013-01-28, is the same day everywhere.
export const dayText = (value: string) =>
  /^\d{4}-\d\d-\d\d$/.test(value)
    ? new Date(value + 'T12:00').toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
    : value

const shown = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 6 })
export function factText(f: Fact, count: number, unit = 'sample') {
  // A year has no comma.
  const years = /\byear\b/i.test(f.name) && f.range?.every((n) => Number.isInteger(n) && n > 1500 && n < 2200)
  const parts = f.range
    ? [f.range.map(years ? String : shown).join(' to '), f.words && amount(f.words, unit) + ' with words instead']
    : f.different
      ? [f.different.toLocaleString('en-US') + ' different values, such as “' + f.example + '”']
      : [
          (f.values ?? []).map(([v, n]) => (f.pattern ? v.replaceAll('#', '…') : v) + ' (' + n.toLocaleString('en-US') + ')').join(', ') +
            (f.more ? ' and ' + amount(f.more, 'more value') : ''),
        ]
  if (f.known < count) parts.push('blank for ' + amount(count - f.known, unit))
  return parts.filter(Boolean).join('; ')
}

// The names of facts are the authors' own. Those of the program get a capital and plain words.
export const factName = (f: Fact) =>
  f.name === 'title' ? 'Sample titles' : f.name === 'description' ? 'Descriptions' : f.name === 'source' ? 'Source' : f.name

const from = {
  matrix: 'From the study record',
  counts: 'Read counts by NCBI',
  authors: 'The authors’ own file',
  portal: 'Chosen genes',
  h5ad: 'The original file with all cells',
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

export function stageText({ stage, accession = 'GSE1' }: Pick<StudyCopy, 'stage'> & { accession?: string }) {
  const kind = collectionOf(accession)
  const stages: Partial<Record<StudyCopy['stage'], string>> = {
    '': 'Waiting for its turn',
    copying: 'Copying from ' + sender(accession),
    genes: kind === 'cBioPortal' ? 'Asking cBioPortal for the genes' : 'Copying the gene names',
    saving: 'Adding to Files',
    away: sender(accession) + ' doesn’t answer. Solvio tries again by itself.',
  }
  return stages[stage] ?? (kind === 'CELLxGENE' ? 'Checking the file' : 'Checking every sample and value')
}
// Only the copying has a known size.
export const copyShare = (c: Pick<StudyCopy, 'stage' | 'done' | 'size'>) =>
  c.stage === 'copying' && c.size ? Math.min(100, Math.floor((c.done / c.size) * 100)) : undefined

export const defaultFolder = (study: Pick<Study, 'accession'> & { folder?: string }) =>
  'Public data/' + (study.folder ?? study.accession)

// Genes that many studies of tumors are about.
export const cancerGenes = (
  'TP53 PIK3CA PTEN KRAS NRAS HRAS BRAF EGFR ERBB2 MET ALK RET ROS1 FGFR1 FGFR2 FGFR3 KIT PDGFRA MYC CCND1 CDK4 ' +
  'MDM2 CDKN2A RB1 BRCA1 BRCA2 ATM APC CTNNB1 SMAD4 NF1 NOTCH1 FBXW7 ARID1A KMT2D IDH1 IDH2 VHL PBRM1 SETD2 BAP1 ' +
  'STK11 KEAP1 ESR1 AR GATA3 CDH1 SPOP MLH1 MSH2'
).split(' ')

/** The genes that a person typed, without repeats, and what can't be one. */
export function genesIn(text: string) {
  const all = text.split(/[\s,;]+/).filter(Boolean)
  const good = all.filter((g) => /^[A-Za-z0-9][A-Za-z0-9.@-]{0,24}$/.test(g) && /[A-Za-z]/.test(g))
  return {
    genes: [...new Map(good.map((g) => [g.toUpperCase(), g])).values()],
    wrong: all.filter((g) => !good.includes(g)),
  }
}

/** What is known about the genes of a tumor study, for the person who chooses them. */
export function measuredText({ measured = {} }: Pick<Study, 'measured'>) {
  const said = [
    measured.mutations && 'mutations',
    measured.copies && 'copy number',
    measured.expression && (measured.expression.scaled ? 'expression (listed as z-scores)' : 'expression'),
  ].filter((t): t is string => !!t)
  return said.length < 2 ? said.join() : said.slice(0, -1).join(', ') + ' and ' + said.at(-1)
}

// What a repeat can read: a saved study, or one kind of chip of it. Files of other projects stay out.
export type Repeatable = { key: string; accession: string; title: string; files: { file: string; name: string }[] }
export function repeatable(saved: SavedStudy[], project: string, first: string[] = []): Repeatable[] {
  const found = new Map<string, Repeatable>()
  for (const s of saved) {
    if (first.includes(s.accession) || (s.project && s.project !== 'lab' && s.project !== project)) continue
    // The comparison of a repeat needs the values of all genes in every sample.
    if (collectionOf(s.accession) !== 'GEO') continue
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
  if (from.source === 'h5ad')
    return amount(from.cells ?? 0, 'cell') + ' of ' + amount(from.donors ?? 0, 'donor') + ', the original file from CELLxGENE.'
  if (from.source === 'portal')
    return (
      amount(from.rows ?? 0, 'gene') + ' from cBioPortal: ' + (from.measured?.expression ?? 'expression') +
      (from.scaled ? '. These are z-scores, which compare each sample with the others.' : '.')
    )
  const file = decodeURIComponent(from.from.split('/').at(-1) ?? '')
  const source: Record<string, string> = {
    matrix: 'from the table in the GEO record',
    counts: 'counted by NCBI from the sequencing reads',
    authors: 'from the authors’ file ' + file,
  }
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
  const lost = from.infinite
    ? ` ${amount(from.infinite, 'value')} ${from.infinite === 1 ? 'is' : 'are'} infinite, as R writes the logarithm of zero.`
    : ''
  return `${rows}, ${source[from.source]}. ${genes}`.trim() + lost
}
