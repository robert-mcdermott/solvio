import type { Source } from './api'
import { type CohortData, type CohortLabel, type reviewPairs } from './cohortReviews.ts'
import { type ReviewTable, studyPairs } from './reviewTable.ts'

type Judgment = CohortLabel['decision']
type Paper = { number: number; title: string; identifier: string }
type Pair = {
  key: string
  left: number
  right: number
  decision?: Judgment
  revised?: boolean
}
export type Population = {
  papers: Paper[]
  groups: { signal: string; records: number[] }[]
  pairs: Pair[]
  selection?: number[]
}

export function screeningPopulation(
  included: { pmid: string; title: string }[],
  selected: string[],
  groups: CohortData['overlaps'],
  pairs: ReturnType<typeof reviewPairs>,
): Population {
  const numbers = new Map(included.map((p, i) => [p.pmid, i + 1]))
  const refs = (ids: string[]) =>
    ids.map((id) => numbers.get(id)).filter((n): n is number => n !== undefined)
  return {
    papers: included.map((p, i) => ({
      number: i + 1,
      title: p.title,
      identifier: 'PMID ' + p.pmid,
    })),
    selection: refs(selected),
    groups: groups.map((g) => ({ signal: g.signal, records: refs(g.pmids) })),
    pairs: pairs.flatMap((p) => {
      const [left, right] = refs(p.pmids)
      if (!right) return []
      const decision = p.history[0]?.decision
      const previous = p.history[1]?.decision
      const revised =
        (decision === 'shared' && previous === 'independent') ||
        (decision === 'independent' && previous === 'shared')
      return [{ left, right, key: p.key, decision, revised }]
    }),
  }
}

export function studyPopulation(
  table: ReviewTable,
  sources: Pick<Source, 'title' | 'key'>[],
  reviews: CohortLabel[] = [],
): Population {
  // Match the saved review by PMID, never by its position in a search.
  const labels = new Map(reviews.map((r) => [Object.keys(r.passages).sort().join('-'), r.decision]))
  const papers = table.rows.map(({ source }) => ({
    number: source,
    title: sources[source - 1].title,
    identifier: sources[source - 1].key,
  }))
  const pairs = studyPairs(table).flatMap(({ pair }, i) => {
    if (pair.signal !== 'overlap') return []
    const { left, right } = pair
    const ids = [left, right].map((n) => /^PMID ([1-9][0-9]{0,10})$/.exec(sources[n - 1].key)?.[1])
    const decision = ids.every(Boolean) ? labels.get(ids.sort().join('-')) : undefined
    return [{ key: String(i), left, right, decision }]
  })
  return {
    papers,
    pairs,
    groups: table.comparison?.version === 3 ? (table.comparison.groups ?? []) : [],
  }
}

export function coordinate(left: number, right: number) {
  return left < right ? left + '-' + right : right + '-' + left
}

// A report can contain separate subgroups. Only prompt a check when all three
// pairs have explicit decisions. Never complete a triangle by inference.
export function populationView(data: Population, scope = 'all') {
  const group =
    scope === 'all'
      ? undefined
      : scope === 'selection'
        ? data.selection
        : data.groups[Number(scope)]?.records
  const filter = group && new Set(group)
  const pairs = data.pairs.filter((p) => !filter || (filter.has(p.left) && filter.has(p.right)))
  const cells = new Map(pairs.map((p) => [coordinate(p.left, p.right), p]))
  const present = new Set(pairs.flatMap((p) => [p.left, p.right]))
  const papers = data.papers.filter((p) => present.has(p.number))
  const checks = new Map<string, number[]>()
  for (const p of pairs) {
    if (p.decision !== 'independent') continue
    const bridges = papers
      .filter(
        ({ number: n }) =>
          cells.get(coordinate(p.left, n))?.decision === 'shared' &&
          cells.get(coordinate(p.right, n))?.decision === 'shared',
      )
      .map((p) => p.number)
    if (bridges.length) checks.set(p.key, bridges)
  }
  return { papers, pairs, cells, checks }
}
