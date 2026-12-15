import type { Turn, Brief, ResearchModel, Attachment, RecoveredRef } from './api'
export type MemoryChange = { brief: Brief } | { fresh: true }
export const tokenEstimate = (s: string) => Math.ceil(new TextEncoder().encode(s).length / 3)
const clipped = (s: string, limit: number) => {
  const text = s
    .replace(/\[\d+\]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  return text.length > limit
    ? Array.from(text)
        .slice(0, limit - 1)
        .join('') + '…'
    : text
}
const web = (t: Turn) => t.sources.some((s) => s.kind === 'Web search')
export function historyFor(
  turns: Turn[],
  project: string | undefined,
  model?: ResearchModel,
  ref?: RecoveredRef,
  focus?: number,
) {
  const complete = turns
    .filter((t) => t.status === 'complete' && !t.plan.reviewOf && !t.plan.savedAnalysis)
    .reverse()
  const matches = (t: Turn) => !!model && t.contextVersion === model.version && t.route === model.id
  const boundary = (t: Turn) =>
    (t.project_origin ?? null) !== (project ?? null) ||
    Object.keys(t.project_context || {}).length > 0 ||
    t.mode === 'collection'
  const recent: Turn[] = [],
    basis: Turn[] = []
  for (const t of complete.filter(matches).slice(0, 5)) {
    if (
      boundary(t) ||
      t.plan.recoveredRef?.kind !== ref?.kind ||
      t.plan.recoveredRef?.artifact !== ref?.artifact ||
      (ref?.kind === 'expression' && t.plan.analysisFocus !== focus) ||
      t.plan.recoveredRef?.manifest !== ref?.manifest
    )
      break
    if (!web(t)) recent.push(t)
    if (t.plan.brief || t.plan.fresh) break
  }
  for (const t of complete.slice(0, 20)) {
    if (
      ref ||
      t.plan.recoveredRef ||
      !matches(t) ||
      boundary(t) ||
      web(t) ||
      t.tools.includes('Web search') ||
      t.plan.scatter
    )
      break
    basis.push(t)
    if (t.plan.brief || t.plan.fresh) break
  }
  const last = basis[0]
  const active = last?.plan.brief
    ? last
    : last?.plan.briefRef
      ? complete.find((t) => t.id === last.plan.briefRef && matches(t) && !boundary(t))
      : undefined
  return { recent, basis, active, total: complete.length }
}

export type HistoryInfo = ReturnType<typeof historyFor>
export function compactDraft({ basis, active }: HistoryInfo) {
  const prefix = active?.plan.brief?.text
  const lines = prefix
    ? ['Earlier brief (see original for turn links)\n' + clipped(prefix, 1300)]
    : []
  const space = Math.min(
    520,
    Math.floor((3900 - lines.join('').length) / Math.max(1, basis.length)) - 15,
  )
  for (const [i, t] of [...basis].reverse().entries()) {
    const question = clipped(t.question, Math.floor(space * 0.35))
    const answer = clipped(t.answer, space - question.length)
    lines.push('T' + (i + 1) + ' · ' + question + ' — ' + answer)
  }
  return lines.join('\n').slice(0, 4000)
}

export function estimateInput(
  system: number,
  text: string,
  file: Attachment | null,
  history: HistoryInfo,
  change?: MemoryChange,
) {
  const replacing = !!change
  const brief = change
    ? 'brief' in change
      ? change.brief.text
      : undefined
    : history.active?.plan.brief?.text
  const payload = {
    question: text.trim(),
    mode: 'chat',
    attachment: file,
    records: [],
    reviewedBrief: brief,
  }
  // Include spacing from the server's JSON serialization as well as message framing.
  const json = JSON.stringify(payload)
  const spaces =
    json.match(/"(?:[^"\\]|\\.)*"|[:,]/g)?.filter((token) => token.length === 1).length ?? 0
  const base =
    system +
    44 +
    (file?.recovered?.kind === 'expression' ? 300 : file?.recovered ? 120 : 0) +
    tokenEstimate(json + ' '.repeat(spaces))
  const costs = history.recent.map(
    (t) =>
      24 +
      tokenEstimate(
        t.question +
          (t.attachment
            ? '\nPrevious user-supplied context (excerpt): ' +
              (
                (t.attachment.selection
                  ? 'Selected ' +
                    t.attachment.selection.label +
                    ' · ' +
                    t.attachment.selection.detail +
                    '\n'
                  : '') + t.attachment.text
              ).slice(0, 4000)
            : ''),
      ) +
      tokenEstimate(t.answer.slice(0, 5000).replace(/\[\d+\]/g, '')),
  )
  return { base, prior: replacing ? 0 : costs.reduce((a, b) => a + b, 0) }
}
