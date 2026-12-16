export const fastaTypes = '.fa,.fasta,.fna,.faa'
export const fastaFile = (name: string) => /\.(fa|fasta|fna|faa)$/i.test(name)

export async function inspectFasta(file: File) {
  if (!fastaFile(file.name) || file.size > 5 * 1024 * 1024)
    throw Error('Choose an uncompressed FASTA file up to 5 MiB.')
  const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
  const ids = new Set<string>()
  const lengths: number[] = []
  let total = 0
  let length = 0
  let started = false
  function finish() {
    if (!started) return
    if (!length) throw Error('Each FASTA record needs a sequence.')
    total += length
    lengths.push(length)
    length = 0
  }
  for (const raw of text.split(/\r\n?|\n/)) {
    const line = raw.trim()
    if (!line) continue
    if (line.startsWith('>')) {
      finish()
      const id = line.slice(1).trim().split(/\s+/, 1)[0]
      if (!id) throw Error('Each FASTA header needs an identifier after >.')
      if (lengths.length >= 50000) throw Error('Choose a FASTA file with at most 50,000 records.')
      ids.add(id)
      started = true
    } else {
      if (!started) throw Error('Start the file with a FASTA header beginning with >.')
      if (!/^[A-Za-z*]+$/.test(line))
        throw Error(
          'Use unaligned FASTA with letters and optional * symbols. Remove spaces, gaps and digits within sequence lines.',
        )
      length += line.length
    }
  }
  finish()
  if (!lengths.length) throw Error('No FASTA records found.')
  lengths.sort((a, b) => a - b)
  const n = lengths.length
  return {
    records: n,
    repeats: n - ids.size,
    total,
    min: lengths[0],
    median: (lengths[Math.floor((n - 1) / 2)] + lengths[Math.floor(n / 2)]) / 2,
    max: lengths[n - 1],
  }
}

export type FastaStats = Awaited<ReturnType<typeof inspectFasta>>

export function fastaSummary(s: FastaStats) {
  return {
    name: 'FASTA-summary.txt',
    text: [
      'Browser FASTA inventory. Only aggregate counts are available.',
      'Records: ' + s.records + '. Repeated IDs beyond the first occurrence: ' + s.repeats + '.',
      'Lengths in symbols including * (minimum, median, maximum): ' +
        [s.min, s.median, s.max].join(', ') +
        '. Total symbols: ' +
        s.total +
        '.',
      'Identifiers use the first case-sensitive header field. Sequence type and biological validity were not checked.',
    ].join('\n'),
  }
}
