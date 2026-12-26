import type { Source } from './storageSummary'
export type ReleaseQuery = { resume: boolean; label?: string; review?: boolean }
export type ReuseOption = {
  label: string
  newer: Record<string, number>
  originals: Source[]
  incoming: Source[]
}
type Arrived = { name: string; number: number; size: number }
export type Progress = {
  completed?: string[]
  pending: Record<string, string[]>
  received?: Record<string, Arrived[]>
  blocked?: string[]
  queue?: string[]
}

export function progressRequest(text: string): ReleaseQuery | undefined {
  const q = text
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
    .replace(/[!?]+$/, '')
  const all = q.replace(/\.$/, '')
  if (
    /^(?:(?:show|list|check|review)(?: me)? (?:the |my |our )?(?:incomplete|pending|partial|unfinished) (?:study )?releases|which (?:study )?releases (?:are incomplete|are pending|still need files)|(?:show |show me |check |what['’]s |what is )?(?:the |my |our )?(?:study )?release status)$/i.test(
      all,
    )
  )
    return { resume: false }
  const review = q.match(
    /^(?:reuse|use|keep|carry forward) (?:the |our |my )?(?:original|baseline|unchanged) (?:files|inputs|versions|tables) (?:for|in|to complete) (?:the |my |our |this )?(?:study )?release(?: ([a-z0-9][a-z0-9._-]{0,48}))?\.?$/i,
  )
  if (review) return { resume: true, review: true, label: review[1] }
  const parts = q.match(
    /^(resume|continue|finish|what['’]s missing (?:from|for|in)|what is missing (?:from|for|in)|(?:what|which) files (?:are (?:still )?(?:missing|needed)|do (?:I|we) (?:still )?need) (?:from|for|in|to complete)|(?:show|check)(?: me)? (?:the )?status of) (?:the |my |our |this )?(?:incomplete |pending )?(?:study )?release(s?)(?: ([a-z0-9][a-z0-9._-]{0,48}))?\.?$/i,
  )
  if (!parts || (parts[2] && parts[3])) return
  return { resume: /^(resume|continue|finish)$/i.test(parts[1]), label: parts[3] }
}

export function releaseAdvice(progress: Progress, query: ReleaseQuery) {
  const pending = Object.keys(progress.pending)
  const available = pending.filter((key) => !progress.blocked?.includes(key))
  const queued = progress.queue ?? []
  let label = query.label
  if (label && label.endsWith('.') && ![...pending, ...queued].includes(label))
    label = label.slice(0, -1)
  if (label && progress.completed?.includes(label))
    return { message: label + ' has already been checked. See release history for the result.' }
  if (label && queued.includes(label))
    return { message: label + ' has all its files. The worker will check them automatically.' }
  if (label && progress.blocked?.includes(label))
    return { message: label + ' cannot be resumed. Use a fresh label for all files.' }
  if (label && !available.includes(label))
    return {
      message:
        'No incomplete release named ' + label + '. Check capitalization and release history.',
    }
  if (!label && available.length !== 1)
    return {
      message: available.length
        ? available.length + ' incomplete releases. Choose one to continue.'
        : 'No incomplete releases are available to continue.',
    }
  const name = label ?? available[0]
  return {
    label: query.resume ? name : undefined,
    message: name + ' needs ' + progress.pending[name].join(', ') + '.',
  }
}

export function checkUpload(
  incoming: { name: string; size: number }[],
  arrived: { name: string; size: number }[],
) {
  const files = [...arrived, ...incoming]
  if (new Set(files.map((f) => f.name)).size !== files.length)
    throw Error('Some files are already in this release. Add only the missing files.')
  if (files.some((f) => !f.size) || files.reduce((n, f) => n + f.size, 0) > 16 * 1024 ** 2)
    throw Error('Choose nonempty files up to 16 MiB combined, including files already received.')
}
