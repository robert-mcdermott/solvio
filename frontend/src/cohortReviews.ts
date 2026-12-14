export const decisions = {
  shared: 'Shared participants',
  independent: 'Independent groups',
  uncertain: 'Uncertain',
}
export type CohortLabel = {
  decision: keyof typeof decisions
  passages: Record<string, number>
  revision: number
  created: string
}
export type Assessment = CohortLabel & { reviewer: string; rationale: string }
export type ReviewState = { version: string; cohortReviews: Assessment[] }
export type CohortData = ReviewState & {
  overlaps: { signal: string; pmids: string[] }[]
  cohortPassages: Record<string, string[]>
}

function pairKey(pmids: string[]) {
  return [...pmids].sort().join('-')
}

export function reviewPairs(data: CohortData) {
  const pairs = new Map<
    string,
    { key: string; pmids: string[]; signals: string[]; history: Assessment[] }
  >()
  for (const { pmids, signal } of data.overlaps) {
    for (let i = 0; i < pmids.length; i++) {
      for (let j = i + 1; j < pmids.length; j++) {
        const ids = [pmids[i], pmids[j]]
        const key = pairKey(ids)
        const pair = pairs.get(key) ?? {
          key,
          pmids: ids,
          signals: [] as string[],
          history: [] as Assessment[],
        }
        pair.signals.push(signal)
        pairs.set(key, pair)
      }
    }
  }
  for (const review of data.cohortReviews) {
    pairs.get(pairKey(Object.keys(review.passages)))?.history.push(review)
  }
  return [...pairs.values()]
}

export function assessmentLines(reviews?: CohortLabel[]) {
  return (reviews ?? []).map(
    (r) =>
      decisions[r.decision] +
      ' · ' +
      Object.entries(r.passages)
        .map(([pmid, n]) => 'PMID ' + pmid + ' §' + n)
        .join(' and ') +
      ' · Revision ' +
      r.revision +
      ' · ' +
      r.created,
  )
}
