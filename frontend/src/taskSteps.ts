import type { Turn } from './api'
import type { FoundStudy } from './geoStudies'
import type { Verdict } from './projectStudy'

export type StepState = 'pending' | 'running' | 'done' | 'failed' | 'skipped'
export type ResearchStep = {
  id: string
  title: string
  kind: 'analysis' | 'literature' | 'lookup' | 'method'
  question: string
  why: string
  state: StepState
  // It doesn't need another step, so it can run beside others.
  alone?: boolean
  // The question in this chat that did the step, and earlier tries that were stopped.
  turn?: string
  past?: string[]
  // Set when a result, and not the first plan, led to this step.
  added?: boolean
  changed?: string
  planned?: string
  outcome?: string
  finding?: string
  // The public database that a lookup reads, and the names it sends there.
  database?: string
  names?: string[]
  // A table that this step saves for later ones, and those that it read from earlier ones.
  saves?: string
  // Whether the finished step did save it, so that later steps can read it.
  saved?: boolean
  from?: { name: string; step: number }[]
  // What an analysis takes from papers that an earlier step reads, and what was found there.
  needs?: string[]
  values?: import('./PaperValues').PaperValue[]
}
export type ResearchTask = DataNotes & {
  state: 'planning' | 'ready' | 'running' | 'paused' | 'done'
  review: boolean
  literature: boolean
  approach: string
  steps: ResearchStep[]
  // What the researcher said while it ran, and what Solvio did about it.
  notes: { text: string; after: number; used?: boolean; reply?: string }[]
  asked?: string
  // Files that the planner asks for, and later what the researcher did with them.
  suggested?: SuggestedFile[]
  offered?: (SuggestedFile & { added: boolean })[]
  notice?: string
  // Why the task pauses once the steps that still run have finished.
  held?: string
  report?: string
  // Earlier answers in the project that the plan could use.
  study?: { read?: { id: string; thread: string; asked: string }[] }
  // The finding that this task repeats on other data, and the plan for it.
  repeat?: RepeatedFinding
}
export type RepeatedFinding = {
  first: { entry: string; thread: string; asked: string; name: string; files: string[]; data?: string[]; rows: number }
  columns?: ColumnPair[]
  // What can't be the same as in the first analysis.
  differs?: string[]
  // How the verdict is reached, how likely the data show the effect, and how new the data are.
  rule?: string
  chance?: string
  notes?: string[]
  // When the researcher fixed the plan. Nothing can change it after that.
  fixed?: string
}
export type ColumnPair = { first: string; now: string; note: string }
// What Solvio noticed in the files, and what they don't hold. Older tasks and reports have neither.
export type DataNotes = {
  look?: { file: string; text: string }[]
  absent?: { name: string; why: string }[]
}
export type ResearchReport = DataNotes & {
  answer: string
  // Older reports have none of the next five.
  title?: string
  certainty?: { level: 'low' | 'moderate' | 'high'; why: string; lowered?: string[] }
  // Figures that a step drew.
  figures?: { step: number; turn: string; name: string; caption: string; width: number; height: number }[]
  // Estimates that Solvio draws on one axis.
  chart?: { caption: string; rows: ChartRow[] }
  record?: {
    summary: string
    steps: {
      step: number
      title: string
      method: string
      assumes: string[]
      rows: { file: string; read: number; used: number; excluded: { reason: string; n: number }[] }[]
      groups: { label: string; n: number }[]
    }[]
    // What the analyses took from papers.
    values?: import('./PaperValues').PaperValue[]
  }
  findings: { text: string; steps: number[]; passages?: import('./PaperValues').PaperPlace[] }[]
  unsettled: string[]
  next: string[]
  removed: number
  // How this fits earlier answers in the project, and what counting all its tests changes.
  earlier?: { id: string; thread: string; asked: string; fit: 'agrees' | 'differs' | 'adds'; text: string }[]
  study?: { text?: string }
  // The first result beside the new one, with the verdict that Solvio reached by the fixed rule.
  repeat?: {
    verdict: Verdict
    label: string
    text: string
    name: string
    rows: { source: string; shown: string }[]
    used: number[]
    // What was counted, if not rows: people or samples of a public study.
    counted?: string
    files: string[][]
    entry: string
    thread: string
    columns: ColumnPair[]
    differs: string[]
    notes: string[]
    rule: string
    fixed: string
  }
  // Sentences that a second reading still finds to give a result the wrong way round.
  doubts?: { text: string; why: string }[]
  tests: number
  // The p-values by question, corrected for how many questions there were. Older reports have none.
  // The samples of a public study and who chose them, in Solvio's words.
  samples?: { title: string; lines: string[] }
  // Public studies in which a finding could be checked, with the step that found them.
  studies?: (FoundStudy & { step: number; turn: string })[]
  allowance?: {
    summary: string
    checks: number
    rows: {
      asks: string
      main: boolean
      // One comparison over many features. Its p-value already allows for them.
      tested?: number
      // As above, where the number of features isn't known.
      many?: boolean
      steps: number[]
      shown: [string, string]
      result: 'holds' | 'lost' | 'split' | 'none'
      verdict: string
    }[]
  }
}
export type ChartRow = {
  step: number
  name: string
  value: number
  low: number
  high: number
  unit?: string
}
export type TaskAction = {
  action: 'start' | 'note' | 'continue' | 'report' | 'stop'
  text?: string
  steps?: { id?: string; title?: string; question: string }[]
  // The attached copies of the suggested files to add. An empty list goes on without them.
  files?: string[]
}

// A file that the planner asks for. Nothing has opened it yet.
export type SuggestedFile = {
  version: string
  name: string
  mention: string
  place: string
  why: string
  size: number
  columns: number
  description?: string
}

// The first question of a task holds its plan. Its other questions only point to it.
export const planOf = (turn: Turn) =>
  turn.plan.task && 'steps' in turn.plan.task ? (turn.plan.task as ResearchTask) : undefined

export const latestTask = (turns: Turn[]) => [...turns].reverse().find((t) => planOf(t))

const kinds = { analysis: 'Analysis', literature: 'PubMed search', method: 'Saved method' }
export const kindOf = (step: Pick<ResearchStep, 'kind' | 'database'>) =>
  step.kind === 'lookup' ? step.database + ' lookup' : kinds[step.kind]

// What leaves the server for a lookup. The names can depend on a result that isn't there yet.
export function asksFor({ kind, names, needs, values, state }: Pick<ResearchStep, 'kind' | 'names' | 'needs' | 'values'> & { state?: StepState }) {
  if (kind === 'analysis' && needs?.length && !values?.length && state !== 'skipped')
    return 'Takes from the papers: ' + needs.join('; ')
  if (kind !== 'lookup' || state === 'skipped') return ''
  if (names?.length) return 'Looks up ' + names.join(', ')
  return 'Chooses the names from earlier results'
}

// The databases that a task may read besides PubMed, in the order the server lists them.
const databases = [
  'ClinicalTrials.gov', 'GEO', 'cBioPortal', 'CELLxGENE', 'UniProt', 'NCBI Gene', 'Ensembl', 'Reactome', 'Open Targets', 'ChEMBL',
]
export const taskSearches = (tools: { name: string }[]) =>
  ['PubMed', ...databases].filter((name) => tools.some((t) => t.name === name))

// How a step passes tables on, in a few words.
export function shares(step: ResearchStep) {
  const read = step.from?.map((f) => f.name + ' from step ' + f.step)
  const verb = step.state !== 'done' ? 'Saves ' : step.saved === false ? 'Could not save ' : 'Saved '
  return [
    read?.length && 'Reads ' + read.join(' and '),
    step.saves && step.state !== 'failed' && step.state !== 'skipped' &&
      verb + step.saves + ' for later steps',
  ]
    .filter(Boolean)
    .join(' · ')
}

// Skipped steps have no number, so the others are counted in the order they ran.
export function numbered(task: ResearchTask) {
  let n = 0
  return task.steps.map((step) => ({ step, n: step.state === 'skipped' ? undefined : ++n }))
}

export type TaskPart = {
  root: string
  title: string
  n?: number
  kind: 'step' | 'next' | 'report'
  step?: ResearchStep
}

// Which part of a task a question in the chat is, if any.
export function partOf(turn: Turn, turns: Turn[]): TaskPart | undefined {
  if (planOf(turn)) return
  for (const root of turns) {
    const task = planOf(root)
    if (!task) continue
    for (const { step, n } of numbered(task))
      if (step.turn === turn.id || step.past?.includes(turn.id))
        return { root: root.id, title: step.title, n, kind: 'step', step }
  }
  const link = turn.plan.task as { root: string } | undefined
  const kind = turn.plan.generated?.kind
  if (!link?.root) return
  if (kind === 'report') return { root: link.root, title: 'Report', kind }
  if (kind === 'next') return { root: link.root, title: 'Next step', kind }
}

// Between two steps nothing runs for a moment, but the task still goes on.
export const underWay = (turns: Turn[]) => {
  const root = latestTask(turns)
  return root && planOf(root)?.state === 'running' ? root : undefined
}

export function progressOf(task: ResearchTask) {
  const steps = task.steps.filter((s) => s.state !== 'skipped')
  const over = steps.filter((s) => s.state === 'done' || s.state === 'failed').length
  if (task.state === 'done') return over + (over === 1 ? ' step' : ' steps') + ' finished'
  const now = steps.filter((s) => s.state === 'running').length
  return over + ' of ' + steps.length + ' steps finished' + (now > 1 ? ' · ' + now + ' running' : '')
}

// What each step does now. The page follows one of them live, and the others are looked up.
export function stagesOf(turns: Turn[], followed: string | undefined, progress: string) {
  const open = turns.filter((t) => t.status === 'running' && !planOf(t))
  return Object.fromEntries(
    open.map((t) => [t.id, (t.id === followed && progress) || t.stage || 'Waiting to start']),
  )
}

// Take over what the server knows, except the text of the followed run, which arrives live.
export function refreshed(old: Turn[], found: Turn[], followed: string | undefined) {
  const live = old.find((t) => t.id === followed && t.status === 'running')
  return found.map((t) => (live && t.id === live.id && t.status === 'running' ? { ...live, plan: t.plan } : t))
}

// An open question needs more than one analysis. A specific one shouldn't become a project.
export function asksForSteps(text: string) {
  const several = (text.match(/\?/g)?.length ?? 0) > 1
  return (
    several ||
    /\bstep[- ]by[- ]step\b|\bin (?:(?:several|multiple|a few|separate) )?steps\b(?! of\b)|\bresearch (?:task|project)\b/i.test(text) ||
    /\b(?:work|proceed|go|do (?:this|it))\b[^.?!]{0,60}\bin \w+ steps\b(?! of\b)/i.test(text) ||
    /\b(?:explore|investigate|look into|dig into|get to the bottom|work through|make sense of|characteri[sz]e)\b/i.test(text) ||
    /\b(?:full|complete|thorough|in[- ]depth) (?:analysis|report|investigation|workup)\b/i.test(text) ||
    /\bwhat (?:drives|explains|matters|stands out|is going on|can (?:we|i|you) (?:learn|say|conclude|find)|(?:do|does) (?:this|the|these|my|our) (?:data(?:set)?|table|file|results?) (?:say|show|tell|suggest|mean))\b/i.test(text) ||
    /\b(?:and|then)\b[^.?!]*\b(?:published|literature|pubmed|previous (?:studies|work)|prior (?:studies|work)|other studies|what is known|clinicaltrials\.gov|registered trials?|uniprot|reactome|public (?:databases?|datasets?))\b/i.test(text) ||
    // What a gene or drug does is in no file, so it takes a lookup after the analysis.
    /\b(?:and|then)\b[^.?!]*\bwhat\b[^.?!]*\b(?:known (?:to|about|for)\b|(?:do|does)\b[^.?!]*\bdo\s*(?:[.?!]|$))/i.test(text) ||
    /\bcompare\b[^.?!]*\b(?:with|to|against)\b[^.?!]*\b(?:published|literature|pubmed|previous (?:studies|work)|prior (?:studies|work)|other studies)\b/i.test(text)
  )
}
