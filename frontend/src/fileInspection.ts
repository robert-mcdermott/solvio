import { fastaFile, inspectFasta } from './fasta.ts'
import { readDataset } from './dataset.ts'
import type { Snapshot } from './resultSummary'

type Counts = Record<string, number>
type Inventory = [string, Counts, string]
const text = async (file: File) =>
  new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())

function variants(data: string): Inventory {
  let width = 0,
    rows = 0,
    pass = 0,
    unchecked = 0
  for (const line of data.split(/\r?\n/)) {
    if (!line) continue
    if (!width && line.startsWith('##')) continue
    const fields = line.split('\t')
    if (!width) {
      if (
        fields.slice(0, 8).join('\t') !== '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO' ||
        (fields.length > 8 && fields[8] !== 'FORMAT')
      )
        throw Error('Expected a tab-separated VCF header beginning with #CHROM.')
      width = fields.length
      continue
    }
    if (fields.length !== width || !fields[0] || !/^[0-9]+$/.test(fields[1]) || !fields[6])
      throw Error('Check the columns and position in VCF record ' + (rows + 1) + '.')
    rows++
    if (fields[6] === 'PASS') pass++
    if (fields[6] === '.') unchecked++
  }
  if (!width) throw Error('No VCF header found.')
  return [
    'VCF record inventory',
    {
      'Data records': rows,
      'Sample columns': Math.max(0, width - 9),
      'PASS records': pass,
      'Filter unspecified': unchecked,
      'Other filter values': rows - pass - unchecked,
    },
    'Counts reflect file rows. Multiallelic records count once. Genotypes and clinical significance were not evaluated.',
  ]
}

async function describe(file: File): Promise<Inventory> {
  if (fastaFile(file.name) && file.size <= 5 * 1024 ** 2) {
    const s = await inspectFasta(file)
    return [
      'FASTA inventory',
      {
        Records: s.records,
        'Repeated identifiers': s.repeats,
        'Total symbols': s.total,
        'Shortest record': s.min,
        'Median length': s.median,
        'Longest record': s.max,
      },
      'Lengths include * symbols. Identifiers and sequences are omitted.',
    ]
  }
  if (/\.vcf$/i.test(file.name)) return variants(await text(file))
  if (/\.json$/i.test(file.name)) {
    let json: unknown
    try {
      json = JSON.parse(await text(file))
    } catch {
      throw Error('Could not parse this file as UTF-8 JSON.')
    }
    if (Array.isArray(json)) {
      const objects = json.filter((v) => v && typeof v === 'object' && !Array.isArray(v))
      return [
        'JSON array',
        {
          'Array items': json.length,
          'Object items': objects.length,
          'Distinct object keys': new Set(objects.flatMap((v) => Object.keys(v))).size,
        },
        'Counts cover the top-level array. Nested properties and values are omitted.',
      ]
    }
    if (json && typeof json === 'object')
      return [
        'JSON object',
        { 'Top-level keys': Object.keys(json).length },
        'Nested properties and values are omitted.',
      ]
    return ['JSON scalar', { Values: 1 }, 'The scalar value is omitted.']
  }
  if (/\.(csv|tsv)$/i.test(file.name) && file.size <= 1024 ** 2) {
    const table = await readDataset(file)
    return [
      'Table dimensions',
      { 'Data rows': table.rows.length, Columns: table.columns.length },
      'Headers are excluded from the row count.',
    ]
  }
  const size = { 'File size in bytes': file.size }
  if (/\.(hdf5|h5|h5ad|hdf)$/i.test(file.name)) {
    // HDF5 supports an optional user block before its superblock.
    for (let offset = 0; offset < file.size; offset = offset ? offset * 2 : 512) {
      const b = new Uint8Array(await file.slice(offset, offset + 9).arrayBuffer())
      if (b.length === 9 && [137, 72, 68, 70, 13, 10, 26, 10].every((v, i) => b[i] === v))
        return [
          'HDF5 header',
          { ...size, 'Signature offset': offset, 'Superblock version byte': b[8] },
          'HDF5 signature found. This header check does not read datasets, verify the full file or establish its schema.',
        ]
    }
    throw Error('No HDF5 signature found. Check the file format.')
  }
  if (/\.(rdata|rda|rds)$/i.test(file.name)) {
    const b = new Uint8Array(await file.slice(0, 8).arrayBuffer())
    const header = String.fromCharCode(...b)
    const kind =
      b[0] === 31 && b[1] === 139
        ? 'Gzip wrapper'
        : header.startsWith('BZh')
          ? 'Bzip2 wrapper'
          : header.startsWith('\xfd7zXZ\0')
            ? 'XZ wrapper'
            : /^RD[ABX][123]\n/.test(header)
              ? 'R workspace header'
              : /^[XAB]\n/.test(header)
                ? 'Possible serialization header'
                : 'Unrecognized header'
    return [
      'R file header',
      size,
      kind +
        '. File type inferred from the extension. Objects were neither deserialized nor executed.',
    ]
  }
  return [
    'File metadata',
    size,
    'Storage and download are available. No parser or scientific calculation was run for this format or size.',
  ]
}

export async function inspectLibraryFile(
  file: File,
  pin: { id: string; number: number; sha256: string },
): Promise<Snapshot> {
  const [title, counts, note] = await describe(file)
  const rows = Object.entries(counts).map(([label, value]) => ({ label, value }))
  return {
    name: 'file-inventory.txt',
    inspection: { id: pin.id, number: pin.number, sha256: pin.sha256, name: file.name },
    chart: { title, axis: 'File inventory', synthetic: false, rows },
    text: note + '\n' + rows.map(({ label, value }) => label + ': ' + value).join('. ') + '.',
  }
}
