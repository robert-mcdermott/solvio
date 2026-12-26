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
  const original = { sources: ref.sources, n: ref.used, term: ref.term, repeated: ref.repeated }
  const releases = []
  let settings: History['attempts'][number]['settings']
  const attempts = new Map(history.attempts.map((a) => [a.turn, a]))
  for (const entry of group.entries) {
    const a = attempts.get(entry.turn)
    const s = a?.settings
    const repeated = s?.family === 'repeated'
    if (repeated) {
      const before = ref.repeated?.panel
      const after = entry.repeated?.panel
      if (
        !before ||
        !after ||
        s.unit !== 'visit' ||
        !s.visit ||
        s.participant !== s.key ||
        entry.sharedDelta != null ||
        entry.scaleCheck ||
        [before, after].some(
          (p) =>
            p.key !== s.key ||
            p.visit !== s.visit ||
            p.timing ||
            p.many.length !== 1 ||
            ![0, 1].includes(p.many[0]) ||
            p.origins[0] !== p.many[0] ||
            p.origins.length !== 1 + (s.predictors?.length ?? 0),
        ) ||
        JSON.stringify(before.origins) !== JSON.stringify(after.origins)
      )
        return
    } else if (s?.unit || s?.visit || s?.participant || ref.repeated || entry.repeated) return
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
      s.site ||
      s.window ||
      s.bindings?.length ||
      (!repeated && s.family != null && s.family !== 'cox' && s.family !== 'logistic') ||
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
    version: ref.repeated ? 2 : 1,
    threshold: group.threshold ?? null,
    alertChecks: releases.map((r) => !!r.alertReview),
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
