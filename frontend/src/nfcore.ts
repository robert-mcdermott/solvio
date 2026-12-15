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

// A request to try the supported workflow opens a local choice. Never authorize
// a run, infer a dataset or redirect a methods/literature question.
export function pipelineExampleIntent(text: string) {
  const request = text.trim().toLowerCase()
  return (
    request.length <= 400 &&
    (/\bdifferential[\s_-]*abundance\b/.test(request) ||
      /\b(?:a |the )?(?:sample |test |demo )?nextflow (?:workflow|pipeline)(?: with| on| using)? (?:some )?(?:random[ /]|synthetic |test |example |sample )+(?:data|dataset)\b/.test(
        request,
      )) &&
    /\b(nextflow|nf[\s-]?core|pipeline|workflow)\b/.test(request) &&
    /^(?:(?:can|could|would|will) you |let['’]s |i (?:want|would like) to )?(?:please )?(?:run|execute|launch|try|test|demo|demonstrate|start|show me)\b/.test(
      request,
    ) &&
    !/\b(?:papers?|literature|publications?|citations?|pubmed|protocol|tutorial|instructions?|command|how (?:do|can|to)|my data|our data|uploaded|attached|instead of|don['’]t|do not)\b/.test(
      request,
    )
  )
}
