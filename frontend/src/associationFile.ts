import { parseTable, type Dataset } from './dataset.ts'
import {
  associationBuilder,
  regionalExtract,
  snapshotRanks,
  threshold,
  type analyzeAssociations,
  type AssociationFigure,
} from './association.ts'

export type Settings =
  Parameters<typeof analyzeAssociations> extends [Dataset, ...infer Options] ? Options : never
export type Output = ReturnType<typeof analyzeAssociations>
const bytes = 256 * 1024 * 1024
export const maxRows = 2_000_000
const maxCells = 24_000_000
type Progress = (n: number) => void
// Split on record boundaries and reuse the strict table parser. Limit both
// compressed and expanded sizes before retaining cells in the worker.
export async function scanAssociations(
  file: File,
  progress?: Progress,
  visit?: (batch: Dataset) => void,
) {
  let total = 0,
    regional = false
  const match = /\.(csv|tsv)(\.gz)?$/i.exec(file.name)
  if (!match || file.size > bytes)
    throw Error('Use CSV or TSV, optionally gzip compressed, up to 256 MiB.')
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
      throw Error('Batch starting at data row ' + (total + 1) + '. ' + (error as Error).message)
    }
    if (!table.columns.length) table.columns = data.columns
    if (
      total + data.rows.length > maxRows ||
      (total + data.rows.length) * table.columns.length > maxCells
    )
      throw Error('Use up to 2,000,000 rows and 24 million data cells. Keep the full test set.')
    total += data.rows.length
    const batchData = { ...table, rows: data.rows }
    regional ||= regionalExtract(batchData)
    // The first pass only needs rows to identify the built-in demo.
    if (visit) visit(batchData)
    else if (total <= 600) table.rows.push(...data.rows)
    else table.rows = []
    batch = ''
    count = 0
    progress?.(total)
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
      if (size > bytes) throw Error('The expanded GWAS file exceeds 256 MiB.')
      consume(decoder.decode(value, { stream: true }))
    }
    consume(decoder.decode())
    if (record) end()
    commit()
    if (!total) throw Error('Include a header and at least one data row.')
    return { preview: table, total, regional }
  } catch (e) {
    await reader.cancel().catch(() => {})
    if (e instanceof TypeError) throw Error('Check UTF-8 encoding and gzip integrity.')
    throw e
  } finally {
    reader.releaseLock()
  }
}

export type Preview = Awaited<ReturnType<typeof scanAssociations>>

export async function rankFile(
  file: File,
  source: Preview,
  options: Settings,
  progress?: Progress,
) {
  const session = associationBuilder(source.preview, ...options)
  const check = await scanAssociations(file, progress, session.add)
  if (
    check.total !== source.total ||
    JSON.stringify(check.preview.columns) !== JSON.stringify(source.preview.columns)
  )
    throw Error('The file changed. Reopen the original table.')
  return session.finish()
}

export function displayStudy(f: AssociationFigure) {
  let significant = 0
  if (!f.regional)
    while (significant < f.tested && f.variants[significant].p <= threshold(f.total)) significant++
  if (f.tested <= 500000) return { figure: f, significant }
  // Preserve the top ranks, chat ranks, a uniform Q–Q sample and the
  // strongest point per occupied 100 kb interval for the Manhattan plot.
  const ranks = snapshotRanks(f.tested)
  const bins = new Set<number>()
  for (let i = 0; i < 20000; i++) {
    ranks.add(i + 1)
    ranks.add(1 + Math.round((i * (f.tested - 1)) / 19999))
  }
  for (const v of f.variants) {
    const bin = v.chr * 3000 + Math.floor((v.bp - 1) / 100000)
    if (!bins.has(bin)) {
      bins.add(bin)
      ranks.add(v.rank)
    }
  }
  return { figure: { ...f, variants: f.variants.filter((v) => ranks.has(v.rank)) }, significant }
}
