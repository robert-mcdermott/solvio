// Descriptive harmonization to study A's coded allele, never a pooled estimate.
import type { AssociationFigure, Variant } from './association.ts'
import { csvCell, csvDownload } from './csv.ts'

const complement: Record<string, string> = { A: 'T', T: 'A', C: 'G', G: 'C' }
const rs = /^rs[1-9][0-9]{0,11}$/i
export const labels = {
  direct: 'Same allele order',
  swap: 'Swapped',
  strand: 'Complemented',
  both: 'Complemented and swapped',
  invalid: 'No rsID',
  absent: 'Not in B',
  missingP: 'Missing p in B',
  position: 'Position mismatch',
  complex: 'Not a single-base pair',
  ambiguous: 'Strand ambiguous',
  mismatch: 'Incompatible alleles',
  missing: 'Missing effect',
  range: 'Reciprocal out of range',
}
export type Status = keyof typeof labels
export type Pair = { status: Status; aligned?: number; direction?: 'same' | 'opposite' | 'neutral' }
export function align(a: Variant, b: Variant, measure: 'OR' | 'beta'): Pair {
  if (a.chr !== b.chr || a.bp !== b.bp) return { status: 'position' }
  if ([a.ea, a.other, b.ea, b.other].some((x) => x.length !== 1)) return { status: 'complex' }
  if (complement[a.ea] === a.other || complement[b.ea] === b.other) return { status: 'ambiguous' }
  let status: Status
  if (a.ea === b.ea && a.other === b.other) status = 'direct'
  else if (a.ea === b.other && a.other === b.ea) status = 'swap'
  else if (a.ea === complement[b.ea] && a.other === complement[b.other]) status = 'strand'
  else if (a.ea === complement[b.other] && a.other === complement[b.ea]) status = 'both'
  else return { status: 'mismatch' }
  if (a.effect === null || b.effect === null) return { status: 'missing' }
  const flip = status === 'swap' || status === 'both'
  const aligned = !flip ? b.effect : measure === 'OR' ? 1 / b.effect : -b.effect
  if (!Number.isFinite(aligned)) return { status: 'range' }
  const zero = measure === 'OR' ? 1 : 0
  const direction =
    a.effect === zero || aligned === zero
      ? 'neutral'
      : a.effect > zero === aligned > zero
        ? 'same'
        : 'opposite'
  return { status, aligned, direction }
}
export function harmonize(a: AssociationFigure, b: AssociationFigure, missingB: string[]) {
  if (a.build !== b.build)
    throw Error('The genome builds differ. No coordinate conversion is performed.')
  if (a.measure === 'none' || a.measure !== b.measure)
    throw Error('Use the same estimate scale in both studies.')
  const measure = a.measure
  const index = new Map<string, Variant | null>()
  for (const v of b.variants) index.set(v.name.toLowerCase(), v)
  for (const id of missingB) index.set(id.toLowerCase(), null)
  const summary = {
    totalB: b.total,
    missingB: missingB.length,
    regionalB: !!b.regional,
    counts: {} as Partial<Record<Status, number>>,
    same: 0,
    opposite: 0,
    neutral: 0,
  }
  function match(v: Variant): Pair & { original?: Variant } {
    if (!rs.test(v.name)) return { status: 'invalid' }
    const other = index.get(v.name.toLowerCase())
    if (!other) return { status: other === null ? 'missingP' : 'absent' }
    return { ...align(v, other, measure), original: other }
  }
  for (const v of a.variants) {
    const { status, direction } = match(v)
    summary.counts[status] = (summary.counts[status] ?? 0) + 1
    if (direction) summary[direction]++
  }
  function exportPairs() {
    return csvDownload(a.tested, (start, end) => {
      const rows = start
        ? []
        : [
            [
              'ID',
              'Build',
              'Measure',
              'A chr',
              'A position',
              'A EA',
              'A other',
              'A estimate',
              'A p',
              'B chr',
              'B position',
              'B EA',
              'B other',
              'B estimate',
              'B p',
              'Alignment',
              'B aligned to A',
              'Direction',
            ]
              .map(csvCell)
              .join(','),
          ]
      for (const v of a.variants.slice(start, end)) {
        const { status, original: w, aligned, direction } = match(v)
        rows.push(
          [
            v.name,
            a.build,
            measure,
            v.chr,
            v.bp,
            v.ea,
            v.other,
            v.effect,
            v.p,
            w?.chr,
            w?.bp,
            w?.ea,
            w?.other,
            w?.effect,
            w?.p,
            labels[status],
            aligned,
            direction,
          ]
            .map((x) => csvCell(x ?? null))
            .join(','),
        )
      }
      return rows.join('\r\n')
    })
  }
  return { summary, match, exportPairs }
}
export type Comparison = ReturnType<typeof harmonize>
export function comparisonSummary(c: Comparison['summary']) {
  return (
    c.same +
    c.opposite +
    c.neutral +
    ' aligned · ' +
    c.same +
    ' same direction · ' +
    c.opposite +
    ' opposite · ' +
    c.neutral +
    ' at the null'
  )
}
