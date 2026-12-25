import { checkedSelection, planningFields, planningGoal, type Field } from './computationalPlan.ts'
import { adjustedCohorts } from './adjustedCohorts.ts'
import { candidateReason } from './regressionPlan.ts'
import { profile } from './descriptive.ts'
import { index } from './dataPlans.ts'
import { makeRecord, reproduce, type FilePin } from './chatReplay.ts'
import { saveComparison } from './libraryWorkflow.ts'
import type { Dataset } from './dataset.ts'
import type { WorkflowPlan } from './tableWorkflow.ts'
import { projectCheck } from './workflowComparison.ts'

export function cohortGoal(goal: string) {
  if (
    (goal.match(/this table/g) ?? []).length !== 2 ||
    !/\b(?:across|between|both|each|cohorts?|replicat\w*|consisten\w*|compare|choose|investigat\w*|adjust\w*|confound\w*|account\w* for|control\w* for)\b/i.test(
      goal,
    ) ||
    !/\b(?:associat\w*|relation\w*|correlat\w*|tracks?|differs?|vary|varies|linked|related|comparison|groups?|by|versus|vs|curve|regress\w*|adjust\w*|odds|confound\w*)\b/i.test(
      goal,
    ) ||
    /\b(?:pool\w*|merge\w*|join\w*|align\w*|overlap|linked (?:files|tables)|dictionar\w*|overall|combine\w*|test for heterogeneity|validate|predict\w*|browser python|python in (?:the )?browser)\b/i.test(
      goal,
    )
  )
    return
  const worker = /\b(?:R|Python|runner|container|isolated)\b/i.test(goal)
  const browser = /\bbrowser\b/i.test(goal)
  if (worker && browser) return
  const plain = goal
    .replace(/\bmultiple imputation\b/gi, '')
    .replace(/\b(?:r|python|correlation)\b/gi, '')
  if (!planningGoal('Investigate association. ' + plain)) return
  if (
    /\b(?:adjust\w* (?:for|by)|control\w* for|account\w* for|with covariates?|confound\w*)\b/i.test(
      goal,
    )
  )
    return /\b(?:correlations?|python)\b/i.test(goal)
      ? undefined
      : worker
        ? 'adjustedVerify'
        : 'adjusted'
  if (/\b(?:interactions?|effect modification|imput\w*)\b/i.test(goal)) return
  if (/\b(?:adjust\w*|logistic|binary|odds|regression)\b/i.test(goal)) return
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

type Request = {
  target: 'computation'
  cohorts: 2
  question: string
  columns: Field[]
}

export async function planCohorts(
  a: Dataset,
  b: Dataset,
  files: FilePin[],
  question: string,
  enabled: boolean,
  ask: (request: Request) => Promise<unknown>,
) {
  const policy = cohortGoal(question)
  if (!policy || ((policy === 'verify' || policy === 'adjustedVerify') && !enabled))
    throw Error(
      'This check needs two tables in one project with a shared R and Python runner and editor access. No job was submitted.',
    )
  const columns = sharedFields(a, b)
  const proposal = await ask({
    target: 'computation',
    cohorts: 2,
    question,
    columns,
  })
  const objective = question
    .replace(/\b(?:and )?(?:verify|check|validate) (?:with|using|in) R\b/gi, '')
    .replace(
      /\b(?:adjust\w* (?:for|by)|control\w* for|account\w* for) (?:potential |possible |likely |baseline )?confounders?\b/gi,
      'check confounders',
    )
    .replace(
      /\b(?:(?:across|between|in|for|using|on) (?:both )?)?this table(?: and | vs\.? | versus |, | )this table\b/gi,
      '',
    )
  // An unnamed confounding request delegates baseline screening to the
  // browser. The model supplies only the response and exposure in this case.
  const mapping =
    /\bconfound\w*\b/i.test(objective) &&
    !/\b(?:adjust\w*|control\w* for|account\w* for|with covariates?)\b/i.test(objective)
      ? objective.replace(
          /\b(?:interactions?|effect modification|non[- ]?linear\w*|curvature|quadratic)\b/gi,
          '',
        )
      : objective
  const selected = checkedSelection(proposal, columns, mapping, a)
  if (policy === 'adjusted' || policy === 'adjustedVerify') {
    const outcome = selected.plan.outcome
    const exposure =
      selected.kind === 'regression' ? selected.plan.exposure : selected.plan.predictor
    let adjust = selected.kind === 'regression' ? selected.plan.adjust : []
    const automatic = !adjust.length
    if (automatic) {
      if (
        !/\bconfound\w*\b/i.test(question) ||
        /\b(?:adjust\w*|covariates?|confound\w* (?:like|including|such as|for))\b/i.test(objective)
      )
        throw Error('Name the same adjustments in both files.')
      const cols = profile(a, 'common')
      adjust = columns
        .filter(
          (c) =>
            ![outcome, exposure].includes(c.id) &&
            c.kind !== 'category' &&
            candidateReason(cols[index(c.id)]),
        )
        .map((c) => c.id)
      if (!adjust.length || adjust.length > 4)
        throw Error(
          'Name one to four shared baseline adjustments so I can compare the same model in both files.',
        )
    }
    const first = [outcome, exposure, ...adjust]
    const fields = planningFields(b)
    const second = first.map(
      (key) => fields.find((f) => f.label === columns.find((c) => c.id === key)!.label)!.id,
    )
    const binary = columns.find((c) => c.id === outcome)!.kind === 'binary'
    const plan = {
      first,
      second,
      external: b.sha256!,
      binary,
      automatic,
      checks: [] as number[][][],
    }
    const { snapshot, report } = adjustedCohorts(a, plan, b)
    plan.checks = report.checks!
    const run = await makeRecord({
      input: a.sha256!,
      settings: { kind: 'adjustedCohorts', plan },
      report,
    })
    run.files = files
    const result = { ...snapshot, run }
    await reproduce(a, result, b)
    return { result, review: enabled && !/\bbrowser\b/i.test(question) }
  }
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
