import { adjustedTrialGoal, iterativeRequest } from './experiment.ts'
import {
  checkedSelection,
  planningFields,
  planningGoal,
  type Accepted,
  type Field,
} from './computationalPlan.ts'
import { cohortScope, requireCoverage, withCoverage } from './requestMatch.ts'
import { adjustedCohorts, type AdjustedPlan } from './adjustedCohorts.ts'
import { candidateReason } from './regressionPlan.ts'
import { profile } from './descriptive.ts'
import { index } from './dataPlans.ts'
import { makeRecord, reproduce, type FilePin } from './chatReplay.ts'
import { saveComparison } from './libraryWorkflow.ts'
import type { Turn } from './api'
import type { Dataset } from './dataset.ts'
import type { WorkflowPlan } from './tableWorkflow.ts'
import { projectCheck } from './workflowComparison.ts'

// Flag reuse visible in this conversation even if a file has been renamed.
// Absence of a match cannot establish independence or prior non-use.
export function previouslyAnalyzed(turns: Pick<Turn, 'attachment'>[], digest: string) {
  return turns.some(({ attachment: a }) => {
    if (!a) return false
    const plan = a.run?.settings.plan
    return (
      a.run?.input === digest ||
      (plan &&
        (('external' in plan && plan.external === digest) ||
          ('transport' in plan && plan.transport === digest))) ||
      [a.inspection, a.librarySource, a.joinedSource, ...(a.additionalSources ?? [])].some(
        (s) => s?.sha256 === digest,
      )
    )
  })
}

const adjustedCurve = /\badjusted (?:prediction )?curves?\b/i
const wantsCurve =
  /\b(?:splines?|non[- ]?linear\w*|curvature|prediction curves?|adjusted curves?)\b/i
function trialObjective(goal: string) {
  const base = adjustedTrialGoal(goal)
  if (base === undefined || !base || /\bbrowser\b/i.test(base)) return base
  if (iterativeRequest(goal) || !/\bconfounding\b/i.test(goal)) return base
  const policy = basicCohortGoal(base)
  return policy === 'adjusted' || policy === 'adjustedVerify' ? base : base + '. Check confounders.'
}

export function cohortGoal(goal: string) {
  const base = trialObjective(goal)
  if (base === undefined) return basicCohortGoal(goal)
  if (!base || /\bbrowser\b/i.test(base)) return
  const policy = basicCohortGoal(base)
  if (policy === 'adjusted' || policy === 'adjustedVerify') return 'adjustedVerify'
  if (iterativeRequest(goal) && (policy === 'auto' || policy === 'verify')) return 'verify'
}

function basicCohortGoal(goal: string) {
  // Two files can be participant and visit tables. A request to adjust a trend
  // does not imply independent populations or permit a row-level comparison.
  if (
    /\b(?:over time|across visits|longitudinal|repeated (?:visits|measurements?|measures?)|time[ -](?:varying|updated|dependent)|mixed[ -]effects?|random (?:slopes?|intercepts?)|within[ -](?:person|participant)|missing visits?)\b/i.test(
      goal,
    )
  )
    return
  const curve = wantsCurve.test(goal)
  // Spline comparisons freeze the first file. Do not accept arbitrary
  // prediction tasks, custom knots or reversed training and test roles.
  if (
    curve &&
    /\b(?:knots?|penalized|smoothing|train\w* (?:on |in )?(?:the )?(?:second|B)|validat\w* (?:on |in )?(?:the )?(?:first|A))\b/i.test(
      goal,
    )
  )
    return
  const [before, between] = goal.split('this table')
  if (
    curve &&
    (/\b(?:test|validat\w*|score) (?:it |the (?:model|curve|pattern) )?(?:in |on |using |against )?$/i.test(
      before,
    ) ||
      /\b(?:fit|train\w*) (?:it |the (?:model|curve|pattern) )?(?:on|in|using) $/i.test(
        between ?? '',
      ))
  )
    return
  const request = curve
    ? goal.replace(
        /\b(?:validate|validation|external(?:ly)?|prediction curves?|(?:restricted |natural )?(?:cubic )?splines?)\b/gi,
        'curve',
      )
    : goal
  if (
    (goal.match(/this table/g) ?? []).length !== 2 ||
    !/\b(?:across|between|both|curve|each|cohorts?|replicat\w*|consisten\w*|compare|choose|investigat\w*|adjust\w*|confound\w*|account\w* for|control\w* for)\b/i.test(
      request,
    ) ||
    !/\b(?:associat\w*|relation\w*|correlat\w*|tracks?|differs?|vary|varies|linked|related|comparison|groups?|by|versus|vs|curve|regress\w*|adjust\w*|odds|confound\w*|non[- ]?linear\w*)\b/i.test(
      request,
    ) ||
    /\b(?:pool\w*|merge\w*|join\w*|align\w*|overlap|linked (?:files|tables)|dictionar\w*|overall|combine\w*|test for heterogeneity|validate|predict\w*|browser python|python in (?:the )?browser)\b/i.test(
      request,
    )
  )
    return
  const worker = /\b(?:R|Python|runner|container|isolated)\b/i.test(goal)
  const browser = /\bbrowser\b/i.test(goal)
  if (worker && browser) return
  const plain = request
    .replace(/\bmultiple imputation\b/gi, '')
    .replace(/\b(?:r|python|correlation)\b/gi, '')
  if (!planningGoal('Investigate association. ' + plain)) return
  if (
    adjustedCurve.test(goal) ||
    /\b(?:adjust\w* (?:for|by)|control\w* for|account\w* for|with covariates?|confound\w*)\b/i.test(
      goal,
    )
  )
    return /\b(?:correlations?|python)\b/i.test(goal)
      ? undefined
      : worker
        ? 'adjustedVerify'
        : 'adjusted'
  if (
    /\b(?:splines?|prediction curves?|adjusted curves?|interactions?|effect modification|imput\w*)\b/i.test(
      goal,
    )
  )
    return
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
  reused = false,
  accepted?: Accepted,
) {
  const request = question
  const policy = cohortGoal(question)
  if (!policy || ((policy === 'verify' || policy === 'adjustedVerify') && !enabled))
    throw Error(
      'This check needs two tables in one project with a shared R and Python runner and editor access. No job was submitted.',
    )
  question = trialObjective(question) ?? question
  const columns = sharedFields(a, b)
  const proposal =
    accepted?.selection ??
    (await ask({
      target: 'computation',
      cohorts: 2,
      question,
      columns,
    }))
  const objective = question
    .replace(/\badjusted (?:prediction )?curves?\b/gi, 'curve')
    .replace(/\b(?:(?:with|using) )?(?:natural |restricted )?(?:cubic )?splines?\b/gi, '')
    .replace(
      /\b(?:and |then )?(?:externally )?(?:validate|test|score) (?:it |the (?:model|curve|pattern) )?(?:in|on|using|against) this table\b/gi,
      '',
    )
    .replace(/\b(?:and )?(?:verify|check|validate) (?:with|using|in) R\b/gi, '')
    .replace(
      /\b(?:adjust\w* (?:for|by)|control\w* for|account\w* for) (?:potential |possible |likely |baseline )?confounders?\b/gi,
      'check confounders',
    )
    .replace(
      /\b(?:(?:across|between|in|for|using|on) (?:both )?)?this table(?: and | vs\.? | versus |, | )this table\b/gi,
      '',
    )
    .replace(/\b(?:in|on|using) this table\b/gi, '')
  // An unnamed confounding request delegates baseline screening to the
  // browser. The model supplies only the response and exposure in this case.
  const screenBaseline = adjustedCurve.test(question) || /\bconfound\w*\b/i.test(objective)
  const mapping =
    screenBaseline &&
    !/\b(?:adjust\w*|control\w* for|account\w* for|with covariates?)\b/i.test(objective)
      ? objective.replace(
          /\b(?:interactions?|effect modification|non[- ]?linear\w*|curvature|quadratic)\b/gi,
          '',
        )
      : objective
  const selected = checkedSelection(proposal, columns, mapping, a)
  const roles =
    selected.kind === 'regression'
      ? [selected.plan.outcome, selected.plan.exposure, ...selected.plan.adjust]
      : [selected.plan.outcome, selected.plan.predictor]
  const titles = roles.map((key) => columns.find((c) => c.id === key)!.label)
  const adjusted = policy === 'adjusted' || policy === 'adjustedVerify'
  const parts = requireCoverage(
    request,
    a,
    cohortScope(
      a,
      roles,
      `${adjusted ? 'the same adjusted model' : 'the same comparison'} of ${titles[0]} and ${titles[1]} in both files`,
    ),
    accepted?.parts,
    proposal,
  )
  if (adjusted) {
    const outcome = selected.plan.outcome
    const exposure =
      selected.kind === 'regression' ? selected.plan.exposure : selected.plan.predictor
    let adjust = selected.kind === 'regression' ? selected.plan.adjust : []
    const automatic = !adjust.length
    if (automatic) {
      if (
        !screenBaseline ||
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
    const plan: AdjustedPlan = {
      first,
      second,
      external: b.sha256!,
      binary,
      automatic,
      checks: [],
      ...(columns.find((c) => c.id === exposure)!.kind === 'continuous'
        ? { spline: 'unavailable' as const, ...(reused ? { reused: true as const } : {}) }
        : {}),
    }
    if (!plan.spline && wantsCurve.test(question))
      throw Error(
        'A spline needs a continuous exposure. Choose a measurement with at least eight distinct values.',
      )
    const { snapshot, report } = adjustedCohorts(a, plan, b, undefined, true)
    if (report.transfer) plan.repair = report.transfer.repair ?? 'withheld'
    if (report.transfer?.probes) plan.probes = report.transfer.probes
    plan.checks = report.checks!
    if (report.prediction) plan.spline = report.prediction.curve
    const run = await makeRecord({
      input: a.sha256!,
      settings: { kind: 'adjustedCohorts', plan },
      report,
    })
    run.files = files
    const result = withCoverage({ ...snapshot, run }, parts)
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
  const result = withCoverage(
    await saveComparison(a, b, workflow(a), workflow(b), files, [], route),
    parts,
  )
  const verified = await reproduce(a, result, b)
  if (verified.kind !== 'workflowComparison') throw Error('The saved comparison did not reproduce.')
  return { result, review: projectCheck(verified.report, route).review }
}
