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
export const MAX_BYTES = 10_000_000

export const isTable = (name: string) => /\.(csv|tsv)$/i.test(name) || isWorkbook(name)
export const bytes = (files: { size: number }[]) => files.reduce((total, f) => total + f.size, 0)

export type Opened = { tables: File[]; left: string[] }

// Reads the sheets of a workbook as tables. Other tables stay as they are.
export async function openTables(files: File[]): Promise<Opened> {
  const found: Opened = { tables: [], left: [] }
  for (const file of files) {
    if (!isTable(file.name)) throw Error('Choose CSV, TSV or Excel tables.')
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

// Finds the sheet that an earlier result came from, or the only one there is.
export async function originalTable(file: File, sha256?: string | null) {
  if (!isWorkbook(file.name)) return file
  const { tables } = await openTables([file])
  if (sha256 && globalThis.crypto?.subtle)
    for (const table of tables) {
      const hash = await crypto.subtle.digest('SHA-256', await table.arrayBuffer())
      if (Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('') === sha256) return table
    }
  if (tables.length === 1) return tables[0]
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
