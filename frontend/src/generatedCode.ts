export type CodeLanguage = 'auto' | 'python' | 'r'
export type CodeInput = {
  input: string
  name: string
  original: string
  size: number
  // Missing until a worker has read a large file for the first time.
  rows?: number
  columns?: { name: string; type: string; blank: number }[]
  // The saved version that it came from, and its study if it was saved from GEO.
  version?: string
  study?: string
  // Solvio's own list of the samples that the researcher confirmed.
  groups?: boolean
  // The worker keeps this file, because it is too large to send with each job.
  mounted?: boolean
  // How this table was read from a workbook or a compressed file.
  notes?: string[]
  // The saved file that was unpacked or converted.
  converted?: { sha256: string; size: number }
  // The step of a research task that made this table.
  made?: {
    step: number
    title: string
    turn: string
    file: string
    caption: string
    checks: string
    // Set if the step belongs to an earlier task or question.
    before?: boolean
  }
  // Sums up a table with too many columns to list.
  wide?: { columns: number }
}
export type CodeEstimate = {
  name: string
  value: number
  low?: number
  high?: number
  level?: number
  p?: number
  unit?: string
  // What the number means, where its name leaves that open.
  how?: string
}
export type CodeOutput = {
  name: string
  size: number
  caption: string
  kind: 'figure' | 'table' | 'file'
  width?: number
  height?: number
}
export type CodeWorker = { name: string; state: 'ready' | 'busy' | 'paused' | 'offline' }
export type CodeCheck = {
  name: string
  problems: string[]
  note?: string
  skipped?: boolean
  // A number moved a little when the program ran again.
  small?: boolean
  // Something for the reader to judge. It doesn’t fail the answer.
  warning?: string
}
// The program itself stays out of the turn and loads when someone opens it.
export type GeneratedPlan = {
  // Preparing a saved method, or a part of a research task, rather than answering a question.
  kind?: 'method' | 'task' | 'next' | 'report' | 'reproduce'
  // The answer that ran again, its question and how its estimates compare.
  of?: string
  question?: string
  compared?: { name: string; first: string; second: string; differs?: string }[]
  report?: import('./taskSteps').ResearchReport
  saved?: string
  // Which model wrote the program that was saved.
  writer?: string
  found?: { name: string; planted: string; found: string }[]
  // The saved method that gave this result. No model wrote it for this question.
  method?: { id: string; name: string; version: number; label: string; writer?: string; matched?: string[]; unknown?: string[] }
  // Solvio's own tested methods that the program calls.
  tested?: string[]
  // What the program uses from papers that an earlier step of the task read.
  paper_values?: import('./PaperValues').PaperValue[]
  // The method that this program started from.
  base?: string
  files: CodeInput[]
  // The samples of a public study, as the researcher confirmed them.
  grouping?: import('./studyGroups').Grouping
  requirements: string[]
  language: CodeLanguage
  parent?: string
  attempts: string[]
  // What each finished run did, oldest first.
  steps?: { text: string; seconds: number | null; problems?: string[] }[]
  label?: string
  // Null while the checks of a finished answer still run.
  passed?: boolean | null
  check?: boolean
  checking?: object
  declined?: string
  prose?: string
  removed?: number
  runs?: number
  seconds?: number
  problems?: string[]
  checks?: CodeCheck[]
  // How a program written without seeing this one compares.
  second?: {
    model: string
    rows: { name: string; first: string; second: string; differs?: string }[]
  }
  outputs?: CodeOutput[]
  result?: {
    method: string
    assumptions: string[]
    // Estimates that the data gave no value for.
    missing?: string[]
    rows: { file: string; read: number; used: number; excluded: { reason: string; n: number }[] }[]
    groups?: { label: string; n: number }[]
    estimates: CodeEstimate[]
    requirements: { asked: string; done: boolean; how: string }[]
  }
}
export type CodeAttempt = {
  id: string
  language: 'python' | 'r'
  program: string
  state: string
  note: string
  seconds: number | null
  stdout: string
  stderr: string
  problems: string[]
  purpose: '' | 'repeat' | 'second' | 'example' | 'trial'
  // Which model wrote this program.
  model: string
}

// Someone who asks for code should not be sent through a method picker first.
export function asksForCode(text: string): CodeLanguage | undefined {
  const named =
    text.match(/\b(?:[Ii]n|[Ww]ith|[Uu]sing|[Uu]se) ([Pp]ython|R)\b(?!\s*[=²^])/)?.[1] ??
    text.match(/\b([Pp]ython|R) (?:code|script|program|notebook)\b/)?.[1]
  if (named) return named === 'R' ? 'r' : 'python'
  return /\b(?:write|generate|create|run|use|make)\b(?:\s+[\w-]+){0,3}\s+(?:code|script|program)\b/i.test(
    text,
  )
    ? 'auto'
    : undefined
}

// These name a place to run, which generated code cannot choose.
export const namesRunner = (text: string) =>
  /\b(?:slurm|nextflow|nf[ -]?core|podman|docker|container|runner|gpu|from storage|on the server|without downloading|no download)\b/i.test(
    text,
  )

// A question that asks to keep data here must never lead to an upload. Only an instruction counts.
// Words that describe the data or the science don't, such as confidential, drug-sensitive, private
// insurance or local recurrence. The approval card says where the files go.
export function keepsDataLocal(text: string) {
  return /\b(?:offline|local(?:ly)? only|only locally|(?:keep|leave)(?: (?:it|this|that|these|them|everything|all|the|my|our|files?|data|tables?|analysis)){0,4} local(?:ly)?|(?:run|process|compute|calculate|analy[sz]e|handle|do)(?: (?:it|this|that|these|them|everything|all|the|my|our|files?|data|tables?|analysis)){1,4} locally(?! (?:advanced|recurr\w*|invasive|metasta\w*))|(?:in|inside) (?:my|the|this) browser|(?:do not|don['’]t|never|without) (?:upload|send|shar)\w*)\b/i.test(
    text,
  )
}

export function shown(value: number) {
  if (Number.isInteger(value) && Math.abs(value) < 1e9) return value.toLocaleString('en-US')
  const size = Math.abs(value)
  // Four digits, but never fewer than the whole number has.
  if (size >= 1000 && size < 1e6) return Math.round(value).toLocaleString('en-US')
  return size >= 1e6 || size < 1e-4
    ? value.toExponential(2).replace('e+', 'e')
    : String(Number(value.toPrecision(4)))
}

export function interval(e: CodeEstimate) {
  if (e.low === undefined || e.high === undefined) return ''
  return shown(e.low) + ' to ' + shown(e.high)
}

export function pValue(p?: number) {
  if (p === undefined) return ''
  return p < 0.0001 ? '<0.0001' : String(Number(p.toPrecision(3)))
}

export function outputLink(turn: string, name: string, lab: string | null, download = false) {
  const query = [
    lab === null ? '' : 'lab=' + encodeURIComponent(lab),
    download ? 'download=1' : '',
  ].filter(Boolean)
  return (
    '/api/code/analyses/' +
    turn +
    '/' +
    (name === 'bundle.zip' ? name : 'files/' + encodeURIComponent(name)) +
    (query.length ? '?' + query.join('&') : '')
  )
}

export function excluded(items: { reason: string; n: number }[]) {
  return items.map((x) => shown(x.n) + ' (' + x.reason.replace(/\.$/, '') + ')').join(', ')
}

export function elapsed(ms: number) {
  const s = Math.max(0, Math.floor(ms / 1000))
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0')
}

export function fileSize(bytes: number) {
  return bytes < 1000
    ? bytes + ' bytes'
    : bytes < 1e6
      ? Math.round(bytes / 1000) + ' KB'
      : bytes < 1e9
        ? (bytes / 1e6).toFixed(1) + ' MB'
        : (bytes / 1e9).toFixed(1) + ' GB'
}

// The rows of a large file are unknown until a worker has read it once.
export const filesLabel = (files: CodeInput[]) =>
  files
    .map((f) => f.original + ' · ' + (f.rows === undefined ? fileSize(f.size) : shown(f.rows) + ' rows'))
    .join(', ')

export function checkCounts(checks: CodeCheck[]) {
  const failed = checks.filter((c) => c.problems.length).length
  const skipped = checks.filter((c) => c.skipped).length
  const warned = checks.filter((c) => c.warning).length
  return [
    checks.length - failed - skipped - warned + ' passed',
    failed && failed + ' failed',
    warned && warned + (warned === 1 ? ' warning' : ' warnings'),
    skipped && skipped + ' not tested',
  ]
    .filter(Boolean)
    .join(', ')
}

export const workerState = (state: CodeWorker['state']) =>
  ({ ready: 'ready', busy: 'running a job', paused: 'paused', offline: 'not connected' })[state]
