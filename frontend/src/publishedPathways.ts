import type { PathwayEstimate, PublishedRow, Source } from './api'

export type Observation = {
  point?: string
  ref: number
  paper: string
  group: string
  value: number
  low?: number
  high?: number
  printed: string
  detail: string
}
export type Panel = {
  name: string
  scale: 'score' | 'ratio'
  table: boolean
  rows: Observation[]
}
type Topic = { name: string; tableRows?: PublishedRow[]; estimates?: PathwayEstimate[] }
const parse = (s: string) => Number(s.replaceAll('−', '-'))

// A matched pathway label alone cannot align libraries, endpoints or measures.
export function pathwayPanels(topic: Topic, sources: Pick<Source, 'pmid' | 'key'>[]) {
  const panels = new Map<string, Panel>()
  function add(name: string, scale: Panel['scale'], table: boolean, row: Observation) {
    if (!Number.isFinite(row.value) || !sources[row.ref - 1]) return
    const key = JSON.stringify([name, scale, table])
    const panel = panels.get(key) ?? { name, scale, table, rows: [] as Observation[] }
    panel.rows.push(row)
    panels.set(key, panel)
  }
  for (const r of topic.tableRows ?? []) {
    const source = sources[r.ref - 1]
    if (source?.key !== r.pmcid || source.pmid !== r.pmid) continue
    add(r.geneSet, 'score', true, {
      point: r.point,
      ref: r.ref,
      paper: 'PMID ' + r.pmid,
      group: r.group || r.table + ' · row ' + r.row,
      value: parse(r.score),
      printed: r.score + '  ·  FDR ' + r.fdr,
      detail: [
        r.pmcid,
        r.table + ' row ' + r.row,
        r.caption,
        r.group,
        r.geneSet,
        'NES ' + r.score,
        'FDR ' + r.fdr,
      ]
        .filter(Boolean)
        .join(' · '),
    })
  }
  for (const r of topic.estimates ?? []) {
    const source = sources[r.ref - 1]
    if (!source || !r.value) continue
    const base = {
      point: r.point,
      ref: r.ref,
      paper: source.pmid ? 'PMID ' + source.pmid : source.key,
      group: r.contrast || 'Check reference group',
      value: parse(r.value),
      detail: r.quote,
    }
    if (r.measure === 'NES') {
      add(topic.name, 'score', false, { ...base, printed: r.label.split('NES ').pop()! })
    } else if (r.low && r.high && r.endpoint && r.level) {
      const low = parse(r.low),
        high = parse(r.high)
      if (!(0 < low && low <= base.value && base.value <= high && Number.isFinite(high))) continue
      const adjustment = r.adjusted ? 'Adjusted ' : ''
      add(topic.name + ' · ' + adjustment + r.measure + ' · ' + r.endpoint, 'ratio', false, {
        ...base,
        low,
        high,
        printed: r.value + '  [' + r.low + '–' + r.high + '] ' + r.level + '%',
      })
    }
  }
  return [...panels.values()].filter((p) => p.table || p.rows.length > 1)
}

export function axis({ rows, scale }: Panel) {
  const log = scale === 'ratio'
  const transform = (n: number) => (log ? Math.log(n) : n)
  const max = Math.max(
    ...rows.flatMap((r) => [
      Math.abs(transform(r.low ?? r.value)),
      Math.abs(transform(r.high ?? r.value)),
    ]),
  )
  const extent = log ? Math.max(Math.log(1.25), max) : Math.max(1, Math.ceil(max))
  const position = (n: number) => 337 + (122 * transform(n)) / extent
  const ticks = [-1, 0, 1].map((d) => ({
    x: 337 + 122 * d,
    label: String(Number((log ? Math.exp(d * extent) : d * extent).toPrecision(3))),
  }))
  return { position, ticks }
}
