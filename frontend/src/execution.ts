import { mixedGoal } from './mixed.ts'
import { multivariableGoal } from './regressionPlan.ts'
import { exploratoryGoal } from './exploratoryGoal.ts'
import type { Field } from './dataPlans.ts'
import { bootstrapDraft, bootstrapRequest } from './bootstrapRequest.ts'
import { directWorkflow, suggestsWorkflow } from './tableWorkflow.ts'
import { privateColumn } from './tableGuide.ts'
import { measurementIntent, requestedSchedule } from './measurementPlan.ts'
import { generatedGoal, requestsR } from './generatedAnalysis.ts'

export type PythonTarget = 'browser' | 'container' | 'podman' | 'docker'
export type PythonRoute = { target: PythonTarget; histogram: boolean }

// These are directions for a reviewed template. Never interpret prompt text as code.
export function intervalExecution(text: string) {
  if (
    text.length > 2000 ||
    /\b(?:never|avoid|without|not|don['’]t|slurm|nextflow|nf-core)\b/i.test(text)
  )
    return
  let goal = text
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .replace(/[.?!]+$/, '')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/, '')
    .replace(
      /^(?:using|from|in) (?:my|our|this|the) (?:uploaded |attached )?(?:csv|tsv|table|dataset|spreadsheet|data),? /,
      '',
    )
  let target: PythonTarget | undefined
  let conflict = false
  function location(raw: string) {
    const choice = raw.includes('browser')
      ? 'browser'
      : raw.includes('podman')
        ? 'podman'
        : raw.includes('docker')
          ? 'docker'
          : 'container'
    if (
      target &&
      target !== choice &&
      (target === 'browser' ||
        choice === 'browser' ||
        (target !== 'container' && choice !== 'container'))
    )
      conflict = true
    if (!target || choice !== 'container') target = choice
    return ''
  }
  goal = goal
    .replace(
      /^(?:use |using |in |run (?:this )?in )(?:an? |the |my |this )?(?:podman|docker|(?:server )?container|browser)(?: container)?(?: to |, |: )/,
      location,
    )
    .replace(/^(?:generate|create|write|run) (?:and run )?(?:a )?python script to /, '')
  let histogram = false
  // Accept both "with a histogram in Podman" and "in Podman with a histogram".
  for (let i = 0; i < 3; i++) {
    const before = goal
    goal = goal
      .replace(/ in the background$/, location)
      .replace(
        / (?:in|using|on|via) (?:an? |the |my |this )?(?:podman|docker|(?:server )?container|browser)(?: container)?$/,
        location,
      )
      .replace(
        /(?:,? and |, | with )(?:include |add |show |plot |generate |draw |make )?(?:a |the )?(?:300 dpi )?histogram$/,
        () => {
          histogram = true
          return ''
        },
      )
      .replace(
        / (?:from|using|in|on) (?:my|our|this|the) (?:uploaded |attached )?(?:csv|tsv|table|dataset|spreadsheet|data)$/,
        '',
      )
    if (before === goal) break
  }
  if (conflict || /\b(?:podman|docker|container|histogram|browser|background)\b/.test(goal)) return
  const request = bootstrapRequest(goal)
  if (!request) return
  const route: PythonRoute = { target: target ?? (histogram ? 'container' : 'browser'), histogram }
  return { goal, request, route }
}

export function intervalPlan(text: string, fields: Field[]) {
  const selection = intervalExecution(text)
  if (!selection) return
  const interval = bootstrapDraft(selection.goal, fields)
  if (!interval) return
  for (const key of ['x', 'y'] as const) {
    if (fields.some((f) => f.id === interval[key] && privateColumn(f.label))) interval[key] = ''
  }
  return { interval, route: selection.route }
}

export function routeLabel(route: PythonRoute) {
  if (route.target === 'browser') return 'Browser Python'
  if (route.target === 'podman') return 'Podman'
  if (route.target === 'docker') return 'Docker'
  return route.histogram ? 'Container with Seaborn' : 'Server container'
}

// Once the columns are available, prefer a complete, checked workflow over
// a single study that could answer only one clause of the question.
export function tableExecution(text: string, fields: Field[]) {
  if (requestsR(text)) {
    const goal = generatedGoal(text,true)
    if (goal?.verifyR) return {kind:'generated' as const, goal}
    return {kind:'blocked' as const, message:'R verification supports independent group comparisons, linear regression and linear versus quadratic fits. No calculation or transfer occurred.'}
  }
  if (mixedGoal(text,true)) return {kind:'mixed' as const}
  if (multivariableGoal(text,true)) return { kind: 'multivariable' as const }
  if (exploratoryGoal(text, true)) return { kind: 'exploratory' as const }
  const python = intervalPlan(text, fields)
  if (python) return { kind: 'python' as const, ...python }
  const goal = generatedGoal(text,true)
  if (goal) return { kind: 'generated' as const, goal }
  const measurement = measurementIntent(text)
  if (measurement === 'visits' && requestedSchedule(text)) return { kind: 'project' as const }
  if (/\b(?:slurm|nf[ -]?core|nextflow)\b/i.test(text)) {
    if (measurement) return { kind: 'project' as const }
    return {
      kind: 'blocked' as const,
      message:
        'This table cannot be submitted to an arbitrary Nextflow or Slurm job. Open a project chat for configured measurement workflows. No file was sent.',
    }
  }
  if (/\b(?:podman|docker|container|in the background)\b/i.test(text))
    return {
      kind: 'blocked' as const,
      message:
        'For a container calculation, request a data profile, a group comparison, a curve check, a bootstrap interval or a linear regression. Name the outcome, primary predictor and any adjustment columns. No calculation or transfer occurred.',
    }
  if (suggestsWorkflow(text)) {
    const workflow = directWorkflow(text, fields)
    if (workflow) return { kind: 'workflow' as const, workflow }
  }
}
