import { matchInput, reproduce } from './chatReplay.ts'
import { schema, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import type { Snapshot } from './resultSummary.ts'
import { privateColumn } from './tableGuide.ts'
import { modelWorkflow, type WorkflowPlan } from './tableWorkflow.ts'
import type { Alias } from './workflowColumns.ts'
import { hash } from './visits.ts'

export const templateLimit = 16 * 1024
export const templateName = (name: string) => /\.workflow\.json$/i.test(name)
const version = 'solvio.workflow-template.v1'
type Column = Pick<Field, 'label' | 'kind'>
type TemplateStep = {
  operation: 'summary' | 'counts' | 'groups' | 'scatter'
  x: Column
  y: Column | null
}
export type WorkflowTemplate = {
  version: typeof version
  missing: 'common'
  python: boolean
  focus: number
  steps: TemplateStep[]
}

export function templateRequest(goal: string) {
  const match =
    /^(?:(?:can|could|would) you )?(?:please )?(?:run|apply|use|execute) (?:the |this )?(?:workflow |template )?this table (?:on|to|with|for|across) this table((?: and |, | )this table)?(?:[.!?])?(?: (?:and )?(?:verify|check)(?: (?:it|the results))? (?:in|with|using) (?:browser )?python[.!?]?)?$/i.exec(
      goal.trim(),
    )
  return match ? { tables: match[1] ? 2 : 1, python: /\bpython\b/i.test(goal) } : undefined
}

function invalid(): never {
  throw Error(
    'Use an unmodified Solvio workflow template with two to four descriptive steps. No table was opened.',
  )
}
function object(value: unknown, keys: string[]): Record<string, unknown> {
  if (
    !value ||
    typeof value !== 'object' ||
    Array.isArray(value) ||
    Object.keys(value).length !== keys.length ||
    !keys.every((k) => Object.hasOwn(value, k))
  )
    invalid()
  return value as Record<string, unknown>
}
function column(value: unknown): Column {
  const { label, kind } = object(value, ['label', 'kind'])
  if (
    typeof label !== 'string' ||
    !label ||
    label.length > 120 ||
    label !== label.trim() ||
    /[\p{Cc}\p{Cf}]/u.test(label) ||
    privateColumn(label) ||
    (kind !== 'number' && kind !== 'label')
  )
    invalid()
  return { label, kind }
}
function step(value: unknown): TemplateStep {
  const row = object(value, ['operation', 'x', 'y'])
  const operation = row.operation
  if (
    operation !== 'summary' &&
    operation !== 'counts' &&
    operation !== 'scatter' &&
    operation !== 'groups'
  )
    invalid()
  const x = column(row.x),
    y = row.y === null ? null : column(row.y)
  if (
    (operation !== 'counts' && x.kind !== 'number') ||
    (operation === 'groups' ? !y : operation === 'scatter' ? y?.kind !== 'number' : !!y) ||
    x.label === y?.label
  )
    invalid()
  return { operation, x, y }
}

// The file can come from another researcher. Accept only the fixed vocabulary.
// No source table, code, prompts, file pointers or network instructions.
function validate(value: unknown): WorkflowTemplate {
  const spec = object(value, ['version', 'missing', 'python', 'focus', 'steps'])
  if (
    spec.version !== version ||
    spec.missing !== 'common' ||
    typeof spec.python !== 'boolean' ||
    !Array.isArray(spec.steps) ||
    spec.steps.length < 2 ||
    spec.steps.length > 4 ||
    typeof spec.focus !== 'number' ||
    !Number.isInteger(spec.focus) ||
    spec.focus < 0 ||
    spec.focus >= spec.steps.length
  )
    invalid()
  const steps = spec.steps.map(step)
  if (new Set(steps.map((s) => JSON.stringify(s))).size !== steps.length) invalid()
  const kinds = new Map<string, string>()
  for (const s of steps)
    for (const f of [s.x, s.y]) {
      if (!f) continue
      if (kinds.has(f.label) && kinds.get(f.label) !== f.kind) invalid()
      kinds.set(f.label, f.kind)
    }
  return {
    version,
    missing: 'common',
    python: spec.python,
    focus: spec.focus,
    steps,
  }
}

export async function readTemplate(file: File, sha256: string) {
  if (file.size > templateLimit || !templateName(file.name)) invalid()
  const bytes = await file.arrayBuffer()
  if ((await hash(bytes)) !== sha256)
    throw Error('The workflow template fingerprint changed. No table was opened.')
  try {
    return validate(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)))
  } catch {
    invalid()
  }
}

export async function makeTemplate(saved: Snapshot, file: File) {
  const run = saved.run
  if (
    !run ||
    run.files?.length !== 1 ||
    run.settings.kind !== 'workflow' ||
    !run.settings.rowCoverage ||
    run.settings.checks?.length
  )
    throw Error('Start from a descriptive workflow on one library file.')
  const table = await matchInput(file, run)
  await reproduce(table, saved)
  const fields = schema(table)
  function describe(id: string) {
    const field = fields.find((f) => f.id === id)
    if (!field || privateColumn(field.label))
      throw Error('Check the selected fields before sharing this workflow.')
    return { label: field.label, kind: field.kind }
  }
  const { steps, focus } = run.settings.plan
  return validate({
    version,
    missing: 'common',
    python: !!run.pythonCheck,
    focus,
    steps: steps.map(({ operation, x, y, unit, yUnit, missing }) => {
      if (unit || yUnit || missing !== 'common')
        throw Error('This workflow uses unsupported units or missing-value rules.')
      return { operation, x: describe(x), y: y ? describe(y) : null }
    }),
  })
}

export function bindTemplate(
  template: WorkflowTemplate,
  table: Dataset,
  aliases: Alias[] = [],
): WorkflowPlan {
  const fields = schema(table)
  const resolve = ({ label, kind }: Column) => {
    const header = aliases.find((a) => a.template === label)?.header ?? label
    const field = fields.find((f) => f.label === header)
    if (!field || field.kind !== kind || privateColumn(header))
      throw Error(
        'Check “' +
          label +
          '” in ' +
          table.name +
          '. The workflow needs the exact header and data type. No result was saved.',
      )
    return field.id
  }
  const steps = template.steps.map(({ operation, x, y }) => ({
    operation,
    x: resolve(x),
    y: y ? resolve(y) : null,
    missing: 'common',
  }))
  return { ...modelWorkflow({ steps }, fields), focus: template.focus }
}
