import { parseTable, type Dataset } from './dataset.ts'
import type { analyzeAssociations } from './association.ts'

export type Settings =
  Parameters<typeof analyzeAssociations> extends [Dataset, ...infer Options] ? Options : never
export type Output = ReturnType<typeof analyzeAssociations>
export type ImportEvent =
  | { error: string }
  | { preview: Dataset; total: number; regional: boolean }
  | { result: Output }
  | { progress: number }

const bytes = 64 * 1024 * 1024
export const maxRows = 500_000
// Split on record boundaries and reuse the strict table parser. Limit both
// compressed and expanded sizes before retaining cells in the worker.
export async function readAssociations(
  file: File,
  progress?: (n: number) => void,
): Promise<Dataset> {
  const match = /\.(csv|tsv)(\.gz)?$/i.exec(file.name)
  if (!match || file.size > bytes)
    throw Error('Use CSV or TSV, optionally gzip compressed, up to 64 MiB.')
  const delimiter = match[1].toLowerCase() === 'tsv' ? '\t' : ','
  const table: Dataset = { name: file.name, delimiter, sha256: null, columns: [], rows: [] }
  let size = 0,
    quoted = false,
    header = '',
    record = '',
    batch = '',
    count = 0,
    cr = false
  function commit() {
    if (!count) return
    let data
    try {
      data = parseTable(header + '\n' + batch, delimiter, true)
    } catch (error) {
      throw Error(
        'Batch starting at data row ' + (table.rows.length + 1) + '. ' + (error as Error).message,
      )
    }
    if (!table.columns.length) table.columns = data.columns
    if (
      table.rows.length + data.rows.length > maxRows ||
      (table.rows.length + data.rows.length) * table.columns.length > 6000000
    )
      throw Error('Use up to 500,000 rows and 6 million data cells. Keep the full test set.')
    table.rows.push(...data.rows)
    batch = ''
    count = 0
    progress?.(table.rows.length)
  }
  function end() {
    if (!header) {
      if (!record) throw Error('Provide a header row.')
      header = record
    } else {
      batch += record + '\n'
      count++
      if (count >= 4096 || batch.length > 1024 * 1024) commit()
    }
    record = ''
  }
  function consume(text: string) {
    let start = 0
    for (let i = 0; i < text.length; i++) {
      const c = text[i]
      if (cr && c === '\n') {
        cr = false
        start = i + 1
        continue
      }
      cr = false
      if (c === '"') quoted = !quoted
      if (!quoted && (c === '\n' || c === '\r')) {
        record += text.slice(start, i)
        end()
        start = i + 1
        cr = c === '\r'
      }
    }
    record += text.slice(start)
    if (record.length > 2 * 1024 * 1024)
      throw Error('A record exceeds 2 MiB. Check quotation marks.')
  }
  const stream = match[2]
    ? file.stream().pipeThrough(new DecompressionStream('gzip'))
    : file.stream()
  const reader = stream.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      size += value.length
      if (size > bytes) throw Error('The expanded GWAS file exceeds 64 MiB.')
      consume(decoder.decode(value, { stream: true }))
    }
    consume(decoder.decode())
    if (record) end()
    commit()
    if (!table.rows.length) throw Error('Include a header and at least one data row.')
    return table
  } catch (e) {
    await reader.cancel().catch(() => {})
    if (e instanceof TypeError) throw Error('Check UTF-8 encoding and gzip integrity.')
    throw e
  } finally {
    reader.releaseLock()
  }
}
