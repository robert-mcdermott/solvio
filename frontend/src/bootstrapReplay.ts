import { matchesReview, type Verified, type Run } from './bootstrap.ts'
import { reviewBrowser, type Runtime } from './browserBootstrap.ts'
import { id, schema } from './dataPlans.ts'
import type { Dataset } from './dataset'
import { draftSource, pythonPlan } from './pythonDraft.ts'
import { hash } from './visits.ts'

const format = 'solvio.bootstrap.v1'
const maxBytes = 256 * 1024
const isDigest = (value: unknown) => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value)
const version = (value: unknown) =>
  typeof value === 'string' && /^\d{1,4}\.\d{1,3}\.\d{1,3}$/.test(value)
const invalid = () => Error('Choose a completed bootstrap Run JSON exported by Solvio.')

export type SavedResult = {
  key: string
  recordSha256: string
  engine: 'docker' | 'podman' | 'pyodide'
  python: string
  version?: string
  profile: string
  histogram: boolean
  estimate: number
  interval95: [number, number] | null
}

// A saved result is a claim to compare, never the source of runnable code or new output.
export async function readBootstrapRecord(
  file: File,
  table: Dataset,
  template: string,
  runtime: Runtime,
) {
  if (!/\.json$/i.test(file.name) || !file.size || file.size > maxBytes)
    throw Error('Choose a Run JSON file up to 256 KiB.')
  let text: string, record: Run & { format?: string; source: string }
  try {
    text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(
      await file.arrayBuffer(),
    )
    record = JSON.parse(text)
  } catch {
    throw invalid()
  }
  // Existing browser and container exports predate the format tag.
  if (
    record?.state !== 'completed' ||
    (record.format !== undefined && record.format !== format) ||
    typeof record.key !== 'string' ||
    !/^[a-f0-9]{32}$/.test(record.key) ||
    record.profile?.mode !== 'bootstrap' ||
    !record.output ||
    !record.selection
  )
    throw invalid()
  const { selection: s, profile: p, output: o } = record
  if (!table.sha256 || record.table !== table.sha256 || s.table !== table.sha256)
    throw Error(
      'The original table fingerprint differs. Reopen the exact CSV or TSV used for this run.',
    )
  if (
    !Number.isInteger(s.x) ||
    !(s.y === null || Number.isInteger(s.y)) ||
    typeof s.unit !== 'string' ||
    !s.unit.trim() ||
    s.unit.length > 50 ||
    /[\u0000-\u001f\u007f]/.test(s.unit) ||
    !Number.isInteger(s.seed) ||
    s.seed < 0 ||
    s.seed > 4294967295
  )
    throw invalid()
  const plan = pythonPlan(
    { operation: s.operation, x: id(s.x), y: s.y === null ? null : id(s.y), missing: s.missing },
    schema(table),
  )
  const review = await reviewBrowser(table, plan, s.unit, s.seed, template, runtime)
  const source = draftSource(template, plan.operation, s.seed)
  if (
    p.bootstrap !== review.bootstrap ||
    s.script !== review.spec.selection.script ||
    record.source !== source
  )
    throw Error(
      'The saved Python does not match the bundled template and settings. Replay is unavailable.',
    )
  if (
    !matchesReview(review.spec, record) ||
    record.pairs !== s.included ||
    o.included !== s.included ||
    o.excluded !== s.excluded
  )
    throw Error('The input fingerprint, settings or row counts differ from this table.')
  if (!isDigest(p.profile) || !version(p.python)) throw invalid()
  const engine = p.engine ?? 'podman'
  if (p.engine === 'pyodide') {
    if (!version(p.version) || p.environment !== undefined || o.histogram !== undefined)
      throw invalid()
  } else if (!['docker', 'podman'].includes(engine) || !isDigest(p.image)) throw invalid()
  const interval = o.interval95
  if (
    !Number.isFinite(o.estimate) ||
    (interval !== null &&
      (!Array.isArray(interval) ||
        interval.length !== 2 ||
        !interval.every(Number.isFinite) ||
        interval[0] >= interval[1]))
  )
    throw invalid()
  const saved: SavedResult = {
    recordSha256: await hash(text),
    key: record.key,
    engine,
    profile: p.profile,
    python: p.python,
    version: p.engine === 'pyodide' ? p.version : undefined,
    histogram: o.histogram !== undefined || !!p.environment,
    estimate: o.estimate,
    interval95: interval,
  }
  return { saved, plan, review, source }
}

export type ReplayReview = Awaited<ReturnType<typeof readBootstrapRecord>>

export function sameRuntime(saved: SavedResult, runtime: Runtime) {
  return (
    saved.engine === 'pyodide' &&
    saved.python === runtime.python &&
    saved.version === runtime.version &&
    saved.profile === runtime.digest
  )
}

export function compareBootstrap(saved: SavedResult, output: Run['output']) {
  const estimate = saved.estimate === output.estimate
  const interval =
    saved.interval95 === null
      ? output.interval95 === null
      : output.interval95 !== null &&
        saved.interval95.every((value, i) => value === output.interval95![i])
  return { estimate, interval, match: estimate && interval }
}

export function exportBootstrap(entry: Verified, figureSource: string) {
  const { run, source, saved } = entry
  return JSON.stringify(
    {
      format,
      ...run,
      skill: entry.skill,
      source,
      figureSource: entry.png ? figureSource : undefined,
      comparison: saved ? { saved, ...compareBootstrap(saved, run.output) } : undefined,
    },
    null,
    2,
  )
}
