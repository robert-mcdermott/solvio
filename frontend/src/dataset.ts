/** Strict, bounded UTF-8 tables for the browser-only descriptive analysis view. */
export const byteLimit = 1024 * 1024

export type Dataset = {
  name: string
  sha256: string | null
  delimiter: ',' | '\t'
  columns: string[]
  rows: string[][]
}

export function parseTable(input: string, delimiter: Dataset['delimiter']) {
  const text = input.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n')
  if (text.length > byteLimit || !text.trim() || text.includes('\0'))
    throw Error('Choose a nonempty UTF-8 table up to 1 MiB.')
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
      if (rows.length > 10000 || rows.length * row.length > 100000)
        throw Error('Use at most 10,000 data rows and 100,000 data cells.')
    }
    rows.push(row)
    row = []
  }

  if (rows.length < 2) throw Error('Include a header and at least one data row.')
  return { columns: rows.shift()!, rows }
}

export async function readDataset(file: File): Promise<Dataset> {
  if (!/\.(csv|tsv)$/i.test(file.name) || file.size > byteLimit)
    throw Error('Choose a CSV or TSV file up to 1 MiB.')
  const bytes = await file.arrayBuffer()
  let text: string
  try {
    text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
  } catch {
    throw Error('Save the file as UTF-8 and try again.')
  }
  const delimiter = /\.tsv$/i.test(file.name) ? '\t' : ','
  const table = parseTable(text, delimiter)
  const hash = await globalThis.crypto?.subtle?.digest('SHA-256', bytes)
  const sha256 = hash
    ? Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('')
    : null
  return { name: file.name, sha256, delimiter, ...table }
}

export const sampleTable = `Visit,Follow-up (months),Survey score,Group
1,1,62,A
2,2,71,B
3,3,68,A
4,,75,B
5,6,NA,B
6,6,79,A
7,7,87,A
8,8,83,B
9,9,92,A
10,10,88,B
11,11,87,A
12,12,85,B
13,12,76,A
14,15,,B
15,18,82,A
16,20,79,B
`
