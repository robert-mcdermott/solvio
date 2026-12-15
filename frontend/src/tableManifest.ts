import { jsonFingerprint, makeRecord } from './chatReplay.ts'
import { index, operations, paired, type Plan } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import type { WorkflowPlan, WorkflowResults } from './tableWorkflow.ts'
import type { Mapping } from './workflowHistory.ts'

const schema = 'solvio.table-manifest.v1'
const limit = 32 * 1024
type Receipt = {
  method: string
  observed: number
  missing: number
  output: string
}
export type TableManifest = {
  version: typeof schema
  engine: string
  input: string
  rows: number
  labels: Mapping
  plan: WorkflowPlan
  reports: Receipt[]
  parent: string | null
  checksum: string
}

// Only selected headers and settings cross the file boundary. The digests cover the
// full reports, including statistics and category labels that stay in the browser.
export async function tableManifest(
  table: Dataset,
  plan: WorkflowPlan,
  results: WorkflowResults,
  engine: string,
  parent: string | null = null,
): Promise<TableManifest> {
  const input = table.sha256
  if (!input) throw Error('Use HTTPS or localhost to identify the table.')
  const labels: Mapping = {}
  for (const step of plan.steps)
    for (const key of [step.x, step.y]) if (key) labels[key] = table.columns[index(key)]
  const reports = await Promise.all(
    results.map(async ({ report }, i) => {
      const settings = { kind: 'table' as const, plan: plan.steps[i] }
      const { output } = await makeRecord({ input, settings, report })
      return {
        method: report.version,
        observed: report.observed,
        missing: report.missing,
        output,
      }
    }),
  )
  const body = {
    version: schema,
    input,
    rows: table.rows.length,
    engine,
    labels,
    plan,
    reports,
    parent,
  } as const
  const manifest = { ...body, checksum: await jsonFingerprint(body) }
  if (!valid(manifest)) throw Error('Check the workflow settings before exporting.')
  return manifest
}

const digest = (v: unknown) => typeof v === 'string' && /^[0-9a-f]{64}$/.test(v)
const column = (v: unknown) => typeof v === 'string' && /^c([1-9]\d?|100)$/.test(v)
const unit = (v: unknown) => typeof v === 'string' && v.length <= 40
function exact(value: unknown, keys: string[]) {
  return (
    !!value &&
    typeof value === 'object' &&
    !Array.isArray(value) &&
    Object.keys(value).length === keys.length &&
    keys.every((k) => Object.hasOwn(value, k))
  )
}

function validStep(step: Plan) {
  if (!exact(step, ['operation', 'x', 'y', 'missing', 'unit', 'yUnit'])) return false
  const { operation, x, y, missing } = step
  return (
    typeof operation === 'string' &&
    Object.hasOwn(operations, operation) &&
    column(x) &&
    (paired(operation) ? column(y) && y !== x : y === null) &&
    (missing === 'common' || missing === 'blank') &&
    unit(step.unit) &&
    (operation !== 'counts' || !step.unit) &&
    unit(step.yUnit) &&
    (operation === 'scatter' || !step.yUnit)
  )
}

function valid(m: TableManifest) {
  if (
    !exact(m, [
      'version',
      'input',
      'rows',
      'engine',
      'labels',
      'plan',
      'reports',
      'parent',
      'checksum',
    ]) ||
    m.version !== schema ||
    !digest(m.input) ||
    !digest(m.engine) ||
    !digest(m.checksum) ||
    !(m.parent === null || digest(m.parent)) ||
    !Number.isInteger(m.rows) ||
    m.rows < 1 ||
    m.rows > 10000 ||
    !exact(m.plan, ['steps', 'focus'])
  )
    return false
  const { steps, focus } = m.plan
  if (
    !Array.isArray(steps) ||
    steps.length < 2 ||
    steps.length > 4 ||
    !Number.isInteger(focus) ||
    focus < 0 ||
    focus >= steps.length ||
    !steps.every(validStep) ||
    steps.some((s) => s.missing !== steps[0].missing) ||
    new Set(steps.map((s) => [s.operation, s.x, s.y].join('/'))).size !== steps.length
  )
    return false
  const keys = new Set(steps.flatMap((s) => (s.y ? [s.x, s.y] : [s.x])))
  return (
    exact(m.labels, [...keys]) &&
    Object.values(m.labels).every((v) => typeof v === 'string' && !!v.trim() && v.length <= 120) &&
    new Set(Object.values(m.labels)).size === keys.size &&
    Array.isArray(m.reports) &&
    m.reports.length === steps.length &&
    m.reports.every(
      (r) =>
        exact(r, ['method', 'observed', 'missing', 'output']) &&
        typeof r.method === 'string' &&
        /^solvio-[a-z]+-\d{1,4}$/.test(r.method) &&
        digest(r.output) &&
        Number.isInteger(r.observed) &&
        r.observed >= 0 &&
        Number.isInteger(r.missing) &&
        r.missing >= 0 &&
        r.observed + r.missing === m.rows,
    )
  )
}

export async function readManifest(file: File, engine: string): Promise<TableManifest> {
  if (file.size > limit) throw Error('Choose a workflow manifest up to 32 KiB.')
  let parsed: TableManifest
  try {
    parsed = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer()))
  } catch {
    throw Error('Choose a UTF-8 workflow manifest in JSON format.')
  }
  // A checksum detects accidental edits. It is not permission to execute arbitrary instructions.
  if (!valid(parsed)) throw Error('Invalid or unsupported table workflow manifest.')
  const { checksum, ...body } = parsed
  if ((await jsonFingerprint(body)) !== checksum)
    throw Error('The manifest checksum differs. Choose the original download.')
  if (parsed.engine !== engine)
    throw Error(
      'The table calculation software has changed. Use the matching Solvio build or review a new plan.',
    )
  return parsed
}

export function checkManifest(source: TableManifest, run: TableManifest) {
  const same = source.input === run.input
  if (source.engine !== run.engine || source.reports.length !== run.reports.length)
    throw Error('The workflow or calculation software has changed.')
  source.reports.forEach((prior, i) => {
    const next = run.reports[i]
    if (prior.method !== next.method)
      throw Error('Step ' + (i + 1) + ' uses a different calculation version.')
    if (
      same &&
      (prior.output !== next.output ||
        prior.observed !== next.observed ||
        prior.missing !== next.missing)
    )
      throw Error(
        'Step ' +
          (i + 1) +
          ' differs from the original result. Check the file, settings and software.',
      )
  })
}
