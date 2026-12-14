import type { Turn } from './api'
import type { EngineProfile } from './runner'

const excluded =
  /\b(explain|literature|papers?|pubmed|studies|trials?|dataset|uploaded|file|csv|tsv|how (?:do|can) I|do not|don't|don’t)\b/i

export function isScatterPrompt(text: string) {
  return (
    /\b(3[ -]?d|three[ -]dimensional|x[ ,]*y[ ,]*z)\b/i.test(text) &&
    /\b(plot(?:ting|s)?|scatter(?:plot)?|graph|visuali[sz]e)\b/i.test(text) &&
    /\b(random(?:ly)?|synthetic|simulat(?:e|ed)|generate|draw|sample|uniform|normal|gaussian|guassian)\b/i.test(
      text,
    ) &&
    !excluded.test(text)
  )
}

export type PlotSource = { turn: string; code: string; count?: number; seed?: number }
type PlotTurn = Pick<Turn, 'id' | 'status' | 'question' | 'mode' | 'plan' | 'attachment' | 'route'>

function revisionIntent(text: string) {
  const request = text
    .trim()
    .replace(/[.!?]+$/, '')
    .replace(/\s+/g, ' ')
  if (
    excluded.test(request) ||
    /\b(2d|histogram|boxplot|a new plot|start over|what|why|how|describe|interpret|write a script)\b/i.test(
      request,
    )
  )
    return
  const edit =
    /\b(make|change|switch|set|use|update|replace|increase|decrease|adjust|add|try|give|draw|plot|redo|replot|rerun|generate|sample|instead|now|with)\b/i
  const distribution =
    /\b(gaussian|guassian|normal(?:ly)? distributed|normal distribution|uniform(?:ly)?|seed|standard deviation)\b/i
  const geometry =
    /\b([xyz] axis|[xyz] and [xyz]|correlated points|\d[\d,]* (?:data )?(?:points?|coordinates?))\b|\b[xyz]\s*=/i
  if (edit.test(request) && (distribution.test(request) || geometry.test(request))) return 'edit'

  // Limit short commands to plot references rather than arbitrary code requests.
  const command = request
    .replace(/^(?:(?:please|now|can you|could you|ok|and|then)[ ,]+)*/i, '')
    .replace(
      / (?:so (?:i|we) can see|and (?:show|render|plot|display)) (?:me )?(?:the )?(?:plot|chart|result|results|it)$/i,
      '',
    )
    .replace(/ (?:again|now|please|here|in chat|for me)$/i, '')
  if (
    /^(?:re-?run|run|execute|render|show|display|replot|plot|redo|draw)(?: (?:me |the |that |this |my |your |updated |new |revised |changed |3d |scatter )*(?:it|that|this|code|script|program|plot|chart|graph|figure|points|them))?$/i.test(
      command,
    )
  )
    return 'rerun'
}

// Only continue an uninterrupted series of plot requests. Older conversations may
// have ordinary chat answers between the plot and "run it". Never use their code.
export function plotFollowup(text: string, turns: PlotTurn[], route: string) {
  const action = revisionIntent(text)
  if (
    !action ||
    (isScatterPrompt(text) &&
      !/\b(?:same|again|instead|change|update|switch|previous|this|that)\b/i.test(text))
  )
    return
  let change: PlotTurn | undefined
  for (const turn of turns.slice(-6).reverse()) {
    if (
      turn.mode !== 'chat' ||
      turn.attachment ||
      turn.status !== 'complete' ||
      turn.route !== route
    )
      return
    if (turn.plan.scatter && turn.plan.scatterCode) {
      return { turn: turn.id, action: change ? 'edit' : action, change }
    }
    if (Object.keys(turn.plan).some((key) => key !== 'window') || turn.question.length > 300) return
    const prior = revisionIntent(turn.question)
    if (!prior) return
    if (action === 'rerun' && prior === 'edit' && !change) change = turn
  }
}

export type Repair = {
  original: string
  sha256: string
  code: string
  changes: { line: number; before: string; after: string; reason: string }[]
}

export function checkChanges(original: string, repair: Repair) {
  const lines = original.split('\n')
  const changed = new Set<number>()
  for (const change of repair.changes) {
    const index = change.line - 1
    if (
      !Number.isInteger(index) ||
      changed.has(index) ||
      lines[index] !== change.before ||
      change.after.includes('\n') ||
      change.after === change.before
    )
      return false
    changed.add(index)
    lines[index] = change.after
  }
  return changed.size > 0 && lines.join('\n') === repair.code
}

export type Point = [number, number, number]
export type PlotProfile = EngineProfile & {
  image: string
  python: string
  libraries: { numpy: string }
  profile: string
  mode: string
}
export type Summary = {
  key: string
  state: string
  pairs: number
  created: number
  expires: number
}
export type Run = Summary & {
  selection: { code: string; seed: number }
  output: { points: Point[]; seed: number; sha256: string }
  profile: PlotProfile
  sha256: string
}

export function validRun(run: Run, digest: string) {
  return (
    run.state === 'completed' &&
    run.profile.mode === 'scatter' &&
    run.sha256 === digest &&
    run.output.sha256 === digest &&
    run.selection.seed === run.output.seed &&
    run.pairs >= 2 &&
    run.pairs <= 2000 &&
    Array.isArray(run.output.points) &&
    run.output.points.length === run.pairs &&
    run.output.points.every((p) => Array.isArray(p) && p.length === 3 && p.every(Number.isFinite))
  )
}

export function normalize(points: Point[]) {
  const ranges = [0, 1, 2].map((i) => {
    const values = points.map((p) => p[i])
    return { min: Math.min(...values), max: Math.max(...values) }
  })
  return {
    ranges,
    positions: points.map(
      (point) =>
        point.map((v, i) => {
          const { min, max } = ranges[i]
          return max === min ? 0 : (2 * (v - min)) / (max - min) - 1
        }) as Point,
    ),
  }
}

// Camera looking toward the centre of a cube with independently scaled axes.
export function camera(yaw: number, pitch: number) {
  const a = (yaw * Math.PI) / 180,
    b = (pitch * Math.PI) / 180
  const ca = Math.cos(a),
    sa = Math.sin(a),
    cb = Math.cos(b),
    sb = Math.sin(b)
  return ([x, y, z]: Point) => {
    const away = x * sa + y * ca
    return {
      x: 300 + 114 * (x * ca - y * sa),
      y: 217 - 114 * (z * cb + away * sb),
      depth: z * sb - away * cb,
    }
  }
}
