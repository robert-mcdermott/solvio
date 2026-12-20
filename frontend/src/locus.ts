import { lengths, threshold, type AssociationFigure, type Build } from './association.ts'
import { adjustP } from './expressionStats.ts'
import { csvCell, csvDownload } from './csv.ts'
import type { Dataset } from './dataset'

export function region(f: AssociationFigure, index: number, flank: number) {
  const { chr, bp } = f.variants[index]
  const start = Math.max(1, bp - flank),
    end = Math.min(lengths[f.build][chr - 1], bp + flank)
  const indices: number[] = []
  f.variants.forEach((v, i) => {
    if (v.chr === chr && v.bp >= start && v.bp <= end) indices.push(i)
  })
  return { chr, start, end, indices }
}

type Gene = { symbol: string; chr: number; start: number; end: number }
const geneId = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/
export function readGenes(table: Pick<Dataset, 'columns' | 'rows'>, build: Build): Gene[] {
  const header = table.columns.map((c) => c.toLowerCase())
  const cols = ['gene', 'chromosome', 'start', 'end', 'build'].map((c) => header.indexOf(c))
  if (cols.includes(-1) || new Set(header).size !== header.length)
    throw Error('Include gene, chromosome, start, end and build columns.')
  const seen = new Set<string>()
  return table.rows.map((r, i) => {
    const [symbol, c, a, b, assembly] = cols.map((j) => r[j])
    const label = c.toUpperCase().replace(/^CHR/, '')
    const chr = label === 'X' ? 23 : label === 'Y' ? 24 : /^\d+$/.test(label) ? +label : 0
    if (assembly !== build)
      throw Error(
        'Gene row ' + (i + 1) + ' must use ' + build + '. No build conversion is performed.',
      )
    if (
      !geneId.test(symbol) ||
      seen.has(symbol) ||
      chr < 1 ||
      chr > 24 ||
      !/^\d+$/.test(a) ||
      !/^\d+$/.test(b) ||
      +a < 1 ||
      +a > +b ||
      +b > lengths[build][chr - 1]
    )
      throw Error(
        'Gene row ' +
          (i + 1) +
          ' needs a unique gene ID and valid one-based inclusive coordinates.',
      )
    seen.add(symbol)
    return { symbol, chr, start: +a, end: +b }
  })
}

export function annotate(f: AssociationFigure, genes: Gene[]) {
  if (f.tested !== f.variants.length)
    throw Error('Reopen the original table to annotate every observed test.')
  const byChr = new Map<number, number[]>()
  const names = f.variants.map((v, i) => {
    if (!byChr.has(v.chr)) byChr.set(v.chr, [])
    byChr.get(v.chr)!.push(i)
    return [] as string[]
  })
  for (const indices of byChr.values()) indices.sort((a, b) => f.variants[a].bp - f.variants[b].bp)
  const background = new Set<string>(),
    hits = new Set<string>()
  let overlaps = 0
  for (const g of genes) {
    const order = byChr.get(g.chr) ?? []
    let lo = 0,
      hi = order.length
    while (lo < hi) {
      const mid = (lo + hi) >>> 1
      if (f.variants[order[mid]].bp < g.start) lo = mid + 1
      else hi = mid
    }
    for (let j = lo; j < order.length; j++) {
      const i = order[j],
        v = f.variants[i]
      if (v.bp > g.end) break
      if (++overlaps > 2000000) throw Error('Too many overlaps. Check the gene coordinates.')
      names[i].push(g.symbol)
      background.add(g.symbol)
      if (!f.regional && v.p <= threshold(f.total)) hits.add(g.symbol)
    }
  }
  if (!background.size)
    throw Error('No overlapping positions. Check the build and annotation coverage.')
  return {
    genes,
    names,
    background,
    hits,
    mapped: names.filter((n) => n.length).length,
    regional: !!f.regional,
  }
}
export type Annotation = ReturnType<typeof annotate>
export function readSets(text: string) {
  if (!text.trim() || text.length > 8 * 1024 * 1024)
    throw Error('Use a nonempty GMT file up to 8 MiB.')
  const names = new Set<string>()
  return text
    .replace(/^\uFEFF/, '')
    .trimEnd()
    .split(/\r?\n/)
    .map((line, i) => {
      const [name, , ...ids] = line.split('\t').map((s) => s.trim())
      if (
        i >= 5000 ||
        !name ||
        name.length > 180 ||
        names.has(name) ||
        /[\p{Cc}\p{Cf}]/u.test(name) ||
        !ids.length ||
        !ids.every((id) => geneId.test(id))
      )
        throw Error(
          'Check GMT row ' +
            (i + 1) +
            '. Use up to 5,000 unique set names, each with a description and gene IDs separated by tabs.',
        )
      names.add(name)
      return { name, ids: [...new Set(ids)] }
    })
}

// Upper tail of a hypergeometric draw without replacement. Accumulate
// log probabilities to avoid computing enormous binomial coefficients.
type Universe = Pick<Annotation, 'background' | 'hits' | 'regional'>
export function enrich(a: Universe, sets: ReturnType<typeof readSets>) {
  const N = a.background.size,
    n = a.hits.size
  if (a.regional) throw Error('Enrichment requires the full test set.')
  if (!n || n === N)
    throw Error('Enrichment needs both hit and non-hit genes in the mapped background.')
  const logFact = [0]
  for (let i = 1; i <= N; i++) logFact[i] = logFact[i - 1] + Math.log(i)
  const choose = (x: number, y: number) => logFact[x] - logFact[y] - logFact[x - y]
  function tail(K: number, k: number) {
    if (k <= Math.max(0, n + K - N)) return 1
    let p = 0
    for (let j = k; j <= Math.min(n, K); j++)
      p += Math.exp(choose(K, j) + choose(N - K, n - j) - choose(N, n))
    if (p < 1e-300)
      throw Error(
        'Tail probability below the supported precision. Use a dedicated enrichment tool.',
      )
    return Math.min(1, p)
  }
  const results = sets.map(({ name, ids }) => {
    const matched = ids.filter((id) => a.hits.has(id))
    const size = ids.filter((id) => a.background.has(id)).length
    return { name, matched, size, original: ids.length, p: tail(size, matched.length) }
  })
  if (!results.some((r) => r.size))
    throw Error('No gene IDs match the pathway library. Check the ID system and case.')
  const q = adjustP(
    results.map((r) => r.p),
    'BH',
  )
  return results.map((r, i) => ({ ...r, q: q[i] })).sort((a, b) => a.p - b.p)
}
export type Pathways = ReturnType<typeof enrich>
export function geneExport(f: AssociationFigure, a: Annotation) {
  return csvDownload(f.variants.length, (start, end) => geneCSV(f, a, start, end))
}
export function geneCSV(f: AssociationFigure, a: Annotation, start = 0, end = f.variants.length) {
  return [
    ['ID', 'Build', 'Chromosome', 'Position', 'P', 'Overlapping genes'],
    ...f.variants
      .slice(start, end)
      .map((v, i) => [v.name, f.build, v.chr, v.bp, v.p, a.names[start + i].join(' ')]),
  ]
    .slice(start ? 1 : 0)
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}
export function pathwayCSV(a: Universe, rows: Pathways) {
  return [
    [
      'Set',
      'Library size',
      'Mapped size',
      'Background',
      'Hit genes',
      'Overlap',
      'Upper tail p',
      'BH adjusted p',
      'Overlapping hits',
    ],
    ...rows.map((r) => [
      r.name,
      r.original,
      r.size,
      a.background.size,
      a.hits.size,
      r.matched.length,
      r.p,
      r.q,
      r.matched.join(' '),
    ]),
  ]
    .map((row) => row.map(csvCell).join(','))
    .join('\r\n')
}
