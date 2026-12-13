import type { EngineProfile } from './runner'
export function isScatterPrompt(text: string) {
  return (
    /\b(3[ -]?d|three[ -]dimensional|x[ ,]*y[ ,]*z)\b/i.test(text) &&
    /\b(plot(?:ting|s)?|scatter(?:plot)?|graph|visuali[sz]e)\b/i.test(text) &&
    /\b(random(?:ly)?|synthetic|simulat(?:e|ed)|generate|draw|sample|uniform|normal)\b/i.test(
      text,
    ) &&
    !/\b(explain|literature|papers?|pubmed|studies|trials?|dataset|uploaded|how (?:do|can) I|do not|don't)\b/i.test(
      text,
    )
  )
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
