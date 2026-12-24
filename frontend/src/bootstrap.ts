import type { SavedResult } from './bootstrapReplay'
import type { EngineProfile } from './runner'
import type { Recovery } from './RunRecovery'
import type { Dataset } from './dataset'
import { id, index, schema } from './dataPlans.ts'
import { draftInput, draftSource, type PythonPlan, type Figure } from './pythonDraft.ts'
import { hash } from './visits.ts'

export const endpoint = 'analysis/bootstrap'
export type Job = Recovery & {
  key: string
  state: string
  created: number
  expires: number | null
  pairs: number
  table: string
}
export function stageLabel(job: Pick<Job, 'stage' | 'state'>) {
  if (!job.stage) return ''
  if (job.state === 'completed')
    return job.stage === 'resume_histogram'
      ? 'Estimate restored · Histogram complete'
      : '2 of 2 stages complete'
  if (job.stage === 'estimate') return 'Step 1 of 2 · Bootstrap interval'
  return job.stage === 'resume_histogram'
    ? 'Step 2 of 2 · Histogram from checkpoint'
    : 'Step 2 of 2 · Histogram'
}

export type Environment = EngineProfile & {
  pipeline?: 'bootstrap.histogram.v1'
  profile: string
  python: string
  libraries?: Record<string, string>
  image: string
  mode: string
  bootstrap: string
  environment?: {
    fingerprint: string
    wheel: { name: string; version: string; sha256: string }
    files: Record<string, string>
  }
}
export type BrowserProfile = {
  engine: 'pyodide'
  version: string
  profile: string
  mode: 'bootstrap'
  python: string
  bootstrap: string
  environment?: never
}
export type Ticket = { key: string; approval: string; profile: Environment }

export type Installed = EngineProfile & { profile: string; image: string; figure: Figure; generated?: boolean; r_version?: string }
export type Catalog = {
  options: Installed[]
  request: {
    format: string
    capability: string
    package: string
    version: string
    sha256: string
    purpose: string
  }
}

export function selectedFigure(options: Installed[], choice?: Figure, prior?: ReviewedRun): Figure {
  if (choice) return choice
  if (prior) return prior.profile.environment ? 'histogram' : 'none'
  return options[0]?.figure ?? 'none'
}

export function checkSelection(
  selected: Installed,
  current: Environment,
  request: Catalog['request'],
) {
  const wheel = current.environment?.wheel
  if (
    selected.profile !== current.profile ||
    (selected.engine ?? 'podman') !== (current.engine ?? 'podman') ||
    selected.image !== current.image ||
    (selected.figure === 'histogram') !== !!wheel ||
    (wheel &&
      (wheel.name !== request.package ||
        wheel.version !== request.version ||
        wheel.sha256 !== request.sha256))
  )
    throw Error('The selected environment changed. Reopen the draft and review it again.')
}

// A partial pair never contributes. Keep its row index without transmitting the other cell.
export function projection(data: string) {
  const rows: (number | null)[][] = JSON.parse(data)
  return JSON.stringify(rows.map((row) => (row.includes(null) ? row.map(() => null) : row)))
}

export async function describe(
  table: Dataset,
  plan: PythonPlan,
  unit: string,
  seed: number,
  template: string,
) {
  if (!table.sha256 || !unit.trim()) throw Error('A file fingerprint and unit are required.')
  const input = draftInput(table, schema(table), plan)
  const script = await hash(draftSource(template, plan.operation, seed))
  return {
    sha256: await hash(projection(input.data)),
    selection: {
      operation: plan.operation,
      table: table.sha256,
      unit: unit.trim(),
      seed,
      script,
      missing: plan.missing,
      x: index(plan.x),
      y: plan.y ? index(plan.y) : null,
      included: input.included,
      excluded: input.excluded,
    },
  }
}

export type ReviewedRun = Job &
  Awaited<ReturnType<typeof describe>> & {
    profile: Environment | BrowserProfile
  }

export type Spec = Awaited<ReturnType<typeof describe>>
export function matchesReview(spec: Spec, prior: Spec) {
  return (
    spec.sha256 === prior.sha256 &&
    Object.entries(spec.selection).every(
      ([k, v]) => prior.selection[k as keyof typeof prior.selection] === v,
    )
  )
}

export type Run = ReviewedRun & {
  output: {
    included: number
    excluded: number
    estimate: number
    histogram?: string
    interval95: [number, number] | null
  }
}

export async function checkFigure(profile: Environment | BrowserProfile, source: string) {
  const env = profile.environment
  if (
    env &&
    (env.wheel.name !== 'seaborn' || !source || env.files['histogram.py'] !== (await hash(source)))
  )
    throw Error('This runner uses a different figure program.')
}

export function histogramPNG(data: string) {
  if (data.length > 180000) throw Error('Oversized histogram.')
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0))
  const view = new DataView(bytes.buffer)
  if (
    bytes.length < 32 ||
    view.getUint32(0) !== 0x89504e47 ||
    view.getUint32(4) !== 0x0d0a1a0a ||
    view.getUint32(12) !== 0x49484452 ||
    view.getUint32(16) !== 1800 ||
    view.getUint32(20) !== 900 ||
    view.getUint32(bytes.length - 8) !== 0x49454e44 ||
    view.getUint32(bytes.length - 4) !== 0xae426082
  )
    throw Error('Unexpected histogram format.')
  return new Blob([bytes], { type: 'image/png' })
}

export async function verifyRun(table: Dataset, run: Run, template: string, figureSource = '') {
  await checkFigure(run.profile, figureSource)
  if (!!run.profile.environment !== (run.output.histogram !== undefined))
    throw Error('The histogram does not match the run environment.')
  const png = run.output.histogram === undefined ? undefined : histogramPNG(run.output.histogram)
  const s = run.selection
  const plan = {
    operation: s.operation,
    x: id(s.x),
    y: s.y === null ? null : id(s.y),
    missing: s.missing,
  }
  const spec = await describe(table, plan, s.unit, s.seed, template)
  const { data } = draftInput(table, schema(table), plan)
  const rows: (number | null)[][] = JSON.parse(data)
  const values = rows.flatMap((row, i) =>
    row.includes(null) ? [] : [{ row: i + 1, value: s.y === null ? row[0]! : row[1]! - row[0]! }],
  )
  const sorted = values.map((v) => v.value).sort((a, b) => a - b)
  const n = sorted.length
  const expected =
    plan.operation === 'bootstrap_median'
      ? (sorted[Math.floor((n - 1) / 2)] + sorted[Math.floor(n / 2)]) / 2
      : sorted.reduce((a, b) => a + b, 0) / n
  const { estimate, interval95: interval } = run.output
  const scale = Math.max(Math.abs(sorted[0]), Math.abs(sorted[n - 1]))
  if (
    run.state !== 'completed' ||
    run.table !== table.sha256 ||
    run.profile.mode !== 'bootstrap' ||
    run.profile.bootstrap !== (await hash(template)) ||
    !matchesReview(spec, run) ||
    n !== run.pairs ||
    n !== run.output.included ||
    run.output.excluded !== rows.length - n ||
    !Number.isFinite(estimate) ||
    Math.abs(expected - estimate) > scale * 1e-11 ||
    (interval !== null &&
      (!Array.isArray(interval) ||
        interval.length !== 2 ||
        !interval.every(Number.isFinite) ||
        interval[0] >= interval[1] ||
        interval[0] < sorted[0] ||
        interval[1] > sorted[n - 1]))
  )
    throw Error('The saved result does not match this table, program or environment.')
  return {
    run,
    values,
    png,
    data: projection(data),
    source: draftSource(template, s.operation, s.seed),
  }
}
export type Verified = Awaited<ReturnType<typeof verifyRun>> & {
  saved?: SavedResult
  skill?: { id: 'paired_outcomes'; version: number; participants: number; idColumn: number }
}

// Keep the approved row order for keyboard inspection. Only complete pairs have a value.
export function pairedRows(verified: Pick<Verified, 'data' | 'values'>) {
  const rows: (number | null)[][] = JSON.parse(verified.data)
  return verified.values.map(({ row, value }) => {
    const [before, after] = rows[row - 1]
    if (before === null || after === null || after - before !== value)
      throw Error('The paired values do not match this result.')
    return { row, before, after, change: value }
  })
}
