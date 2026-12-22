// Each pass must reach EOF before returning. Delimited and JSON Lines readers
// keep current records only. FASTA and ordinary JSON have separate size caps.
export type Inventory = [string, Record<string, number>, string, string?]
const maxExpanded = 512 * 1024 ** 2
const maxLine = 1024 * 1024
const separator = /\r\n?|\n/g

async function lines(file: File, visit: (line: string) => void) {
  const source = file.stream()
  const stream = /\.gz$/i.test(file.name)
    ? source.pipeThrough(new DecompressionStream('gzip'))
    : source
  const reader = stream.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let size = 0,
    rest = '',
    cr = false
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      size += value.length
      if (size > maxExpanded)
        throw Error('Expanded data exceeds 512 MiB. No partial results were saved.')
      let text = decoder.decode(value, { stream: true })
      if (!text) continue
      if (cr && text.startsWith('\n')) text = text.slice(1)
      cr = text.endsWith('\r')
      const parts = text.split(separator)
      parts[0] = rest + parts[0]
      for (const part of parts)
        if (part.length > maxLine) throw Error('A line exceeds the 1 MiB character limit.')
      rest = parts.pop()!
      for (const line of parts) visit(line)
    }
    rest += decoder.decode()
    if (rest) visit(rest)
  } finally {
    await reader.cancel().catch(() => {})
  }
}

export async function variants(file: File): Promise<Inventory> {
  let width = 0,
    rows = 0,
    pass = 0,
    unchecked = 0,
    snv = 0,
    indel = 0,
    multi = 0
  await lines(file, (line) => {
    if (!line || (!width && line.startsWith('##'))) return
    const fields = line.split('\t')
    if (!width) {
      if (
        fields.slice(0, 8).join('\t') !== '#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO' ||
        (fields.length > 8 && fields[8] !== 'FORMAT')
      )
        throw Error('Expected a tab-separated VCF header beginning with #CHROM.')
      width = fields.length
      return
    }
    const [, pos, , ref, alt, , filter] = fields
    if (fields.length !== width || !fields[0] || !/^[0-9]+$/.test(pos) || !filter || !ref || !alt)
      throw Error('Check the columns and position in VCF record ' + (rows + 1) + '.')
    rows++
    if (filter === 'PASS') pass++
    if (filter === '.') unchecked++
    if (alt.includes(',')) multi++
    else if (/^[acgt]+$/i.test(ref) && /^[acgt]+$/i.test(alt)) {
      if (ref.length !== alt.length) indel++
      else if (ref.length === 1 && ref.toUpperCase() !== alt.toUpperCase()) snv++
    }
  })
  if (!width) throw Error('No VCF header found.')
  return [
    'VCF record inventory',
    {
      'Data records': rows,
      'Sample columns': Math.max(0, width - 9),
      'PASS records': pass,
      'Filter unspecified': unchecked,
      'Other filter values': rows - pass - unchecked,
      'Single-base substitutions': snv,
      'Length-changing alleles': indel,
      'Multiallelic records': multi,
    },
    'Each row counts once. Substitution and length counts cover biallelic A/C/G/T records only, across all filter values. Genotypes and clinical significance were not evaluated.',
  ]
}

export async function sequences(file: File): Promise<Inventory> {
  const ids = new Set<string>(),
    lengths: number[] = []
  let total = 0,
    length = 0,
    started = false,
    idSize = 0
  function finish() {
    if (!started) return
    if (!length) throw Error('Each FASTA record needs a sequence.')
    total += length
    lengths.push(length)
    length = 0
  }
  await lines(file, (raw) => {
    const line = raw.trim()
    if (!line) return
    if (line.startsWith('>')) {
      finish()
      const id = line.slice(1).trim().split(/\s+/, 1)[0]
      if (!id) throw Error('Each FASTA header needs an identifier.')
      idSize += id.length
      if (lengths.length >= 500000 || idSize > 16 * 1024 ** 2)
        throw Error('Use at most 500,000 FASTA records and 16 Mi characters of identifiers.')
      ids.add(id)
      started = true
    } else {
      if (!started || !/^[A-Za-z*]+$/.test(line))
        throw Error('Use FASTA headers and unaligned sequences of letters or * symbols.')
      length += line.length
    }
  })
  finish()
  if (!lengths.length) throw Error('No FASTA records found.')
  lengths.sort((a, b) => b - a)
  const n = lengths.length
  let i = 0,
    covered = 0
  while (covered * 2 < total) covered += lengths[i++]
  return [
    'FASTA inventory',
    {
      Records: n,
      'Repeated identifiers': n - ids.size,
      'Total symbols': total,
      'Shortest record': lengths[n - 1],
      'Median length': (lengths[Math.floor(n / 2)] + lengths[Math.floor((n - 1) / 2)]) / 2,
      'Longest record': lengths[0],
      N50: lengths[i - 1],
      L50: i,
    },
    'Lengths include * symbols. L50 is the smallest number of longest records covering at least half of all symbols. N50 is the shortest length in that set. No identifiers or sequences are included.',
  ]
}

function delimited(delimiter: string, visit: (row: string[]) => void) {
  let row: string[] = [],
    value = '',
    quoted = false,
    closed = false,
    length = 0
  function field() {
    if (row.length >= 4096) throw Error('Use at most 4,096 columns.')
    row.push(value)
    value = ''
    closed = false
  }
  return {
    line(line: string) {
      if (!quoted && !line.length) return
      length += line.length + 1
      if (length > maxLine) throw Error('A record exceeds the supported length.')
      for (let i = 0; i < line.length; i++) {
        const c = line[i]
        if (quoted) {
          if (c !== '"') value += c
          else if (line[i + 1] === '"') {
            value += '"'
            i++
          } else {
            closed = true
            quoted = false
          }
        } else if (c === delimiter) field()
        else if (closed) throw Error('Unexpected text after a closing quote.')
        else if (c === '"') {
          if (value) throw Error('Unexpected quote inside an unquoted field.')
          quoted = true
        } else value += c
      }
      if (quoted) {
        value += '\n'
        return
      }
      field()
      visit(row)
      row = []
      length = 0
    },
    finish() {
      if (quoted) throw Error('Unclosed quoted field at the end of the file.')
    },
  }
}

// Only a named, unconditional univariate summary can take this path.
export function summaryField(question: string) {
  const q = question
    .trim()
    .replace(/[?.!]+$/, '')
    .replace(/^(?:(?:please|can you|could you) )?/i, '')
    .replace(/^(?:in|using|from|for) this table[,:]?\s+/i, '')
    .replace(/\s+(?:in|using|from|for|of) this table$/i, '')
  if (/^(?:summari[sz]e|profile) this table$/i.test(q)) return
  const match = q.match(
    /^(?:(?:(?:show|plot|draw|make|create|give me) )?(?:a |the )?(?:histogram|distribution|summary|summary statistics) (?:of|for) |(?:plot|summari[sz]e|profile) |(?:what is |what's |calculate |compute |show )?(?:the )?(?:mean|average|minimum|maximum|standard deviation) (?:of |for )?)(.{1,100})$/i,
  )
  return match?.[1].replace(/^["'`]|["'`]$/g, '').trim()
}

async function readRows(file: File, field: string | undefined, visit: (v: unknown) => void) {
  let rows = 0,
    found = false
  const name = file.name.replace(/\.gz$/i, '')
  if (/\.(json|ndjson|jsonl)$/i.test(name)) {
    const keys = new Set<string>()
    const path = field?.split('.') ?? []
    function record(item: unknown) {
      if (!item || typeof item !== 'object' || Array.isArray(item))
        throw Error('Expected a JSON object at record ' + (rows + 1) + '.')
      rows++
      for (const key of Object.keys(item)) {
        keys.add(key)
        if (keys.size > 4096) throw Error('More than 4,096 top-level JSON keys.')
      }
      if (!field) return
      let v: unknown = item
      for (const k of path) {
        if (!v || typeof v !== 'object' || Array.isArray(v) || !Object.hasOwn(v, k)) {
          visit(null)
          return
        }
        v = (v as Record<string, unknown>)[k]
      }
      found = true
      visit(v)
    }
    if (/\.json$/i.test(name)) {
      if (file.size > 16 * 1024 ** 2 || /\.gz$/i.test(file.name))
        throw Error('Use JSON Lines for compressed or large arrays.')
      let data: unknown
      try {
        data = JSON.parse(
          new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()),
        )
      } catch {
        throw Error('Could not parse this file as UTF-8 JSON.')
      }
      if (!Array.isArray(data))
        throw Error('For summary statistics, use a top-level JSON array of objects.')
      data.forEach(record)
    } else
      await lines(file, (line) => {
        if (!line.trim()) return
        let data: unknown
        try {
          data = JSON.parse(line)
        } catch {
          throw Error('Invalid JSON at record ' + (rows + 1) + '.')
        }
        record(data)
      })
    if (field && !found)
      throw Error('The requested JSON field was absent. Use the exact key or dotted path.')
    return { 'Data rows': rows, Columns: keys.size }
  }
  let headers: string[] | undefined,
    index = -1
  const parser = delimited(/\.tsv$/i.test(name) ? '\t' : ',', (row) => {
    if (!headers) {
      headers = row.map((h) => h.trim().toLowerCase())
      if (headers.some((h) => !h) || new Set(headers).size !== headers.length)
        throw Error('Choose unique, nonempty column names.')
      if (field) {
        index = headers.indexOf(field.toLowerCase())
        if (index < 0)
          throw Error(
            'No exact column match. Ask for one numeric column by name, without filters or groups.',
          )
      }
      return
    }
    if (row.length !== headers.length)
      throw Error('Field count differs at data row ' + (rows + 1) + '.')
    rows++
    if (field) visit(row[index])
  })
  await lines(file, parser.line)
  parser.finish()
  if (!headers) throw Error('No table header found.')
  return { 'Data rows': rows, Columns: (headers as string[]).length }
}

export async function scanTable(file: File, question: string): Promise<Inventory> {
  const field = summaryField(question)
  if (!field) {
    if (
      question &&
      !/^(?:(?:please )?(?:inspect|profile|describe|inventory|summari[sz]e) (?:the file )?this table|this table|(?:what are the )?dimensions (?:of|in) this table|how many (?:rows|columns|records|rows and columns)(?: are (?:there )?)? ?(?:in|does) this table(?: have)?)[?!.]*$/i.test(
        question.trim(),
      )
    )
      throw Error(
        'Ask for dimensions or a summary of one numeric field. This file cannot use the small-table models.',
      )
    return [
      'Table dimensions',
      await readRows(file, undefined, () => {}),
      'All records scanned. CSV and TSV counts exclude the header. JSON columns count distinct top-level keys.',
    ]
  }
  let n = 0,
    missing = 0,
    mean = 0,
    m2 = 0,
    min = Infinity,
    max = -Infinity
  function number(value: unknown) {
    if (
      value === null ||
      (typeof value === 'string' && /^(?:na|n\/a|null|nan|\.)?$/i.test(value.trim()))
    )
      return
    if (
      typeof value !== 'number' &&
      !(typeof value === 'string' && /^[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim()))
    )
      throw Error('This field contains nonnumeric values. No rows were silently dropped.')
    const x = Number(value)
    if (
      !Number.isFinite(x) ||
      Math.abs(x) > 1e100 ||
      (Number.isInteger(x) && !Number.isSafeInteger(x))
    )
      throw Error('Value outside the supported numeric range.')
    return x
  }
  await readRows(file, field, (value) => {
    const x = number(value)
    if (x === undefined) {
      missing++
      return
    }
    min = Math.min(x, min)
    max = Math.max(x, max)
    const d = x - mean
    mean += d / ++n
    m2 += d * (x - mean)
  })
  if (!n) throw Error('No observed numeric values for this field.')
  const bins = Array<number>(min === max ? 1 : 8).fill(0)
  const edges = Array.from({ length: 9 }, (_, i) => (i === 8 ? max : min + ((max - min) * i) / 8))
  if (min !== max && new Set(edges).size !== edges.length)
    throw Error('The range is too narrow for eight distinct intervals at browser precision.')
  if (min === max) bins[0] = n
  else
    await readRows(file, field, (value) => {
      const x = number(value)
      if (x === undefined) return
      let i = 0
      while (i < 7 && x >= edges[i + 1]) i++
      bins[i]++
    })
  const counts: Record<string, number> = {}
  const fmt = (v: number) => String(+v.toPrecision(7))
  const ticks = edges.map(String)
  bins.forEach((count, i) => {
    const label =
      min === max
        ? String(min)
        : i + 1 + '. [' + ticks[i] + ', ' + ticks[i + 1] + (i === 7 ? ']' : ')')
    counts[label] = count
  })
  return [
    'Distribution of ' + field,
    counts,
    'Observed ' +
      n +
      ' · Missing ' +
      missing +
      ' · Mean ' +
      fmt(mean) +
      ' · Sample SD ' +
      (n > 1 ? fmt(Math.sqrt(m2 / (n - 1))) : 'undefined') +
      ' · Range ' +
      String(min) +
      ' to ' +
      String(max) +
      '. All rows scanned. Missing includes absent keys, null, blanks, NA, N/A, NaN and a single dot.',
    'Histogram · records',
  ]
}
