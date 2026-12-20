import type { Comparison } from './expressionComparison.ts'
import { conceptError } from './followup.ts'
import type { Turn } from './api'

export type CohortBrief = {
  inputs: string[]
  results: string
  discussion: string
  topics: { label: string; detail: string }[]
}

export type DiscussionAction = {
  model: string
  service: string
  submit: (comparison: ReturnType<typeof comparisonBrief>, terms: string[]) => Promise<boolean>
}

// Use library labels only. Never derive a public term from uploaded gene IDs or file names.
export function discussionTopics(data: Comparison) {
  if (data.design.synthetic) return []
  const mixed = new Set(
    data.shared.filter((g) => g.status === 'Mixed directions').map((g) => g.name),
  )
  const candidates = data.paths.flatMap((p) => {
    const [id, name] = p.name.split(' · ')
    if (
      !p.covered ||
      !name ||
      !/^[\p{L}\p{N}_ +\-]{1,55}$/u.test(name) ||
      !/[a-z]/i.test(name) ||
      /\b(?:and|or|not|pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(name)
    )
      return []
    const opposing = p.values[0].matched.filter((g) => mixed.has(g)).length
    if (!opposing && !p.passing) return []
    const reason = opposing
      ? 'Mixed gene directions'
      : p.passing < p.values.length
        ? 'Different threshold calls'
        : 'Shared enrichment'
    return [
      {
        name,
        reason,
        summary: {
          id,
          passing: p.values.map((v) => v.q <= 0.05),
          shared: p.sharedHits,
          mixed: opposing,
        },
      },
    ]
  })
  // Reserve space for each type of evidence before filling remaining slots by rank.
  const priority = ['Mixed gene directions', 'Different threshold calls', 'Shared enrichment']
  const selected: typeof candidates = []
  const add = (r: (typeof candidates)[number]) => {
    if (!selected.some((s) => s.name.toLowerCase() === r.name.toLowerCase())) selected.push(r)
  }
  for (const reason of priority) {
    const row = candidates.find((p) => p.reason === reason)
    if (row) add(row)
  }
  for (const row of candidates) {
    if (selected.length === 3) break
    add(row)
  }
  return selected
}

export function comparisonBrief(c: Comparison, topics: ReturnType<typeof discussionTopics>) {
  return {
    inputs: c.cohorts.map((row) => ({ turn: row.turn, output: row.output })),
    tested: c.tested,
    background: c.background,
    shared: c.shared.length,
    mixed: c.shared.length - c.consistent,
    topics: topics.map((t) => t.summary),
  }
}

export function contextProblem(topics: ReturnType<typeof discussionTopics>, context: string) {
  if (!/[a-z]/i.test(context) || /\b(?:pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(context))
    return 'Use a public tissue or condition without identifiers.'
  return topics.map((t) => conceptError([t.name, context], [])).find(Boolean)
}

export function cohortDraft(turn: Turn) {
  const brief = turn.plan.findingRef?.cohortReport
  if (!brief || turn.plan.reviewOf || turn.status !== 'complete') return
  return {
    results: [brief.results, ...brief.topics.map((t) => t.label + ' · ' + t.detail)],
    discussion: brief.discussion,
    pathways: turn.cohortDiscussion?.pathways ?? [],
    findings: turn.cohortDiscussion?.findings ?? [],
    limits:
      turn.cohortDiscussion?.limits ??
      'No published statement passed the citation checks. The comparison remains unresolved.',
  }
}
