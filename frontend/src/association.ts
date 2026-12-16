import type { Dataset } from './dataset'
import { csvCell, csvDownload } from './csv.ts'
import { isMissing, measurement } from './descriptive.ts'

// UCSC hg19 / hg38 primary nuclear chromosomes in 1–22, X, Y order.
import lengths from '../../solvio/chromosome_lengths.json' with { type: 'json' }
export { lengths }
export type Build = keyof typeof lengths
export const chrLabel = (n: number) => (n === 23 ? 'X' : n === 24 ? 'Y' : String(n))
export const fields = {
  chr: ['Chromosome', 'chromosome', 'chr', 'chrom', '#chrom'],
  bp: ['Position (1-based)', 'base_pair_location', 'position', 'bp', 'pos'],
  p: ['Raw p-value', 'p_value', 'p', 'pval', 'pvalue', 'p_value_raw'],
  id: ['Variant ID', 'rsid', 'variant_id', 'snp', 'id', 'markername'],
  ea: ['Effect allele', 'effect_allele', 'ea', 'a1'],
  other: ['Other allele', 'other_allele', 'nea', 'a2'],
  effect: ['Estimate', 'beta', 'odds_ratio', 'or'],
  n: ['Sample size', 'n', 'sample_size', 'n_total'],
}
export type Field = keyof typeof fields
export const keys = Object.keys(fields) as Field[]
export type Mapping = Record<Field, number>
export function suggestColumns(table: Dataset) {
  const names = table.columns.map((c) => c.toLowerCase().replace(/[ -]/g, '_'))
  return Object.fromEntries(
    keys.map((key) => [
      key,
      fields[key]
        .slice(1)
        .map((s) => names.indexOf(s))
        .find((i) => i !== -1) ?? -1,
    ]),
  ) as Mapping
}
export type Variant = {
  name: string
  chr: number
  bp: number
  p: number
  rank: number
  ea: string
  other: string
  effect: number | null
  n: number | null
}
export type AssociationFigure = {
  kind: 'association'
  regional?: true
  build: Build
  measure: 'beta' | 'OR' | 'none'
  tested: number
  total: number
  initial: number
  variants: Variant[]
}
export const threshold = (total: number) => 0.05 / total
export const expected = (rank: number, tested: number) => -Math.log10((rank - 0.5) / tested)
export const score = (p: number) => -Math.log10(p)
const decimal = /^(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/
function integer(value: string) {
  return /^\d+$/.test(value) && Number.isSafeInteger(+value) && +value > 0 ? +value : 0
}

export function regionalExtract(table: Dataset) {
  return table.columns.some(
    (c, i) =>
      c.toLowerCase() === 'scope' && table.rows.some((r) => /^regional extract$/i.test(r[i])),
  )
}
export function analyzeAssociations(
  table: Dataset,
  columns: Mapping,
  build: Build,
  measure: AssociationFigure['measure'],
  regional = false,
) {
  if (!Object.hasOwn(lengths, build)) throw Error('Choose the reference genome build.')
  const chosen = keys.map((k) => columns[k]).filter((i) => i !== -1)
  if (
    ['bp', 'chr', 'p'].some((k) => columns[k as Field] === -1) ||
    chosen.some((i) => !table.columns[i]) ||
    new Set(chosen).size !== chosen.length
  )
    throw Error('Map chromosome, position and raw p-value. Use a different column for each field.')
  if (
    (columns.ea === -1) !== (columns.other === -1) ||
    (columns.effect !== -1 && (columns.ea === -1 || measure === 'none'))
  )
    throw Error(
      'Include both allele columns for an estimate, or ignore the estimate and both alleles.',
    )
  const statistic = table.columns[columns.effect]?.toLowerCase().replace(/[ -]/g, '_')
  if (
    (statistic === 'beta' && measure !== 'beta') ||
    (['or', 'odds_ratio'].includes(statistic) && measure !== 'OR')
  )
    throw Error('The estimate scale disagrees with the column label.')
  if (/adjusted|padj|p_adj|fdr|log|bonferroni|q_value/i.test(table.columns[columns.p]))
    throw Error('Select the raw p-value column, without adjustment or transformation.')
  if (!regional && regionalExtract(table))
    throw Error('This file is marked as a regional extract. Change Test scope before plotting.')
  const builds = table.columns.flatMap((c, i) =>
    /^(?:genome[ _-]?)?(?:build|assembly|reference_genome)$/i.test(c) ? [i] : [],
  )
  const names = new Set<string>(),
    loci = new Set<string>()
  const variants: Variant[] = []
  const missing: string[] = []
  for (const [index, row] of table.rows.entries()) {
    function problem(reason: string): never {
      throw Error('Data row ' + (index + 1) + ' · ' + reason)
    }
    for (const i of builds)
      if (
        ![build.toLowerCase(), build === 'GRCh37' ? 'hg19' : 'hg38'].includes(row[i].toLowerCase())
      )
        problem('Check the genome build. Every row must match ' + build + '.')
    const label = row[columns.chr].toUpperCase().replace(/^CHR/, '')
    const chr = label === 'X' ? 23 : label === 'Y' ? 24 : integer(label)
    const bp = integer(row[columns.bp])
    if (!chr || chr > 24 || !bp || bp > lengths[build][chr - 1])
      problem('Use chromosomes 1–22, X or Y and a valid 1-based position for ' + build + '.')
    const ea = row[columns.ea]?.toUpperCase() ?? ''
    const other = row[columns.other]?.toUpperCase() ?? ''
    if (columns.ea !== -1 && (ea === other || ![ea, other].every((s) => /^[ACGT]{1,20}$/.test(s))))
      problem('Check the two distinct allele labels (A, C, G or T, up to 20 letters).')
    const locus = chrLabel(chr) + ':' + bp + (ea ? ':' + [ea, other].sort().join(':') : '')
    const name = columns.id === -1 ? locus : row[columns.id]
    if (
      !/^[a-zA-Z0-9_.:-]{1,80}$/.test(name) ||
      isMissing(name, 'common') ||
      name === '.' ||
      names.has(name.toLowerCase()) ||
      loci.has(locus)
    )
      problem('Provide unique variant IDs and loci. Check duplicates and reversed alleles.')
    names.add(name.toLowerCase())
    loci.add(locus)
    const raw = row[columns.p]
    if (isMissing(raw, 'common')) {
      missing.push(name)
      continue
    }
    const p = Number(raw)
    if (!decimal.test(raw) || p < 1e-300 || p > 1)
      problem(
        'Use untransformed p-values from 1e-300 to 1. Zero or rounded bounds cannot be plotted.',
      )
    const n =
      columns.n === -1 || isMissing(row[columns.n], 'common') ? null : integer(row[columns.n])
    if (n === 0) problem('Sample sizes must be positive integers.')
    const effect =
      columns.effect === -1 || isMissing(row[columns.effect], 'common')
        ? null
        : measurement(row[columns.effect])
    if (
      columns.effect !== -1 &&
      !isMissing(row[columns.effect], 'common') &&
      (effect === null || (measure === 'OR' && effect <= 0))
    )
      problem('Check the effect estimate. Odds ratios must be positive.')
    variants.push({ name, chr, bp, p, ea, other, effect, n, rank: 0 })
  }
  if (variants.length < 2) throw Error('At least two observed association tests are required.')
  variants.sort((a, b) => a.p - b.p)
  variants.forEach((v, i) => {
    v.rank = i + 1
  })
  const figure: AssociationFigure = {
    kind: 'association',
    ...(regional ? { regional: true as const } : {}),
    build,
    measure: columns.effect === -1 ? 'none' : measure,
    variants,
    total: table.rows.length,
    tested: variants.length,
    initial: 0,
  }
  return { figure, missing }
}

// Keep the strongest ranks and an evenly spaced view of remaining ranks.
// Q–Q coordinates always refer to the *original* observed distribution.
export function associationSnapshot(f: AssociationFigure, index: number): AssociationFigure {
  if (f.tested <= 600) return { ...f, initial: index }
  const indices = new Set(Array.from({ length: 50 }, (_, i) => i))
  for (let i = 0; i < 549; i++) indices.add(50 + Math.round((i * (f.tested - 51)) / 548))
  indices.add(index)
  const sorted = [...indices].sort((a, b) => a - b)
  return { ...f, initial: sorted.indexOf(index), variants: sorted.map((i) => f.variants[i]) }
}
export function variantDetail(f: AssociationFigure, v: Variant) {
  return [
    f.build + ' · ' + chrLabel(v.chr) + ':' + v.bp,
    ...(f.regional ? ['regional extract only'] : []),
    'p ' + v.p,
    'rank ' + v.rank + ' of ' + f.tested,
    v.ea ? 'effect allele ' + v.ea + ' vs ' + v.other : 'alleles unavailable',
    v.effect !== null ? f.measure + ' ' + v.effect : 'estimate unavailable',
    v.n ? 'n ' + v.n : 'n unavailable',
  ].join(' · ')
}
export function associationExport(f: AssociationFigure, missing: string[]) {
  return csvDownload(f.variants.length + missing.length, (start, end) =>
    associationCSV(f, missing, start, end),
  )
}
export function associationCSV(
  f: AssociationFigure,
  missing: string[],
  start = 0,
  end = f.variants.length + missing.length,
) {
  return [
    [
      'ID',
      'Build',
      'Chromosome',
      'Position',
      'P',
      'Rank',
      'Observed -log10 P',
      'Expected -log10 P',
      'Effect allele',
      'Other allele',
      'Measure',
      'Estimate',
      'N',
      'Bonferroni cutoff',
      'Excluded',
      'Scope',
    ],
    ...f.variants
      .slice(start, end)
      .map((v) => [
        v.name,
        f.build,
        chrLabel(v.chr),
        v.bp,
        v.p,
        v.rank,
        score(v.p),
        expected(v.rank, f.tested),
        v.ea,
        v.other,
        f.measure,
        v.effect,
        v.n,
        f.regional ? null : threshold(f.total),
        '',
      ]),
    ...missing
      .slice(Math.max(0, start - f.variants.length), Math.max(0, end - f.variants.length))
      .map((name) => [name, f.build, ...Array(12).fill(null), 'Missing p']),
  ]
    .slice(start ? 1 : 0)
    .map((row, i) =>
      (start || i ? [...row, f.regional ? 'Regional extract' : 'Full test set'] : row)
        .map(csvCell)
        .join(','),
    )
    .join('\r\n')
}
function example() {
  let seed = 4823
  function random() {
    seed = (seed * 16807) % 2147483647
    return seed / 2147483647
  }
  return [
    'variant_id,chromosome,base_pair_location,p_value,effect_allele,other_allele,beta,n,build',
    ...Array.from({ length: 600 }, (_, i) => {
      const chr = 1 + Math.floor(i / 50),
        bp = Math.round((((i % 50) + random()) * lengths.GRCh38[chr - 1]) / 50)
      const peak = Math.min(Math.abs(i - 129), Math.abs(i - 428))
      const p = peak < 4 ? 10 ** (-7 + peak * 1.5 + random()) : random()
      return [
        'SIM-' + (i + 1),
        chr,
        bp,
        p.toPrecision(6),
        'A',
        'G',
        ((i < 250 ? 1 : -1) * Math.sqrt(-Math.log(p)) * 0.016).toFixed(4),
        8400,
        'GRCh38',
      ].join(',')
    }),
  ].join('\n')
}
export const associationExample = example()
