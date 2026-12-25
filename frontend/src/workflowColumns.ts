import { fieldsFromProfile, schema, type Field } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import { independentRisk } from './studyAnalysis.ts'
import { headerUnit } from './measurementChecks.ts'
import { privateColumn } from './tableGuide.ts'
import type { WorkflowPlan } from './tableWorkflow.ts'
import type { WorkflowTemplate } from './workflowTemplate.ts'

export type Alias = {
  file: 'A' | 'B'
  template: string
  column: string
  header: string
}

export type MissingColumn = Pick<Alias, 'file' | 'template'> & {
  name: string
  candidates: Pick<Field, 'id' | 'label'>[]
}

function notation(name: string) {
  const unit = headerUnit(name)
  if (unit) return unit
  // Preserve common unit and time annotations even when written as suffixes.
  return name
    .replaceAll('_', ' ')
    .match(
      /(?:%|\b(?:[µμmunpk]?g|[µμmunp]?mol|[µμmd]?l|mmhg|cm|mm|bpm|iu|kg|years?|months?|days?|hours?|weeks?|min|sec|lb|lbs|inches|baseline|followup|(?:week|day|month|visit) *\d+)(?:[ /]+(?:[µμmd]?l|kg|m2|m²|min))?)$/i,
    )?.[0]
}

function allowed(source: string, target: string) {
  return (
    !privateColumn(source) &&
    !privateColumn(target) &&
    !/[\p{Cc}\p{Cf}]/u.test(source + target) &&
    notation(source) === notation(target)
  )
}

// Keep only header choices in the composer. Never retain the rows there.
export function missingColumns(template: WorkflowTemplate, tables: Dataset[]): MissingColumn[] {
  const required = new Map<string, Field['kind']>()
  for (const step of template.steps)
    for (const field of [step.x, step.y]) if (field) required.set(field.label, field.kind)
  return tables.flatMap((table, i) => {
    const columns = profile(table, 'common')
    const risk = independentRisk(table, columns)
    if (risk) throw Error(risk)
    const fields = fieldsFromProfile(columns)
    const missing: MissingColumn[] = []
    for (const [label, kind] of required) {
      const exact = fields.find((f) => f.label === label)
      if (exact) {
        if (exact.kind !== kind)
          throw Error(
            'Check “' +
              label +
              '” in ' +
              table.name +
              '. The workflow needs the exact header and data type. No result was saved.',
          )
        continue
      }
      const candidates = fields
        .filter((f) => !required.has(f.label) && f.kind === kind && allowed(label, f.label))
        .map(({ id, label }) => ({ id, label }))
      if (!candidates.length)
        throw Error(
          'No compatible replacement for “' +
            label +
            '” in ' +
            table.name +
            '. Check the exact header, type and units. No result was saved.',
        )
      missing.push({
        file: i ? 'B' : 'A',
        name: table.name,
        template: label,
        candidates,
      })
    }
    // Candidates with the same type and notation share the same pool.
    for (const { candidates } of missing) {
      const demand = missing.filter((m) => m.candidates[0].id === candidates[0].id).length
      if (demand > candidates.length)
        throw Error(
          'Too few compatible columns in ' +
            table.name +
            '. Check the exact headers, types and units. No result was saved.',
        )
    }
    return missing
  })
}

export function validateChoices(missing: MissingColumn[], aliases: Alias[]) {
  if (
    missing.length !== aliases.length ||
    new Set(aliases.map((a) => a.file + a.column)).size !== aliases.length ||
    !missing.every((m) =>
      aliases.some(
        (a) =>
          m.file === a.file &&
          m.template === a.template &&
          m.candidates.some((f) => f.id === a.column && f.label === a.header),
      ),
    )
  )
    throw Error('Choose a distinct column for every missing exact header. No result was saved.')
}

// On replay validate the original positions and labels against the pinned input.
// Calculations still use the actual columns. Only header matching uses aliases.
export function workflowFields(
  table: Dataset,
  plan: WorkflowPlan,
  aliases: Alias[],
  file: Alias['file'],
) {
  const fields = schema(table)
  const selected = aliases.filter((a) => a.file === file)
  const seen = new Set<string>()
  for (const a of selected) {
    const field = fields.find((f) => f.id === a.column)
    if (
      !field ||
      seen.has(a.column) ||
      field.label !== a.header ||
      table.columns.includes(a.template) ||
      fields.some((f) => f.label === a.template) ||
      !allowed(a.template, a.header) ||
      !plan.steps.some((s) => s.x === a.column || s.y === a.column)
    )
      throw Error('The reviewed workflow columns no longer match this file.')
    seen.add(a.column)
    field.label = a.template
  }
  return fields
}
