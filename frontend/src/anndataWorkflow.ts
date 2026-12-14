import type { Inspection, Mapping } from './anndata.ts'
import { planIssue, planRoles, validateIntent, type Intent, type Proposal } from './anndataPlan.ts'
import { hash } from './visits.ts'

const schema = 'solvio.anndata.workflow.v1'
const invalid =
  'Choose a valid Solvio AnnData workflow JSON (version 1). Review and coverage exports are separate files.'
type Role = keyof Mapping
type Field = { name: string; units: string | null }
type FieldReview = Field & { role: Role; issue?: string }
export type WorkflowReview = {
  proposal: Proposal
  mapping: Mapping
  fields: FieldReview[]
}

function runner(report: Inspection) {
  const { script, lock } = report.environment
  return { image: report.image, script, lock }
}

export function saveWorkflow(report: Inspection, intent: Intent, mapping: Mapping) {
  validateIntent(intent)
  const issue = planIssue(report, mapping, intent)
  if (issue) throw Error(issue)
  const fields = Object.fromEntries(
    planRoles(intent).map((role) => {
      const name = mapping[role]!
      return [role, { name, units: report.inventory.fields[name].units }]
    }),
  )
  return JSON.stringify({ schema, intent, runner: runner(report), fields }, null, 2)
}

function record(value: unknown, keys: string[]): Record<string, unknown> {
  if (
    !value ||
    typeof value !== 'object' ||
    Array.isArray(value) ||
    Object.keys(value).length !== keys.length ||
    keys.some((key) => !Object.hasOwn(value, key))
  )
    throw Error(invalid)
  return value as Record<string, unknown>
}

function label(value: unknown): string {
  if (
    typeof value !== 'string' ||
    !value.trim() ||
    value === '.' ||
    value === '..' ||
    !/^[\p{L}\p{N}_ .()+%:-]{1,80}$/u.test(value)
  )
    throw Error(invalid)
  return value
}

function fieldIssue(report: Inspection, { name, units }: Field) {
  const { fields } = report.inventory
  if (!Object.hasOwn(fields, name)) return 'Field absent'
  if (!fields[name].distinct) return 'No recorded values'
  if (fields[name].units !== units)
    return 'Units changed to ' + (fields[name].units ?? 'unspecified')
}

export async function readWorkflow(file: Blob, report: Inspection): Promise<WorkflowReview> {
  if (!file.size || file.size > 16384) throw Error('Choose a nonempty workflow JSON up to 16 KiB.')
  const bytes = await file.arrayBuffer()
  let raw: unknown
  try {
    raw = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes))
  } catch {
    throw Error(invalid)
  }
  const saved = record(raw, ['schema', 'intent', 'runner', 'fields'])
  if (saved.schema !== schema) throw Error(invalid)
  let intent: Intent
  try {
    intent = validateIntent(saved.intent)
  } catch {
    throw Error('This workflow contains unsupported checks or an invalid step sequence.')
  }
  const current = runner(report)
  const pinned = record(saved.runner, Object.keys(current))
  if (
    Object.entries(current).some(
      ([key, value]) => !/^[a-f0-9]{64}$/.test(value) || pinned[key] !== value,
    )
  )
    throw Error(
      'This workflow requires a different inspection image, script or dependency lock. Create a new plan for this environment.',
    )
  const roles = planRoles(intent)
  const expected = record(saved.fields, roles)
  const mapping: Mapping = { donor: '', sample: '', condition: '', visit: '' }
  const names = new Set<string>()
  const fields = roles.map((role) => {
    const field = record(expected[role], ['name', 'units'])
    const name = label(field.name)
    const units = field.units === null ? null : label(field.units)
    if (names.has(name)) throw Error(invalid)
    names.add(name)
    const issue =
      fieldIssue(report, { name, units }) ??
      (role === 'measurement' && !report.inventory.fields[name].numeric
        ? 'Numeric field required'
        : undefined)
    if (!issue) mapping[role] = name
    return { role, name, units, issue }
  })
  return {
    proposal: {
      intent,
      source: 'Saved workflow',
      reusedWorkflowSha256: await hash(bytes),
    },
    mapping,
    fields,
  }
}
