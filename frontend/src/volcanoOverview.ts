import { direction, type Filters, type Gene } from './expression.ts'

// Fixed grid for saved views only. The full table and the original SVG always
// use exact coordinates. Each feature belongs to exactly one layer.
export const columns = 96
export const rows = 48
type Bin = [cell: number, other: number, lower: number, higher: number]
export type Overview = { tested: number; extent: number; bins: Bin[] }
export const negLog = (p: number) => -Math.log10(Math.max(p, 1e-300))
export const yLimit = (first: number, alpha: number) =>
  Math.max(2, Math.ceil(Math.max(negLog(alpha), negLog(first)) * 1.14))
export const xLimit = (genes: Pick<Gene, 'effect'>[]) =>
  Math.max(1, Math.ceil(genes.reduce((v, g) => Math.max(v, Math.abs(g.effect)), 0) * 1.14))

export function compactVolcano(genes: Gene[], filters: Filters, selected: Gene) {
  const extent = xLimit(genes)
  const ceiling = yLimit(genes[0].adjusted, filters.alpha)
  const bins = new Map<number, Bin>()
  const retained = genes.slice(0, 128)
  if (!retained.includes(selected)) retained.push(selected)
  for (let i = 128; i < genes.length; i++) {
    const gene = genes[i]
    if (gene === selected) continue
    const raw = Math.floor((columns * (1 + gene.effect / extent)) / 2)
    const col = gene.effect < 0 ? Math.min(raw, columns / 2 - 1) : raw
    const row = Math.floor((rows * negLog(gene.adjusted)) / ceiling)
    const cell = row * columns + col
    const bin: Bin = bins.get(cell) ?? [cell, 0, 0, 0]
    const group = direction(gene, filters)
    bin[group === 'Other' ? 1 : group === 'Lower' ? 2 : 3]++
    bins.set(cell, bin)
  }
  return { retained, overview: { tested: genes.length, extent, bins: [...bins.values()] } }
}
