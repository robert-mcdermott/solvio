/** Strict, bounded UTF-8 tables for the browser-only descriptive analysis view. */
export const byteLimit = 1024 * 1024

export type Dataset = {
  name: string
  sha256: string | null
  delimiter: ',' | '\t'
  columns: string[]
  rows: string[][]
}

export function parseTable(input: string, delimiter: Dataset['delimiter'], expression = false) {
  const text = input.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  if (text.length > byteLimit * (expression ? 16 : 1) || !text.trim() || text.includes('\0'))
    throw Error('Choose a nonempty UTF-8 table up to ' + (expression ? 16 : 1) + ' MiB.')
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let quoted = false
  let closed = false
  // A final newline ends the last record. Preserve empty cells and quoted line breaks.
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (quoted) {
      if (ch !== '"') field += ch
      else if (text[i + 1] === '"') {
        field += '"'
        i++
      } else {
        quoted = false
        closed = true
      }
    } else if (ch === delimiter || ch === '\n') {
      row.push(field.trim())
      field = ''
      closed = false
      if (row.length > 100) throw Error('Use at most 100 columns.')
      if (ch === '\n') {
        finish()
      }
    } else if (closed || (ch === '"' && field)) {
      throw Error('Check quotation marks in record ' + (rows.length + 1) + ' including the header.')
    } else if (ch === '"') quoted = true
    else field += ch
    if (field.length > 10000) throw Error('Use at most 10,000 characters per cell.')
  }
  if (quoted) throw Error('The final quoted field is missing its closing quote.')
  if (!text.endsWith('\n')) {
    row.push(field.trim())
    finish()
  }

  function finish() {
    if (!rows.length) {
      if (row.length > 100) throw Error('Use at most 100 columns.')
      if (
        row.length === 1 &&
        !text.startsWith('"') &&
        row[0].includes(delimiter === ',' ? '\t' : ',')
      )
        throw Error('Check the file extension. CSV uses commas and TSV uses tabs.')
      if (row.some((name) => !name || name.length > 120) || new Set(row).size !== row.length)
        throw Error('Provide unique, nonempty column names of at most 120 characters.')
    } else {
      if (row.length !== rows[0].length)
        throw Error(
          'Data row ' +
            rows.length +
            ' has ' +
            row.length +
            ' fields. Expected ' +
            rows[0].length +
            '.',
        )
      if (expression) {
        if (rows.length > 50000 || rows.length * row.length > 1000000)
          throw Error('Use at most 50,000 genes and 1,000,000 data cells.')
      } else if (rows.length > 10000 || rows.length * row.length > 100000)
        throw Error('Use at most 10,000 data rows and 100,000 data cells.')
    }
    rows.push(row)
    row = []
  }

  if (rows.length < 2) throw Error('Include a header and at least one data row.')
  return { columns: rows.shift()!, rows }
}

export async function readDataset(file: File, expression = false): Promise<Dataset> {
  if (!/\.(csv|tsv)$/i.test(file.name) || file.size > byteLimit * (expression ? 16 : 1))
    throw Error('Choose a CSV or TSV file up to ' + (expression ? 16 : 1) + ' MiB.')
  const bytes = await file.arrayBuffer()
  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    throw Error('Save the file as UTF-8 and try again.')
  }
  const delimiter = /\.tsv$/i.test(file.name) ? '\t' : ','
  const table = parseTable(text, delimiter, expression)
  const hash = await globalThis.crypto?.subtle?.digest('SHA-256', bytes)
  const sha256 = hash
    ? Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('')
    : null
  return { name: file.name, sha256, delimiter, ...table }
}

export const sampleTable = `ID,Baseline fatigue,Week 8 fatigue,Site
1,62,46,North
2,35,42,South
3,78,57,North
4,,31,South
5,49,NA,South
6,54,38,North
7,41,44,North
8,24,18,South
9,68,61,North
10,52,29,South
11,86,76,North
12,38,38,South
13,73,49,North
14,82,,South
15,27,39,North
16,58,56,South
`

// Synthetic, one row per participant. Two missing follow-up distances.
export const walkingTable = `Participant ID,Baseline walking distance (m),Week 8 walking distance (m),Site
P01,255,295,North
P02,315,344,South
P03,290,,North
P04,384,370,South
P05,271,287,South
P06,222,268,North
P07,340,325,North
P08,260,,South
P09,317,358,North
P10,300,315,South
P11,273,322,North
P12,405,430,South
`

export function walkingFile() {
  return new File([walkingTable], 'synthetic-walking-distance.csv', { type: 'text/csv' })
}
