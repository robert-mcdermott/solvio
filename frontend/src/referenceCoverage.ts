import type { Bibliography, Turn } from './api'
import { csvCell } from './csv.ts'
import { alertLabels } from './publications.ts'

type Row = Bibliography['rows'][number]
export type Inventory = { turn: Turn; records: Map<string, Row> }

export function parseReferences(text: string) {
  const ids = new Set<string>()
  let duplicates = 0
  if (text.length > 16000) return { error: 'Use up to 500 PMIDs in 16,000 characters.' }
  const input = text.trim().replace(/\bPMID[ \t]*:[ \t]*(?=[1-9])/gi, '')
  if (input) {
    for (const token of input.split(/[\s,;]+/).filter(Boolean)) {
      if (!/^[1-9][0-9]{0,10}$/.test(token))
        return { error: 'Use PMIDs only. Check for labels, links, leading zeros or other text.' }
      if (ids.has(token)) duplicates++
      ids.add(token)
      if (ids.size > 500) return { error: 'Use up to 500 distinct PMIDs at a time.' }
    }
    if (!ids.size) return { error: 'Enter at least one PMID.' }
  }
  return { ids: [...ids], duplicates }
}

// Compare complete saved inventories, including true zero-result searches.
// Never turn a count-only, interrupted or inconsistent result into apparent misses.
export function inventoryFor(turn: Turn): Inventory | undefined {
  const search = turn.searches[0]
  const data = search?.bibliography
  if (
    turn.status !== 'complete' ||
    turn.plan.reviewOf ||
    !turn.plan.bibliography ||
    turn.searches.length !== 1 ||
    search?.kind !== 'PubMed' ||
    search.error ||
    !data ||
    data.countOnly ||
    search.count !== data.rows.length
  )
    return
  const records = new Map<string, Row>()
  for (const row of data.rows) {
    if (!/^[1-9][0-9]{0,10}$/.test(row.pmid) || records.has(row.pmid)) return
    records.set(row.pmid, row)
  }
  if (data.rows.filter((r) => !r.excluded).length !== search.kept) return
  return { turn, records }
}

function disposition(record?: Row) {
  if (!record) return 'Absent'
  if (record.excluded) return record.exclusion || 'Excluded by metadata'
  const notes = [
    ...record.alerts.map((a) => alertLabels[a.kind]),
    ...(record.abstract ? [] : ['No abstract']),
  ]
  return notes.length ? 'Retained · ' + notes.join(', ') : 'Retained'
}

export function referenceCoverage(ids: string[], inventories: Inventory[]) {
  const counts = inventories.map(() => ({ hits: 0, unique: 0 }))
  const rows = ids.map((pmid) => {
    const records = inventories.map((inv) => inv.records.get(pmid))
    const found = records.filter((r): r is Row => !!r)
    records.forEach((r, i) => {
      if (!r) return
      counts[i].hits++
      if (found.length === 1) counts[i].unique++
    })
    const retained = found.some((r) => !r.excluded)
    const status = !found.length
      ? 'Absent'
      : !retained
        ? 'Excluded everywhere found'
        : found.some((r) => r.excluded)
          ? 'Mixed retention'
          : 'Retained'
    return { pmid, status, retained, results: records.map(disposition) }
  })
  return {
    rows,
    counts,
    hits: rows.filter((r) => r.status !== 'Absent').length,
    retained: rows.filter((r) => r.retained).length,
    missing: rows.filter((r) => r.status === 'Absent').map((r) => r.pmid),
  }
}

export function referenceCsv(ids: string[], inventories: Inventory[]) {
  const { rows } = referenceCoverage(ids, inventories)
  const lines = [
    [
      'Reference PMID',
      'Across searches',
      'Inventory run',
      'Retrieved UTC',
      'PubMed query',
      'Priority phrases',
      'Flag phrases',
      'Result',
      'Title',
      'Phrase group',
    ],
  ]
  for (const row of rows) {
    inventories.forEach(({ turn, records }, i) => {
      const search = turn.searches[0]
      const screen = turn.plan.bibliography?.screen
      const record = records.get(row.pmid)
      lines.push([
        row.pmid,
        row.status,
        turn.id,
        search.time,
        search.query,
        screen?.priority ?? '',
        screen?.flag ?? '',
        row.results[i],
        record?.title ?? '',
        record?.triage?.group ?? '',
      ])
    })
  }
  return lines.map((row) => row.map(csvCell).join(',')).join('\r\n') + '\r\n'
}

export type ScreeningSet = {
  papers: { pmid: string }[]
  conflicts: { pmid: string }[]
  excludedPmids: string[]
}

export function screeningCoverage(ids: string[], pool: ScreeningSet, selected: string[]) {
  const status = new Map<string, string>()
  for (const id of pool.excludedPmids) status.set(id, 'Excluded')
  for (const p of pool.conflicts) status.set(p.pmid, 'Held out')
  for (const p of pool.papers)
    status.set(p.pmid, selected.includes(p.pmid) ? 'Selected' : 'Eligible, unselected')
  return ids.map((pmid) => ({ pmid, status: status.get(pmid) ?? 'Outside screenings' }))
}
