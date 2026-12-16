import type { Turn } from './api'

export type PaperChoice = { source: number; pmid: string; registration: string }
export type GrantChoice = { applicationId: number; coreProject: string }

export const validCore = (value: string) => /^[A-Z0-9]{3}[A-Z]{2}[0-9]{6}$/.test(value)

// The server resolves the saved source again. No parsed trial ID is sent by the browser.
export function paperChoices(turn: Turn) {
  if (
    turn.status !== 'complete' ||
    turn.plan.registration ||
    turn.plan.reviewOf ||
    !['papers', 'research', 'deep', 'investigation'].includes(turn.mode)
  )
    return []
  const citations = new Set(
    turn.searches.filter((s) => s.kind === 'PubMed').flatMap((s) => s.citations ?? []),
  )
  return turn.sources.flatMap((paper, i): PaperChoice[] => {
    if (
      paper.kind !== 'PubMed' ||
      !citations.has(i + 1) ||
      paper.publicationAlerts?.length ||
      !/^PMID [1-9]\d{0,10}$/.test(paper.key)
    )
      return []
    const ids = new Set(
      Array.from(
        paper.excerpt.matchAll(/(?<![\p{L}\p{N}_])NCT[0-9]{8}(?![\p{L}\p{N}_])/giu),
        (match) => match[0].toUpperCase(),
      ).filter((id) => id !== 'NCT00000000'),
    )
    if (ids.size !== 1) return []
    return [{ source: i + 1, pmid: paper.key.slice(5), registration: [...ids][0] }]
  })
}

// A linked lookup is a one-off action, not a new default for future questions.
export function composerOrigin(turns: Turn[]) {
  let origin = turns.at(-1)
  for (let i = turns.length - 2; i >= 0; i--) {
    const id =
      origin?.plan.paperTrial?.turn ??
      origin?.plan.projectLink?.turn ??
      origin?.plan.fundingLinks?.turn
    if (!id) break
    if (turns[i].id === id) origin = turns[i]
  }
  return origin
}

export function evidenceLink(question: string, turn: Turn) {
  const q = question.trim().replace(/\s+/g, ' ')
  const paper = q.match(
    /^(?:please )?(?:(?:can|could) you )?(?:check|verify|compare|look up|trace) (?:the )?(?:trial registration|registration|trial|registry record)(?: (?:for|in|from|of) (?:paper|source|publication|abstract) #?(\d+))?[?.!]?$/i,
  )
  if (paper) {
    const options = paperChoices(turn).filter((p) => !paper[1] || p.source === Number(paper[1]))
    if (options.length === 1)
      return {
        source: 'ClinicalTrials.gov',
        purpose: 'PMID ' + options[0].pmid + ' · ' + options[0].registration,
        paper: options[0],
      }
  }
  const grant = q.match(
    /^(?:please )?(?:(?:can|could) you )?(?:find|show|list|get|compare|look up) (?:me )?(?:the )?(?:linked )?(?:papers|publications) (?:linked to|for|from) (?:(?:application|project|grant|award)s? )?([#A-Z0-9, &]+)[?.!]?$/i,
  )
  if (!grant || turn.status !== 'complete' || !turn.tools.includes('NIH RePORTER')) return
  const keys = grant[1]
    .toUpperCase()
    .split(/, ?(?:AND )?| (?:AND|&) /)
    .map((key) => key.replace(/^#/, ''))
  if (keys.length > 5 || keys.some((k) => !validCore(k) && !/^\d{1,11}$/.test(k))) return
  const rows =
    turn.searches[0]?.portfolio?.rows.map((r) => ({ applicationId: r.id, coreProject: r.core })) ??
    turn.sources.flatMap((s) =>
      s.award?.coreProject
        ? [{ applicationId: s.award.applicationId, coreProject: s.award.coreProject }]
        : [],
    )
  const matches: GrantChoice[] = []
  for (const key of keys) {
    const found = rows.filter(
      (r) => validCore(r.coreProject) && (String(r.applicationId) === key || r.coreProject === key),
    )
    if (found.length !== 1 || matches.some((m) => m.coreProject === found[0].coreProject)) return
    matches.push(found[0])
  }
  return {
    source: 'NIH RePORTER',
    purpose: 'Linked publications · ' + matches.map((r) => r.coreProject).join(', '),
    grants: matches,
  }
}
