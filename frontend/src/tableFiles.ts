import { isWorkbook, readWorkbook } from './workbook.ts'

export type TableDraft = {
  // The tables that the question is about. The first one was attached first.
  tables?: File[]
  // Other sheets of an attached workbook, ready to add.
  spare?: File[]
  // What was found and not read, such as a hidden sheet.
  left?: string[]
  // The name of a file that is being read.
  opening?: string
  submitted?: string
  // The researcher chose to work in several steps.
  steps?: boolean
  // The project of the saved files that the tables came from.
  project?: string
}

export const tableTypes = '.csv,.tsv,.xlsx,.xlsm'
export const MAX_TABLES = 5
export const MAX_BYTES = 50_000_000

export const isTable = (name: string) => /\.(csv|tsv)$/i.test(name) || isWorkbook(name)
// A program can also read these, once they are saved in Files.
export const isSavedTable = (name: string) => isTable(name) || /\.(?:(?:csv|tsv)\.gz|parquet|h5ad)$/i.test(name)
// Single-cell files. Their table is the one of the cells.
export const isCells = (name: string) => /\.h5ad$/i.test(name)
// Saved files that a worker fetches and keeps, rather than getting them with each job.
export const isKept = (f: { name: string; size: number }) => f.size > MAX_BYTES || /\.(?:parquet|h5ad)$/i.test(f.name)
// Saved files that this browser doesn’t read.
export const needsProgram = (f: { name: string; size: number }) => isKept(f) || /\.gz$/i.test(f.name)
// Why no worker can read these files, if none can.
export function keptProblem(files: { name: string; size: number }[], worker: { space: number; cells: number }) {
  const kept = files.filter(isKept)
  const single = kept.some((f) => isCells(f.name))
  if (single && !worker.cells)
    return 'No worker can open single-cell files yet. An administrator can update a worker on the Workers page.'
  if (bytes(kept) > (single ? worker.cells : worker.space))
    return `No worker has room for ${kept.length === 1 ? 'a file' : 'files'} this large. An administrator can update a worker, or give it more space for files, on the Workers page.`
}
export const bytes = (files: { size: number }[]) => files.reduce((total, f) => total + f.size, 0)

export type Opened = { tables: File[]; left: string[] }

// Reads the sheets of a workbook as tables. Other tables stay as they are.
export async function openTables(files: File[]): Promise<Opened> {
  const found: Opened = { tables: [], left: [] }
  for (const file of files) {
    if (!isTable(file.name))
      throw Error('Choose CSV, TSV or Excel tables.' +
        (isSavedTable(file.name) ? ' For other formats, save the file on the Files page and type @ to use it.' : ''))
    if (!isWorkbook(file.name)) {
      found.tables.push(file)
      continue
    }
    const book = await readWorkbook(file)
    found.tables.push(...book.sheets.map((s) => s.file))
    found.left.push(...book.left.map((s) => '“' + s.sheet + '” (' + s.why + ')'))
  }
  return found
}

// Attaches as many tables as one question can use. The rest wait beside them.
export function addTables(draft: TableDraft, found: Opened, limit: number): TableDraft {
  const tables = [...(draft.tables ?? [])]
  const spare = [...(draft.spare ?? [])]
  for (const file of found.tables)
    if (!tables.length || (tables.length < limit && bytes(tables) + file.size <= MAX_BYTES)) tables.push(file)
    else spare.push(file)
  return { ...draft, tables, spare, left: [...(draft.left ?? []), ...found.left], opening: undefined }
}

// Sheets of a workbook wait beside the question when they are taken off it. Other files go.
export function removeTable(draft: TableDraft, file: File, keep: boolean): TableDraft {
  const tables = (draft.tables ?? []).filter((f) => f !== file)
  const spare = [...(keep ? [file] : []), ...(draft.spare ?? [])]
  return { ...draft, tables, spare }
}

// Finds the sheets that earlier results came from. Other files stay as they are.
export async function originalTables(files: File[], hashes: (string | null | undefined)[]) {
  const found: File[] = []
  for (const file of files) {
    if (!isWorkbook(file.name)) {
      found.push(file)
      continue
    }
    const { tables } = await openTables([file])
    const matching: File[] = []
    for (const table of globalThis.crypto?.subtle ? tables : []) {
      const hash = await crypto.subtle.digest('SHA-256', await table.arrayBuffer())
      if (hashes.includes(Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join(''))) matching.push(table)
    }
    found.push(...(matching.length || tables.length > 1 ? matching : tables))
  }
  return found
}

// The same for one result, or the only sheet there is.
export async function originalTable(file: File, sha256?: string | null) {
  const [table] = await originalTables([file], [sha256])
  if (table) return table
  throw Error('This workbook holds several tables. Save the sheet to use as CSV and choose that file.')
}

// The tables are listed beside the question, so mentions become file names. Those before the
// question itself are left out.
export function withoutMentions(question: string, files: { name: string; mention: string }[]) {
  const names = files.map((f) => f.name)
  let text = files.reduce((all, f) => all.split(f.mention).join(f.name), question).trim()
  const whole = text
  for (let name; (name = names.find((n) => text.startsWith(n + ' '))); ) text = text.slice(name.length).trim()
  return /^\p{Lu}/u.test(text) ? text : whole
}
