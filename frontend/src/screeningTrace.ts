import { csvCell } from './csv.ts'
import { hasPassage, holds, resolutions, type Branch } from './screeningCounts.ts'
import type { ReviewTable } from './reviewTable'

type Entry = {
  round: number
  title: string
  choice: string
  resolution: keyof typeof resolutions | null
}
type Paper = {
  pmid: string
  entries: Entry[]
  excluded: string | null
  hold: keyof typeof holds | null
}
export type ScreeningAudit = {
  rounds: { id: string; finalized: string }[]
  papers: Paper[]
}
export type ProjectTrace = { audit: ScreeningAudit; selected: string[] }
export type ChatTrace = {
  pmids: string[]
  sources: { title: string }[]
  inspect: (i: number) => void
}
export type Trace = ProjectTrace | ChatTrace

export function inspectable(trace: Trace, id: Branch) {
  return 'audit' in trace || id === 'selected' || id === 'covered' || id === 'missing'
}

export function disposition(paper: Paper, selected: Set<string>) {
  if (paper.excluded) return 'Excluded'
  if (paper.hold) return 'Held out'
  return selected.has(paper.pmid) ? 'Selected for synthesis' : 'Eligible, unselected'
}
export function reason(paper: Paper) {
  return paper.excluded ?? (paper.hold ? holds[paper.hold] : '')
}

export function projectRows({ audit, selected }: ProjectTrace, branch: Branch, category = '') {
  const selection = new Set(selected)
  return audit.papers.flatMap((paper) => {
    const eligible = !paper.excluded && !paper.hold
    const entries = paper.entries.map((e, i) => ({ ...e, repeat: i > 0 }))
    const row = {
      pmid: paper.pmid,
      entries,
      status: disposition(paper, selection),
      reason: reason(paper),
    }
    if (branch === 'screened' || branch === 'repeated') {
      return entries
        .filter((e) => {
          if (branch === 'repeated') return e.repeat
          if (!category) return true
          return (
            e.resolution &&
            (category === 'Decisions resolved' || resolutions[e.resolution] === category)
          )
        })
        .map((entry) => ({ ...row, entries: [entry] }))
    }
    const show =
      branch === 'distinct' ||
      (branch === 'excluded' && paper.excluded) ||
      (branch === 'held' && paper.hold) ||
      (eligible &&
        (branch === 'eligible' ||
          branch === (selection.has(paper.pmid) ? 'selected' : 'unselected')))
    return show && (!category || row.reason === category) ? [row] : []
  })
}

export function chatRows({ pmids, sources }: ChatTrace, branch: Branch, table?: ReviewTable) {
  const covered = new Set(table?.rows.filter(hasPassage).map((row) => row.source))
  return pmids.flatMap((pmid, i) => {
    const found = covered.has(i + 1)
    if (branch === 'selected' || (table && branch === (found ? 'covered' : 'missing'))) {
      return [
        { pmid, index: i, title: sources[i]?.title ?? '', covered: table ? found : undefined },
      ]
    }
    return []
  })
}

// Preserve one row per occurrence. A unique PMID can have different final
// decisions and titles in different screenings. Never export a reviewer ballot.
export function auditCsv(trace: ProjectTrace) {
  const rows = [
    [
      'Screening number',
      'Screening ID',
      'Finalized at',
      'PMID',
      'Title',
      'Occurrence',
      'Final decision',
      'Resolution category',
      'PMID disposition',
      'Exclusion or hold reason',
    ],
    ...projectRows(trace, 'screened').map(({ pmid, entries: [entry], status, reason }) => {
      const round = trace.audit.rounds[entry.round - 1]
      return [
        entry.round,
        round.id,
        round.finalized,
        pmid,
        entry.title,
        entry.repeat ? 'Repeat' : 'First',
        entry.choice,
        entry.resolution ? resolutions[entry.resolution] : 'Agreement',
        status,
        reason,
      ]
    }),
  ]
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}
