import type { Source } from './storageSummary'
import type { releaseHistory } from './releaseHistory'

type History = ReturnType<typeof releaseHistory>
type Group = History['groups'][number]

const validInputs = (files: Source[]) =>
  files.length === 2 &&
  files.every(
    (f) =>
      /\.(csv|tsv)$/i.test(f.name) &&
      /^[\da-f]{64}$/.test(f.sha256) &&
      /^[a-f\d]{8}-(?:[a-f\d]{4}-){3}[a-f\d]{12}$/.test(f.id),
  )

export function replayPlan(history: History, group: Group) {
  const { reference: ref, coding } = group
  if (!validInputs(ref.sources)) return
  const original = { sources: ref.sources, n: ref.used, term: ref.term }
  const releases = []
  let settings: History['attempts'][number]['settings']
  const attempts = new Map(history.attempts.map((a) => [a.turn, a]))
  for (const entry of group.entries) {
    const a = attempts.get(entry.turn)
    const s = a?.settings
    if (
      !a ||
      a.status !== 'complete' ||
      !a.validation ||
      !validInputs(a.sources) ||
      !s ||
      !s.key ||
      !s.field ||
      s.method !== 'investigation' ||
      s.predictors?.[0] !== entry.term.label ||
      s.unit ||
      s.visit ||
      s.participant ||
      s.site ||
      s.window ||
      s.bindings?.length ||
      (s.family != null && s.family !== 'cox' && s.family !== 'logistic') ||
      (s.family === 'cox') !== !!s.event ||
      (settings && JSON.stringify(settings) !== JSON.stringify(s)) ||
      (entry.sharedDelta != null && entry.shared?.length !== 2)
    )
      return
    settings = s
    releases.push({
      ...entry,
      sources: a.sources,
      reuse: a.reuse,
      validation: a.validation,
      protocol: a.protocol,
    })
  }
  if (!settings) return
  return {
    version: 1,
    settings,
    coding,
    original,
    releases,
    image: ref.image,
    environment: ref.environment,
  }
}

export type ReplayPlan = NonNullable<ReturnType<typeof replayPlan>>

export function replayFiles(plan: ReplayPlan) {
  return [plan.original, ...plan.releases].flatMap((item, i) =>
    item.sources.map((source, j) => ({
      source,
      path: 'inputs/' + i + '-' + (j + 1) + (/\.tsv$/i.test(source.name) ? '.tsv' : '.csv'),
    })),
  )
}

export async function checkedInputs(plan: ReplayPlan, read: (pin: Source) => Promise<ArrayBuffer>) {
  const files: Record<string, Uint8Array> = {}
  let total = 0
  for (const { source, path } of replayFiles(plan)) {
    const bytes = await read(source)
    total += bytes.byteLength
    if (total > 64 * 1024 ** 2)
      throw Error(
        'Inputs exceed the 64 MiB export limit. Download code only and supply the exact files separately.',
      )
    const digest = await crypto.subtle.digest('SHA-256', bytes)
    if (
      Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('') !==
      source.sha256
    )
      throw Error('A file did not match its pinned checksum. No archive was created.')
    files[path] = new Uint8Array(bytes)
  }
  return files
}
