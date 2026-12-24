import { fitsChat } from './chatFigures.ts'
import { makeRecord, recalculate, reproduce } from './chatReplay.ts'
import { schema } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { profile } from './descriptive.ts'
import type { Snapshot } from './resultSummary.ts'
import { independentRisk } from './studyAnalysis.ts'
import { directWorkflow, suggestsWorkflow, type WorkflowPlan } from './tableWorkflow.ts'
import { matchHeaders, remapWorkflow, workflowRecord } from './workflowHistory.ts'

const repeat =
  /^(?:please )?(?:repeat|rerun|re-run|apply|run|reuse) (?:the same|the previous|that|this|the) (?:steps|analysis|workflow|pipeline) (?:on|with|for|using) this table[.!?]?$/i

// An explicit Python cross-check is a final step, never permission to ignore
// a requested engine, privacy constraint, filter, or other analysis.
const check =
  /(?:[,;.] *| +)(?:and then |then |and )?(?:verify|check|cross-check|double-check|reproduce)(?: (?:it|them|everything|(?:the |these |all |my )?(?:steps|workflow|estimates|calculations|results|findings|numbers)))? (?:in|with|using) (?:browser )?python(?: in (?:this|the) browser)?[.!?]?$/i
const inPython =
  /^(?:(?:can|could|would) you )?(?:please )?(?:(?:use|run) (?:browser )?python to |(?:in|using) (?:browser )?python,? )/i

export function librarySteps(request: string) {
  if (request.length > 2000) return
  const text = request.trim()
  const goal = text
    .replace(inPython, '')
    .replace(check, '')
    .replace(/ (?:using|in) (?:browser )?python[.!?]?$/i, '')
    .trim()
  const python = goal !== text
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

function compose(table: Dataset, question: string) {
  const draft = directWorkflow(question, schema(table))
  if (!draft || (question.match(/\bplot\b/gi) ?? []).length > 1)
    throw Error(
      'I couldn’t match every step. Name two to four summaries, counts, comparisons by group or correlations with at most one plot. No partial result was saved.',
    )
  const plan = draft.plan
  if (!plan.steps.some((s) => s.operation === 'scatter')) {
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
  if (!request || request.python || (request.action === 'repeat') !== !!previous)
    throw Error('Start with a descriptive workflow on a library table in this conversation.')
  if (!table.sha256) throw Error('Use a secure browser to verify library files.')
  const risk = independentRisk(table, profile(table, 'common'))
  if (risk) throw Error(risk)
  const plan: WorkflowPlan = previous
    ? await reuse(table, previous.table, previous.saved)
    : compose(table, question)
  const settings = { kind: 'workflow' as const, plan, rowCoverage: true, sharedRows: true }
  const { snapshot, figure, report } = recalculate(table, settings, true)
  if (figure && !fitsChat(figure))
    throw Error('This figure exceeds the chat limit. No partial workflow was saved.')
  const run = await makeRecord({ input: table.sha256, settings, report })
  return { ...snapshot, figure, run }
}
