import { experimentGoal } from './experiment.ts'
import { outcomePlan, outcomeRequest } from './outcomeWorkflow.ts'
import { missingColumns, validateChoices, type Alias } from './workflowColumns.ts'
import { bindTemplate, type WorkflowTemplate } from './workflowTemplate.ts'
import { asksToCompareWorkflows } from './workflowComparison.ts'
import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, reproduce, type FilePin } from './chatReplay.ts'
import { index, modelPlan, schema } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement, profile } from './descriptive.ts'
import type { Snapshot } from './resultSummary.ts'
import { independentRisk } from './studyAnalysis.ts'
import { directStep, directWorkflow, suggestsWorkflow, type WorkflowPlan } from './tableWorkflow.ts'
import { matchHeaders, remapWorkflow, workflowRecord } from './workflowHistory.ts'

const repeat =
  /^(?:please )?(?:repeat|rerun|re-run|apply|run|reuse) (?:the same|the previous|that|this|the) (?:steps|analysis|workflow|pipeline) (?:on|with|for|using) this table[.!?]?$/i

// An explicit Python cross-check is a final step, never permission to ignore
// a requested engine, privacy constraint, filter, or other analysis.
const check =
  /(?:^|[,;.] *| +)(?:and then |then |and )?(?:verify|check|cross-check|double-check|reproduce)(?: (?:it|them|this|that|everything|(?:the |this |that |these |all |my )?(?:steps|workflow|comparison|differences|estimates|calculations|results|findings|numbers)))? (?:in|with|using) (?:browser )?python(?: in (?:this|the) browser)?[.!?]?$/i
const inPython =
  /^(?:(?:can|could|would) you )?(?:please )?(?:(?:use|run) (?:browser )?python to |(?:in|using) (?:browser )?python,? )/i

export function workflowDownloadIntent(text: string) {
  const request = text.toLowerCase().trim().replace(/\s+/g, ' ').replace(/[.!?]+$/, '')
  const target = /^(?:(?:can|could|would) you )?(?:please )?(?:download|export|give me|prepare|create) (?:a |the |this |my )?(.+?)(?: please)?$/.exec(request)?.[1]
  if (!target) return
  if (/^(?:(?:workflow|comparison|analysis|results) as (?:a |an )?)?(?:checked |verified )?(?:workflow |analysis )?(?:zip(?: file| archive)?|reproducibility (?:package|archive|bundle))$/.test(target))
    return 'zip'
  const script = /^(?:workflow |comparison |analysis )?(r|python) (?:script|program|code)(?: for (?:this|the) (?:workflow|analysis|comparison))?$/.exec(target)
  if (script) return script[1] === 'r' ? 'r' : 'python'
}

function workflowRequest(request: string) {
  const text = request.trim()
  const goal = text
    .replace(inPython, '')
    .replace(check, '')
    .replace(/ (?:using|in) (?:browser )?python[.!?]?$/i, '')
    .trim()
  return { goal, python: goal !== text }
}

export function compareFollowup(text: string, savedComparison: boolean) {
  if (text.length > 2000 || text.includes('@')) return
  const { goal, python } = workflowRequest(text.trim().replace(/\s+/g, ' '))
  if (savedComparison) {
    const request = text
      .trim()
      .replace(/\s+/g, ' ')
      .replace(/^(?:(?:can|could|would) you )?(?:please )?(?:now,? )?/i, '')
    if (request && !request.replace(check, '')) return { action: 'verify' as const, python: true }
  } else if (asksToCompareWorkflows(goal)) return { action: 'compare' as const, python }
}

// "Compare X by Y" asks for the overall and grouped summaries in a descriptive
// workflow. Keep ordinary two-group requests on the existing study-analysis path.
function groupedGoal(goal: string) {
  const match =
    /^(?:(?:can|could|would) you )?(?:please )?(?:compare|plot|box ?plot of) ([\p{L}\d _.-]+?) by ([\p{L}\d _.-]+?)(?: in this table)?[.!?]?$/iu.exec(
      goal,
    )
  if (match && !suggestsWorkflow(goal))
    return 'Summarize ' + match[1] + ', compare ' + match[1] + ' by ' + match[2]
}

export function codedGroupGoal(table: Dataset, question: string) {
  if (question.length > 2000 || !question.includes('this table')) return
  const goal = groupedGoal(question)
  if (!goal) return
  const fields = schema(table)
  const plan = directWorkflow(goal, fields, true)?.plan
  const y = plan?.steps[1]?.y
  if (!y || fields[index(y)].kind !== 'number') return
  const values = table.rows.map((row) => row[index(y)]).filter((v) => !isMissing(v, 'common'))
  if (new Set(values).size > 2 || /\b(?:box ?)?plot\b/i.test(question)) return goal
}

export function librarySteps(request: string) {
  if (request.length > 2000) return
  const { goal: raw, python } = workflowRequest(request)
  const goal = check.test(request.trim()) ? (groupedGoal(raw) ?? raw) : raw
  const base = goal.replace(/,? (?:and |then )(?:write|prepare|create|generate|update|revise) (?:(?:a|the) )?(?:(?:scientific|research|reproducible) )?report[.!?]?$/i, '')
  const focused = experimentGoal(base) ?? base.replace(/(?:,? (?:and |then )|[.?!] |(?<=this table) )(?:(?:follow[ -]up(?: on)?|investigate|explore|check) (?:any |the )?(?:unexpected|surprising|conflicting|contradictory) (?:findings|patterns|results)|(?:run|try|test|compare|execute) (?:alternative (?:analyses|methods)|sensitivity checks)|(?:check|see) which (?:findings|conclusions|results) hold up)(?: (?:using|in|with) (?:R and Python|Python and R))?(?: (?:on|through|using) (?:the )?shared runner)?[.!?]?$/i, '')
  const outcome = outcomeRequest(focused)
  if (outcome && focused !== base)
    return { action: 'explore', goal: focused, outcome, python: true, investigate: true, alternatives: true } as const
  if (outcome) return { action: 'explore', goal: focused, outcome, python: true, ...(focused !== goal ? {investigate: true} : {}) } as const
  if (repeat.test(goal)) return { action: 'repeat', goal, python } as const
  if (!suggestsWorkflow(goal)) return
  if (
    !/^(?:(?:can|could|would) you )?(?:please )?(?:(?:using|in|from) this table,? )?(?:summari[sz]e|count|compare|plot|correlate) /i.test(
      goal,
    )
  )
    return
  if (
    /\b(?:podman|docker|container|python|slurm|nextflow|storage|server|no download|without downloading|review|local only|offline|never|do not|don['’]t|without|sensitive|private|confidential|no saving|avoid)\b/i.test(
      goal,
    )
  )
    return
  return { action: 'compose', goal, python } as const
}

export type Execution = 'auto' | 'local' | 'remote'

// Only extract an explicit execution instruction at the edge of a request.
// All remaining clauses must still bind to real columns before anything runs.
export function projectWorkflow(request: string) {
  if (
    request.length > 2000 ||
    /\b(?:without|except|never|avoid|not|don['’]t|sensitive|confidential|private|no download|from storage|offline)\b/i.test(
      request,
    )
  )
    return
  const target =
    /(?:[,;.] *| +)(?:(?:and then|and|then) )?(?:(?:run|verify|check)(?: it| this| the results?)? )?(?:on|in|using|with) (?:a |the |this )?(local (?:container|runner)|remote (?:worker|runner|agent|node)|shared runner|browser(?: only)?)[.!?]?$/i
  const engine =
    /(?:[,;.] *| +)(?:(?:then|and then|and) )?(?:(?:run|verify|check|cross-check|reproduce)(?: it| this| the results?| these steps)? )?(?:in|using|with) (?:R and Python|Python and R|R)[.!?]?$/i
  const prefix =
    /^(?:(?:please )?use (?:R and Python|Python and R) to |(?:please )?run (?:an? )?(?:R and Python|Python and R) pipeline (?:on|using) this table[:,]? +)/i
  const choice = request.match(target)?.[1].toLowerCase()
  const body = request.replace(target, '')
  const verify = engine.test(body) || prefix.test(body)
  if (verify && choice?.startsWith('browser'))
    throw Error(
      'R verification needs a project runner. Remove the R check to keep the workflow in the browser.',
    )
  const execution: Execution = choice?.startsWith('remote')
    ? 'remote'
    : choice?.startsWith('local')
      ? 'local'
      : 'auto'
  let goal = body.replace(prefix, '').replace(engine, '').trim()
  if (verify) goal = goal.replace(/^use python to /i, '')
  if (/\b(?:remote|runner|container|browser|only|python|slurm|nextflow)\b/i.test(goal)) return
  if (choice || verify) {
    const compare = /^(?:please )?compare ([\p{L}\d _.-]+?) by /iu.exec(goal)
    if (compare) goal = 'Summarize ' + compare[1] + ', ' + goal.replace(/^please /i, '')
  }
  const steps = librarySteps(goal)
  if (steps?.action !== 'compose' || steps.python) return
  return {
    steps,
    execution,
    browserOnly: !!choice?.startsWith('browser'),
    verify: verify || (!!choice && !choice.startsWith('browser')),
  }
}

export function comparisonGoal(raw: string) {
  if (raw.length > 2000) return
  const { goal: text, python } = workflowRequest(raw)
  // Multiple references inserted by the file picker are space-separated.
  const end =
    / (?:(?:across|between|in|for) )?this table(?: and | vs\.? | versus |, | )this table[.!?]?$/i
  const start = /^(?:(?:across|in|using|for) )?this table(?: and |, | )this table,? /i
  if (/\b(?:boxplot|plot|graph)\b/i.test(text)) return
  const goal = end.test(text) ? text.replace(end, ' in this table') : text.replace(start, '')
  if (goal === text) return
  // One grouped comparison is enough to specify an overall and stratified workflow.
  const request = librarySteps(groupedGoal(goal) ?? goal)
  if (request?.action === 'compose') return { goal: request.goal, python: python || request.python }
}

export async function compareLibraryResults(
  a: Dataset,
  first: Snapshot,
  b: Dataset,
  second: Snapshot,
): Promise<Snapshot> {
  const left = first.run,
    right = second.run
  if (
    !b.sha256 ||
    left?.settings.kind !== 'workflow' ||
    right?.settings.kind !== 'workflow' ||
    !left.settings.rowCoverage ||
    !right.settings.rowCoverage ||
    left.settings.checks?.length ||
    right.settings.checks?.length ||
    left.files?.length !== 1 ||
    right.files?.length !== 1 ||
    left.files[0].id === right.files[0].id
  )
    throw Error('Compare two consecutive descriptive workflows on different library files.')
  await reproduce(a, first)
  await reproduce(b, second)
  return saveComparison(a, b, left.settings.plan, right.settings.plan, [
    left.files[0],
    right.files[0],
  ])
}

export function compareLibraryInputs(a: Dataset, b: Dataset, question: string, files: FilePin[]) {
  for (const table of [a, b]) {
    const risk = independentRisk(table, profile(table, 'common'))
    if (risk) throw Error(risk)
  }
  return saveComparison(a, b, compose(a, question), compose(b, question), files)
}

export async function applyTemplate(
  template: WorkflowTemplate,
  tables: Dataset[],
  files: FilePin[],
  aliases: Alias[] = [],
): Promise<Snapshot> {
  if (!tables.length || tables.length > 2 || tables.length !== files.length)
    throw Error('Choose one or two library tables for the workflow.')
  validateChoices(missingColumns(template, tables), aliases)
  const plans = tables.map((table, i) =>
    bindTemplate(
      template,
      table,
      aliases.filter((a) => a.file === (i ? 'B' : 'A')),
    ),
  )
  if (tables.length === 2)
    return saveComparison(tables[0], tables[1], plans[0], plans[1], files, aliases)
  const result = await calculateWorkflow(tables[0], plans[0], aliases)
  result.run.files = files
  return result
}

// Apply the same checks to newly composed, edited, repeated and templated
// analyses. Do not convert codes to numbers or assign ordinal meaning.
function checkGroupCodes(table: Dataset, plan: WorkflowPlan) {
  for (const step of plan.steps) {
    if (step.operation !== 'groups' || !step.y) continue
    const i = index(step.y)
    const values = table.rows.map((row) => row[i]).filter((v) => !isMissing(v, step.missing))
    const labels = new Set(values)
    const numeric = [...labels].filter((v) => measurement(v) !== null)
    if (new Set(numeric.map(Number)).size !== numeric.length)
      throw Error('Check ' + table.columns[i] + '. The same numeric code has multiple spellings.')
    if (numeric.length !== labels.size || numeric.some((v) => /^0\d/.test(v))) continue
    if (
      numeric.some((v) => !/^(?:0|[1-9]\d*)$/.test(v) || !Number.isSafeInteger(Number(v))) ||
      labels.size === values.length
    )
      throw Error(
        'Check ' +
          table.columns[i] +
          '. Use repeated nonnegative integer codes or text labels for groups. To compare continuous measurements, ask for a correlation.',
      )
  }
}

export async function saveComparison(
  a: Dataset,
  b: Dataset,
  first: WorkflowPlan,
  second: WorkflowPlan,
  files: FilePin[],
  aliases: Alias[] = [],
  investigation?: import('./workflowComparison').ComparisonPlan['investigation'],
): Promise<Snapshot> {
  if (!b.sha256 || files.length !== 2 || files[0].id === files[1].id)
    throw Error('Use two different library files with verifiable fingerprints.')
  checkGroupCodes(a, first)
  checkGroupCodes(b, second)
  const settings = {
    kind: 'workflowComparison' as const,
    ...(aliases.length ? { aliases } : {}),
    plan: {
      first,
      second,
      external: b.sha256,
      ...(investigation ? { investigation } : {}),
      ...(first.steps.some((s) => s.operation === 'groups')
        ? { standardize: 'pooled' as const }
        : {}),
    },
  }
  const { snapshot, report } = recalculate(a, settings, false, undefined, b)
  const run = await makeRecord({ input: a.sha256, settings, report })
  run.files = files
  return { ...snapshot, run }
}

function compose(table: Dataset, question: string) {
  const draft = directWorkflow(question, schema(table), true)
  const plots = question.match(/\b(?:box ?)?plot\b/gi) ?? []
  if (!draft || plots.length > 1)
    throw Error(
      'I couldn’t match every step. Name two to four summaries, counts, comparisons by group or correlations with at most one plot. No partial result was saved.',
    )
  const plan = draft.plan
  if (!plots.length && !plan.steps.some((s) => s.operation === 'scatter')) {
    const grouped = plan.steps.findIndex((s) => s.operation === 'groups')
    if (grouped >= 0) plan.focus = grouped
  }
  return plan
}

async function reuse(table: Dataset, original: Dataset, saved: Snapshot) {
  const prior = await reproduce(original, saved)
  if (prior.kind !== 'workflow' || prior.checks?.length || !saved.run?.files?.length)
    throw Error('Repeat a descriptive workflow from a library table in this conversation.')
  const record = await workflowRecord(original, prior.plan, prior.results)
  const bindings = matchHeaders(record, table)
  const old = schema(original),
    next = schema(table)
  for (const [field, id] of Object.entries(bindings)) {
    if (!id || old.find((f) => f.id === field)?.kind !== next.find((f) => f.id === id)?.kind)
      throw Error(
        'Check the header and data type for “' +
          record.labels[field] +
          '”. Repeat requires the same column names and types.',
      )
  }
  return remapWorkflow(record, table, bindings)
}

export async function runLibrarySteps(
  table: Dataset,
  question: string,
  previous?: { table: Dataset; saved: Snapshot },
): Promise<Snapshot> {
  const request = librarySteps(question)
  if (!request || (request.python && request.action !== 'explore') || (request.action === 'repeat') !== !!previous)
    throw Error('Start with a descriptive workflow on a library table in this conversation.')
  if (!table.sha256) throw Error('Use a secure browser to verify library files.')
  const risk = independentRisk(table, profile(table, 'common'))
  if (risk) throw Error(risk)
  if (request.action === 'explore')
    return calculateWorkflow(table, outcomePlan(table, request.outcome), [], true)
  const plan: WorkflowPlan = previous
    ? await reuse(table, previous.table, previous.saved)
    : compose(table, question)
  return calculateWorkflow(table, plan)
}

async function calculateWorkflow(table: Dataset, plan: WorkflowPlan, aliases: Alias[] = [], screen=false) {
  checkGroupCodes(table, plan)
  const settings = {
    kind: 'workflow' as const,
    plan,
    rowCoverage: true,
    sharedRows: true,
    ...(screen ? {screen:'coverage-v1' as const} : {}),
    ...(aliases.length ? { aliases } : {}),
  }
  const { snapshot, figure, report } = recalculate(table, settings, true)
  if (figure && !fitsChat(figure))
    throw Error('This figure exceeds the chat limit. No partial workflow was saved.')
  const run = await makeRecord({ input: table.sha256, settings, report })
  return { ...snapshot, figure, run }
}

type Change =
  | { action: 'show' | 'remove'; index: number }
  | { action: 'append'; clause: string }
  | { action: 'replace'; index: number; clause: string }
  | { action: 'verify' }

export type WorkflowEdit = { python: boolean; change: Change } | { error: string }

// Recognize an edit only in the context of a pinned descriptive workflow.
// An unsupported qualifier must not become a more permissive calculation.
export function workflowEdit(text: string): WorkflowEdit | undefined {
  if (text.includes('@') || text.length > 2000) return
  const raw = text
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/^(?:(?:can|could|would) you )?(?:please )?(?:now,? )?/i, '')
  if (raw && !raw.replace(check, '')) return { change: { action: 'verify' }, python: true }
  const goal = raw.replace(check, '').replace(inPython, '')
  const python = goal !== raw
  const q = goal.replace(/[.!?]$/, '')
  const numbered = q.match(
    /^(show|select|display|remove|drop|delete) (?:the (?:chart|plot|figure) (?:from|for) )?step (\d+)$/i,
  )
  if (numbered) {
    const remove = /^(?:remove|drop|delete)$/i.test(numbered[1])
    if (remove && !/^(?:remove|drop|delete) step /i.test(q)) return
    return {
      python,
      change: {
        action: remove ? 'remove' : 'show',
        index: Number(numbered[2]) - 1,
      },
    }
  }
  const replace = q.match(/^(?:replace|change) step (\d+) (?:with|to) (.+)$/i)
  const append = q.match(
    /^(?:(?:also |and )?(?:add|append)(?: (?:a |another )?step(?: to (?:this|the) workflow)?[,:]?)? |also |and then )(.+)$/i,
  )
  const plot = /^(?:plot|graph) .+ (?:versus|vs|against|by) .+$/i.test(q)
  if (
    !replace &&
    !append &&
    !plot &&
    !/^(?:replace|change|remove|drop|show|display|select|delete) step \d+\b/i.test(q)
  )
    return
  const clause = (replace?.[2] ?? append?.[1] ?? (plot ? q : ''))
    .replace(/^(?:a )?(?:scatter ?)?plot of /i, 'plot ')
    .replace(/^graph /i, 'plot ')
    .replace(/^plot (.+?) by (.+)$/i, 'compare $1 by $2')
    .replace(/^(?:a )?summary of /i, 'summarize ')
    .replace(/^(?:a )?comparison of /i, 'compare ')
    .replace(/^(?:a )?count of /i, 'count ')
    .replace(/^(?:a )?correlation between /i, 'correlate ')
  if (append && !/^(?:summari[sz]e|count|compare|plot|correlate) /i.test(clause)) return
  if (
    (append || plot) &&
    /\b(?:pubmed|papers?|publications?|published|literature|studies|articles?)\b/i.test(clause)
  )
    return
  if (
    !clause ||
    /[<>=;]|\b(?:do not|don['’]t|never|avoid|without|no|only|where|excluding|filter|(?:in|using|with) (?:base )?r|private|sensitive|confidential|podman|docker|container|slurm|nextflow|python|server|storage|offline)\b/i.test(
      q,
    )
  )
    return {
      error:
        'I couldn’t apply that request as a single browser workflow change. No file was opened. Try “Show step 2” or “Add a summary of [column]”.',
    }
  return {
    python,
    change: replace
      ? { action: 'replace', index: Number(replace[1]) - 1, clause }
      : { action: 'append', clause },
  }
}

export async function reviseWorkflow(
  table: Dataset,
  saved: Snapshot,
  change: Change,
): Promise<Snapshot> {
  const run = saved.run
  if (
    run?.settings.kind !== 'workflow' ||
    !run.settings.rowCoverage ||
    run.settings.checks?.length ||
    run.files?.length !== 1 ||
    run.settings.plan.steps.some((s) => s.missing !== 'common' || s.operation === 'followup')
  )
    throw Error('Select a descriptive workflow saved from one library file.')
  await reproduce(table, saved)
  if (change.action === 'verify') return { ...saved, run: { ...run } }
  const steps = [...run.settings.plan.steps]
  let focus = run.settings.plan.focus
  if ('index' in change && (change.index < 0 || change.index >= steps.length))
    throw Error('Choose a step from 1 to ' + steps.length + '.')
  if (change.action === 'show') {
    focus = change.index
  } else if (change.action === 'remove') {
    if (steps.length === 2)
      throw Error(
        'Keep at least two workflow steps. Replace one or ask a new question about the file.',
      )
    steps.splice(change.index, 1)
    if (focus > change.index) focus--
    if (focus >= steps.length) focus = steps.length - 1
  } else if ('clause' in change) {
    const fields = schema(table)
    const raw = directStep(change.clause, fields, true)
    if (!raw)
      throw Error(
        'I couldn’t match that step to the original table. Use exact column names and one unfiltered step.',
      )
    const step = modelPlan(raw, fields)
    const prior = steps.findIndex(
      (s) => s.x === step.x && s.y === step.y && s.operation === step.operation,
    )
    if (prior >= 0 && change.action === 'replace' && prior !== change.index)
      throw Error(
        'This calculation is already step ' + (prior + 1) + '. Choose a different replacement.',
      )
    if (prior < 0 && change.action === 'append' && steps.length >= 4)
      throw Error('This workflow has four steps. Replace or remove a step first.')
    focus = prior >= 0 ? prior : change.action === 'append' ? steps.length : change.index
    steps[focus] = step
  }
  const result = await calculateWorkflow(table, { steps, focus })
  result.run.files = run.files
  return result
}
