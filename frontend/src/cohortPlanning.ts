import { checkedSelection, planningFields, planningGoal, type Field } from './computationalPlan.ts'
import { reproduce, type FilePin } from './chatReplay.ts'
import { saveComparison } from './libraryWorkflow.ts'
import type { Dataset } from './dataset.ts'
import type { WorkflowPlan } from './tableWorkflow.ts'
import { projectCheck } from './workflowComparison.ts'

export function cohortGoal(goal: string) {
  if (
    (goal.match(/this table/g) ?? []).length !== 2 ||
    !/\b(?:across|between|both|each|cohorts?|replicat\w*|consisten\w*|compare|choose|investigat\w*)\b/i.test(
      goal,
    ) ||
    !/\b(?:associat\w*|relation\w*|correlat\w*|tracks?|differs?|vary|varies|linked|related|comparison|groups?|by|versus|vs|curve)\b/i.test(
      goal,
    ) ||
    /\b(?:adjust\w*|account\w* for|control\w* for|pool\w*|merge\w*|join\w*|align\w*|interactions?|logistic|binary|odds|overlap|linked (?:files|tables)|imput\w*|dictionar\w*|overall|combine\w*|test for heterogeneity|validate|predict\w*|browser python|python in (?:the )?browser)\b/i.test(
      goal,
    )
  )
    return
  const worker = /\b(?:R|Python|runner|container|isolated)\b/i.test(goal)
  const browser = /\bbrowser\b/i.test(goal)
  if (worker && browser) return
  const plain = goal.replace(/\b(?:r|python|correlation)\b/gi, '')
  if (!planningGoal('Investigate association. ' + plain)) return
  return worker ? 'verify' : browser ? 'browser' : 'auto'
}

export function sharedFields(a: Dataset, b: Dataset) {
  if (!a.sha256 || !b.sha256 || a.sha256 === b.sha256)
    throw Error('Use different datasets with verifiable fingerprints.')
  const right = planningFields(b)
  const fields = planningFields(a).filter((c) =>
    right.some((t) => t.label === c.label && t.kind === c.kind),
  )
  if (fields.length < 2)
    throw Error(
      'The files need a shared outcome and predictor. Check column labels, types and measurement units in both files.',
    )
  return fields
}

type Request = { target: 'computation'; cohorts: 2; question: string; columns: Field[] }

export async function planCohorts(
  a: Dataset,
  b: Dataset,
  files: FilePin[],
  question: string,
  enabled: boolean,
  ask: (request: Request) => Promise<unknown>,
) {
  const policy = cohortGoal(question)
  if (!policy || (policy === 'verify' && !enabled))
    throw Error(
      'This check needs two tables in one project with a shared R and Python runner and editor access. No job was submitted.',
    )
  const columns = sharedFields(a, b)
  const proposal = await ask({ target: 'computation', cohorts: 2, question, columns })
  const selected = checkedSelection(proposal, columns, question, a)
  if (selected.kind !== 'exploratory')
    throw Error('Compare one continuous measurement by group or with another measurement.')
  const { outcome, predictor, method } = selected.plan
  const field = (key: string) => columns.find((c) => c.id === key)!.label
  const workflow = (table: Dataset): WorkflowPlan => {
    const fields = planningFields(table)
    const resolve = (key: string) => fields.find((c) => c.label === field(key))!.id
    const x = resolve(outcome),
      y = resolve(predictor)
    checkedSelection({ method, outcome: x, exposure: y, adjust: [] }, fields, question, table)
    const base = { x, missing: 'common' as const, unit: '', yUnit: '' }
    return {
      focus: 1,
      steps: [
        { ...base, operation: 'summary', y: null },
        { ...base, operation: method === 'groups' ? 'groups' : 'scatter', y },
      ],
    }
  }
  const route = policy === 'auto' && !enabled ? 'unavailable' : policy
  const result = await saveComparison(a, b, workflow(a), workflow(b), files, [], route)
  const verified = await reproduce(a, result, b)
  if (verified.kind !== 'workflowComparison') throw Error('The saved comparison did not reproduce.')
  return { result, review: projectCheck(verified.report, route).review }
}
