import { scanTable, sequences, variants, summaryField, type Inventory } from './fileScan.ts'
import type { Snapshot } from './resultSummary'

async function describe(file: File, goal: string): Promise<Inventory> {
  const name = file.name.replace(/\.gz$/i, '')
  if (/\.(fa|faa|fna|fasta)$/i.test(name)) return sequences(file)
  if (/\.vcf$/i.test(name)) return variants(file)
  if (/\.(csv|tsv|ndjson|jsonl)$/i.test(name) || (/\.json$/i.test(name) && summaryField(goal)))
    return scanTable(file, goal)
  if (/\.json$/i.test(file.name)) {
    if (file.size > 16 * 1024 ** 2) throw Error('Use JSON Lines for JSON files above 16 MiB.')
    const text = async (file: File) =>
      new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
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
  goal = '',
): Promise<Snapshot> {
  const [title, counts, note, axis] = await describe(file, goal)
  const rows = Object.entries(counts).map(([label, value]) => ({ label, value }))
  return {
    name: 'file-inventory.txt',
    inspection: { id: pin.id, number: pin.number, sha256: pin.sha256, name: file.name },
    chart: { title, axis: axis ?? 'File inventory', synthetic: false, rows },
    text: note + '\n' + rows.map(({ label, value }) => label + ': ' + value).join('. ') + '.',
  }
}
