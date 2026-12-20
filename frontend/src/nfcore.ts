import type { PipelineReview } from './api'

export type ExpressionSelection = { digest: string; comparison: 'forward' | 'reverse' }
export type ExpressionExample = {
  digest: string
  features: number
  thresholds: { minAbsLogFC: number; maxBH: number }
  comparisons: {
    id: ExpressionSelection['comparison']
    reference: string
    target: string
    counts: { higher: number; lower: number; other: number }
  }[]
}

export type Pipeline = {
  name: string
  version: string
  revision: string
  published: string
  schemaAvailable: boolean
  topics: string[]
  inputs: string[]
  summary: string
  labReview?: { approved: boolean; profile: string; fingerprint: string }
  moduleCheck?: string
  workflowCheck?: string
  example?: ExpressionExample
}
export type Inventory = {
  recorded: string
  source: 'bundled' | 'file' | 'download'
  sha256: string
  pipelines: Pipeline[]
}

const compact = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, '')
export function searchInventory(
  rows: Pipeline[],
  query: string,
  input: string,
  sort: 'recent' | 'name',
) {
  const q = query
    .trim()
    .toLowerCase()
    .replace(/^nf-core\//, '')
  const terms = q.split(/\s+/).map(compact).filter(Boolean)
  return rows
    .filter((row) => {
      if (input && !row.inputs.includes(input)) return false
      if (!q) return true
      const fields = [row.name, ...row.topics, ...row.inputs, row.summary].map(compact)
      return terms.length > 0 && terms.every((term) => fields.some((field) => field.includes(term)))
    })
    .sort((a, b) => {
      const byName = a.name.localeCompare(b.name)
      const byDate = Date.parse(b.published) - Date.parse(a.published)
      const match = Number(b.name === compact(q)) - Number(a.name === compact(q))
      return match || (sort === 'recent' ? byDate : 0) || byName
    })
}

export function shortlist(catalog: Inventory, selected: Pipeline[]) {
  return {
    format: 'solvio.nfcore-discovery.v1',
    source: 'https://nf-co.re/pipelines.json',
    snapshot: catalog.source,
    recorded: catalog.recorded,
    sha256: catalog.sha256,
    // A portable shortlist describes releases independently of the current lab.
    pipelines: selected.map(({ labReview: _review, ...p }) => ({
      ...p,
      validation: p.workflowCheck ? 'adapted-synthetic-example' : 'untested',
      execution: 'disabled',
    })),
  }
}

// A request can open a local reference or chooser, never authorize a job.
export function pipelineDestination(text: string): string | null | undefined {
  const example = pipelineExampleIntent(text)
  if (example) return example === 'differentialabundance' ? example : null
  const q = text.trim().toLowerCase()
  if (
    q.length > 400 ||
    !/^(?:please )?(?:(?:can|could|would|will) you )?(?:run|execute|launch|try|test|start|submit|propose)\b/.test(
      q,
    ) ||
    /\b(?:not|never|without|literature|papers?|commands?|tutorial|instructions?|script|explain|how)\b|don['’]t/.test(
      q,
    )
  )
    return
  const named = q.match(/\bnf[ -]?core\/([a-z0-9][a-z0-9-]*)\b/)
  if (named) return named[1]
  if (/\b(?:nextflow|slurm|nf-core)\b/.test(q)) return null
}

// Only route requests to review fixed examples. The prompt is never a command,
// a file name, a workflow argument or consent to submit a job.
export function pipelineExampleIntent(text: string) {
  if (text.length > 400) return
  const q = text.toLowerCase().trim().replace(/\s+/g, ' ')
  const verb =
    /^(?:please[ ,]+)?(?:(?:can|could|would|will) you |let['’]s |i (?:want|would like) to |i['’]d like to )?(?:please )?(?:run|execute|launch|try|test|demo|demonstrate|start|show me|prepare|propose)\b/.exec(
      q,
    )
  if (
    !verb ||
    /\b(?:papers?|literature|publications?|citations?|pubmed|protocol|tutorial|instructions?|commands?|scripts?|explain|how (?:do|can|to)|(?:my|our|this|these) (?:own )?(?:data\w*|samples?|files?|tables?|matrix|counts?)|upload\w*|attach\w*|instead of|don['’]t|do not|without|not|never)\b/.test(
      q,
    ) ||
    /(?:https?:\/\/|--\w|\.(?:csv|tsv|fastq|h5ad)\b)/.test(q)
  )
    return
  const engine = /\b(?:nextflow|nf[ -]?core)\b/.test(q)
  const workflow = /\b(?:pipeline|workflow)\b/.test(q)
  if (!engine && !workflow) return

  const named = q.match(/\bnf[ -]?core\/([\w-]+)/)?.[1]
  if (named && named !== 'differentialabundance') return
  if (/\bv?\d+\.\d+/.test(q) && !/\bv?2\.0\.0\b/.test(q)) return
  if (/\bdifferential[ _-]*abundance\b/.test(q)) return 'differentialabundance'
  if (/\bnf[ -]?core\b/.test(q)) return
  if (/\b(?:week[ -]?8|fatigue)\b/.test(q) && (engine || /\bfatigue\b/.test(q))) return 'week8'

  // A generic demo can use a fixed example. Extra names, e.g. RNA-seq,
  // must never silently select an unrelated workflow.
  const subject = q.slice(verb[0].length).replace(/ so (?:i|we) can see how it works[.?!]*$/, '')
  if (/^\s*(?:(?:a|the) )?(?:simple |small )?nextflow (?:pipeline|workflow)[.?!]*$/.test(subject))
    return 'sample'
  if (
    !/\bnextflow\b/.test(subject) ||
    !/\b(sample|synthetic|example|random|test|demo|toy|mock|dummy)\b/.test(subject)
  )
    return
  const remaining = subject
    .replace(
      /\b(?:a|an|the|some|small|quick|simple|nextflow|pipeline|workflow|sample|synthetic|example|random|test|demo|toy|mock|dummy|data|dataset|on|using|with|for|me|please)\b/g,
      '',
    )
    .replace(/[\s/.,!?-]/g, '')
  if (!remaining) return 'sample'
}

export function repeatWorkflowRequest(text: string, review?: PipelineReview) {
  return (
    review?.action === 'launch' &&
    !!review.result &&
    /^(?:please )?(?:run (?:it|that|the sample|the workflow) again|rerun (?:it|that|the sample|the workflow)|repeat (?:it|that|the run))[.!?]*$/i.test(
      text.trim(),
    )
  )
}

// Text can navigate to an existing decision, never make it. A chat turn
// between review and confirmation would invalidate the pending plan.
export function workflowFollowup(text: string, review?: PipelineReview) {
  if (
    !review ||
    !/^(?:please )?(?:(?:can|could|would) you )?(?:(?:run|start|launch|execute|approve|confirm)(?: (?:it|that|this|the (?:plan|proposal|pipeline|workflow)))?(?: now)?|go ahead|proceed|yes,? (?:run it|go ahead))[.!?]*$/i.test(
      text.trim(),
    )
  )
    return
  switch (review.action) {
    case 'measure':
      return review.runner
        ? 'Choose Approve and run on the project measurement card.'
        : 'Check runner availability and choose Refresh review on the project measurement card.'
    case 'runMean':
      return 'Choose Review another run for a fresh approval or use /workflow to change the input.'
    case 'preview':
      return review.availability === 'ready'
        ? 'Choose Approve plan on the workflow card. Launch requires a separate confirmation.'
        : 'This review cannot launch a job. Use /pipeline to check available analyses.'
    case 'approve':
      return review.runner
        ? 'Choose Run synthetic workflow on the approved plan.'
        : 'No runner was available at approval. Prepare a fresh runner and request the sample again.'
    case 'propose':
      return review.launchEnabled
        ? 'Choose Confirm proposal on the project card to review runner readiness.'
        : 'Project execution is unavailable. Use /pipeline to check current options.'
    case 'confirm':
      return 'Choose Check runner readiness on the confirmed proposal.'
    case 'readiness':
      return review.launchUntil
        ? 'Review the launch on the readiness card and authorize it there.'
        : 'Launch is unavailable. Review the runner checks in this chat.'
  }
}
