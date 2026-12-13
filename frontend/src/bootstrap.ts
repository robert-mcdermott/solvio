import type { Dataset } from './dataset'
import { id, index, schema } from './dataPlans.ts'
import { draftInput, draftSource, type PythonPlan } from './pythonDraft.ts'
import { hash } from './visits.ts'

export const endpoint = 'analysis/bootstrap'
export type Job = {
  key: string
  state: string
  created: number
  expires: number
  pairs: number
  table: string
}
export type Environment = {
  profile: string
  python: string
  image: string
  mode: string
  bootstrap: string
}
export type Ticket = { key: string; approval: string; profile: Environment }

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

export type Run = Job &
  Awaited<ReturnType<typeof describe>> & {
    profile: Environment
    output: {
      included: number
      excluded: number
      estimate: number
      interval95: [number, number] | null
    }
  }

export async function verifyRun(table: Dataset, run: Run, template: string) {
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
    spec.sha256 !== run.sha256 ||
    Object.entries(spec.selection).some(([k, v]) => s[k as keyof typeof s] !== v) ||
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
  return { run, values, data: projection(data), source: draftSource(template, s.operation, s.seed) }
}
export type Verified = Awaited<ReturnType<typeof verifyRun>>
