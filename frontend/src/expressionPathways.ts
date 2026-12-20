import { direction, type ExpressionReport, type Filters } from './expression.ts'
import { enrich, readSets } from './locus.ts'

type Library = { source: string; sha256: string; count: number }
export type PathwaySummary = {
  library: Library
  tested: number
  totalHits: number
  background: number
  hits: number
  rows: { name: string; size: number; overlap: number; p: number; q: number }[]
}

// Restrict both arms of the contingency table to tested symbols represented
// somewhere in this library. Never start with the rendered or filtered rows.
export function expressionPathways(
  report: Pick<ExpressionReport, 'genes'>,
  filters: Filters,
  library: Library,
  sets: ReturnType<typeof readSets>,
) {
  if (library.count !== sets.length) throw Error('The installed pathway count differs.')
  const ids = new Set(sets.flatMap((s) => s.ids))
  const background = new Set<string>()
  const hits = new Set<string>()
  let totalHits = 0
  for (const gene of report.genes) {
    const hit = direction(gene, filters) !== 'Other'
    if (hit) totalHits++
    if (!ids.has(gene.name)) continue
    background.add(gene.name)
    if (hit) hits.add(gene.name)
  }
  if (!background.size)
    throw Error(
      'No tested IDs matched Reactome. Use unique human gene symbols with matching case. Probe IDs and aliases are not converted.',
    )
  if (!hits.size || hits.size === background.size)
    throw Error(
      hits.size +
        ' of ' +
        background.size +
        ' matched genes passed both cutoffs. Enrichment requires matched genes on both sides of the selection rule.',
    )
  const universe = { background, hits, regional: false }
  const all = enrich(universe, sets)
  const summary: PathwaySummary = {
    library,
    tested: report.genes.length,
    totalHits,
    background: background.size,
    hits: hits.size,
    rows: all
      .filter((r) => r.matched.length)
      .slice(0, 8)
      .map(({ name, size, matched, p, q }) => ({ name, size, overlap: matched.length, p, q })),
  }
  return { summary, universe, all }
}

export async function installedPathways() {
  const { catalog, referenceText } = await import('./referenceBundle.ts')
  return { library: catalog.pathways, sets: readSets(await referenceText('pathways')) }
}
