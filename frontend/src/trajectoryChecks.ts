import { inverse } from './logisticModel.ts'
import {
  basis,
  expanded,
  fitCandidates,
  innovations,
  modelName,
  track,
  type Candidate,
  type ModelId,
} from './trajectoryFit.ts'
import type { Person } from './mixed.ts'

type Row = { id: string; arm: number; values: [number, number][] }
type Group = { first: number; last: number; repeated: number }
const dot = (x: number[], y: number[]) => x.reduce((s, v, i) => s + v * y[i], 0)
const fmt = (x: number) => String(+x.toPrecision(6))
type Fold = {
  n: number
  observations: number
  outside: number
  selected: ModelId | null
  scores: { id: ModelId; aic: number; loss: number }[]
}

// Order by the UTF-8 representation of the ID, independent of outcomes and row order.
export function partitions(rows: Row[], groups: number) {
  const encoder = new TextEncoder()
  const key = (id: string) => Array.from(encoder.encode(id), (v) => String.fromCharCode(v)).join('')
  const ranks = new Map<string, number>()
  for (let arm = 0; arm < groups; arm++) {
    const sorted = rows
      .filter((r) => r.arm === arm)
      .map((r) => ({ id: r.id, key: key(r.id) }))
      .sort((a, b) => (a.key < b.key ? -1 : a.key > b.key ? 1 : 0))
    sorted.forEach((r, i) => ranks.set(r.id, i % 5))
  }
  return rows.map((r) => ranks.get(r.id)!)
}

export function validateParticipants(rows: Row[], groups: Group[]): Fold[] {
  if (groups.some((g) => g.repeated < 10)) return []
  const assignment = partitions(rows, groups.length)
  return Array.from({ length: 5 }, (_, i) => {
    const training = rows.filter((_, k) => assignment[k] !== i)
    const test = rows.filter((_, k) => assignment[k] === i)
    const support = groups.map((_, arm) => {
      const people = training.filter((r) => r.arm === arm)
      const times = new Set(people.flatMap((r) => r.values.map((v) => v[0])))
      return {
        repeated: people.filter((r) => r.values.length >= 2).length,
        triples: people.filter((r) => r.values.length >= 3).length,
        distinct: times.size,
        first: Math.min(...times),
        last: Math.max(...times),
      }
    })
    let observations = 0,
      outside = 0
    for (const r of test)
      for (const [t] of r.values) {
        observations++
        if (t < support[r.arm].first || t > support[r.arm].last) outside++
      }
    const fold: Fold = { n: test.length, observations, outside, scores: [], selected: null }
    if (support.some((g) => g.repeated < 8 || g.distinct < 3)) return fold
    const start = Math.min(...support.map((g) => g.first)),
      end = Math.max(...support.map((g) => g.last))
    const x = (t: number) => (2 * (t - start)) / (end - start) - 1
    const ys = training.flatMap((r) => r.values.map((v) => v[1]))
    const center = ys.reduce((s, y) => s + y, 0) / ys.length
    const data = training.map((r) =>
      track(
        r.arm,
        r.values.map(([t, y]) => [1, x(t), x(t) ** 2, y - center]),
      ),
    )
    let comparison
    try {
      comparison = fitCandidates(
        data,
        groups.length,
        support.every((g) => g.distinct >= 4 && g.triples >= 5),
        support.every((g) => g.triples >= 8),
        support.every((g) => g.distinct >= 5 && g.triples >= 8),
      )
    } catch {
      return fold
    }
    for (const fit of comparison.fits) {
      let loss = 0
      for (const r of test) {
        const b = fit.blocks[r.arm].beta
        const errors = r.values.map(([t, y]) => (center + dot(basis(b.length, x(t)), b) - y) ** 2)
        loss += errors.reduce((a, v) => a + v, 0) / errors.length
      }
      if (!Number.isFinite(loss) || loss > 1e40) return { ...fold, scores: [] }
      fold.scores.push({ id: fit.id, aic: fit.aic, loss })
    }
    fold.selected = comparison.selected
    return fold
  })
}

export function cvSummary(folds: Fold[]) {
  const scores = new Map<ModelId, number>()
  if (!folds.length || folds.some((f) => !f.selected)) return { scores, rmse: null }
  const n = folds.reduce((s, f) => s + f.n, 0)
  const pooled = (id?: ModelId) =>
    Math.sqrt(
      folds.reduce(
        (s, f) => s + (f.scores.find((v) => v.id === (id ?? f.selected))?.loss ?? NaN),
        0,
      ) / n,
    )
  for (const id of expanded) if (Number.isFinite(pooled(id))) scores.set(id, pooled(id))
  return { scores, rmse: pooled() }
}

// At fixed covariance the complete-data GLS solution at conditional means
// equals the observed-data fit. The two extra columns give its exact linear
// response to shifts in missing outcomes before and after the last observation.
export function missingVisits(
  rows: Row[],
  people: Map<string, Person>,
  groups: Group[],
  fit: Candidate,
  shared: boolean,
  scale: (t: number) => number,
) {
  const schedule = shared
    ? [...new Set([...people.values()].flatMap((p) => [...p.values.keys()]))]
    : null
  if (schedule && schedule.length * rows.length > 10000)
    throw Error(
      'The shared schedule would exceed 10,000 rows. Check that all listed times were planned for everyone.',
    )
  const d = fit.blocks[0].beta.length
  const lo = scale(Math.max(...groups.map((g) => g.first))),
    hi = scale(Math.min(...groups.map((g) => g.last)))
  const start = basis(d, lo),
    contrast = basis(d, hi).map((v, i) => v - start[i])
  const blocks = groups.map((g, arm) => {
    const gram = Array.from({ length: d + 2 }, () => Array<number>(d + 2).fill(0))
    let gaps = 0,
      terminal = 0,
      excluded = 0,
      early = 0
    for (const r of rows.filter((r) => r.arm === arm)) {
      const observed = people.get(r.id)!.values
      const times = [...(schedule ?? observed.keys())].sort((a, b) => a - b)
      const last = r.values.at(-1)![0]
      const design: number[][] = []
      let lost = false
      for (const t of times) {
        if (t < g.first || t > g.last) {
          excluded++
          continue
        }
        const missing = observed.get(t) == null
        const gap = Number(missing && t < last),
          drop = Number(missing && t > last)
        gaps += gap
        terminal += drop
        lost ||= !!drop
        design.push([...basis(d, scale(t)), gap, drop])
      }
      if (lost) early++
      innovations(gram, design, fit.random)
    }
    const inv = inverse(gram.slice(0, d).map((row) => row.slice(0, d)))
    const weight = (k: number) =>
      dot(
        contrast,
        inv.map((row) => dot(row, gram[k])),
      )
    return {
      gaps,
      terminal,
      early,
      excluded,
      gram,
      gapWeight: weight(d),
      terminalWeight: weight(d + 1),
    }
  })
  return { shared, blocks }
}

export type Check = { folds: Fold[]; missing: ReturnType<typeof missingVisits> }
export function checkNotes(
  check: Check,
  fit: Candidate,
  effect: number,
  half: number,
  pooled = false,
  compact = false,
) {
  const { folds, missing } = check
  const { rmse, scores } = cvSummary(folds)
  const lines = ['Participant validation']
  if (rmse === null)
    lines.push(
      folds.length
        ? 'Some training folds lacked stable fits or sufficient visits. No pooled prediction error is reported.'
        : 'Five-fold validation needs at least ten participants with repeated measurements per group.',
    )
  else {
    const outside = folds.reduce((s, f) => s + f.outside, 0)
    lines.push(
      'Five-fold RMSE for the automatic selection procedure ' +
        fmt(rmse) +
        '. ' +
        folds.filter((f) => f.selected === fit.id).length +
        ' of 5 training folds selected the full-data model. ' +
        outside +
        (outside === 1
          ? ' test measurement fell outside its group’s training range.'
          : ' test measurements fell outside their group’s training range.'),
    )
    if (!compact)
      for (const [id, error] of scores) lines.push(modelName(id) + ' · held-out RMSE ' + fmt(error))
    const best = [...scores].sort((a, b) => a[1] - b[1])[0]
    if (!scores.has(fit.id))
      lines.push(
        'The selected model could not be fitted in every fold. Its predictive accuracy is unresolved.',
      )
    else if (best && fmt(best[1]) !== fmt(scores.get(fit.id)!) && best[0] !== fit.id)
      lines.push(
        'Prediction ranking differs from the full-data choice. ' +
          modelName(best[0]) +
          ' had lower error on held-out participants. Small differences may reflect sampling variation.',
      )
    lines.push(
      compact
        ? 'RMSE weights participants equally and uses only population trends.'
        : 'All visits for each participant stay together. Predictions use group trends alone. RMSE weights participants equally. Only candidates fitted in every fold receive a score.',
    )
  }
  lines.push(
    'Missing visits',
    missing.shared
      ? 'Everyone was scheduled at every listed time.'
      : 'Only explicit missing outcomes were assessed. Add rows for planned visits with missing outcomes to investigate absent visits.',
  )
  const b = missing.blocks
  const total = (key: 'terminal' | 'gaps' | 'early' | 'excluded') =>
    b.reduce((s, g) => s + g[key], 0)
  lines.push(
    total('gaps') +
      ' earlier missing visits, ' +
      total('terminal') +
      ' terminal missing visits in ' +
      total('early') +
      ' participants. ' +
      total('excluded') +
      ' missing visits outside observed group ranges were excluded.',
  )
  if (pooled) {
    const widest = scenarios(check, fit).at(-1)
    lines.push(
      'Terminal gaps cannot establish informative dropout.' +
        (widest && widest.width >= Math.abs(effect)
          ? ' The direction is sensitive at one SD.'
          : '') +
        (Math.abs(effect) <= half ? ' The original 95% interval already includes zero.' : ''),
    )
    return lines
  }
  const sd = Math.sqrt(fit.noise)
  for (const { name, width } of scenarios(check, fit)) {
    lines.push(
      name +
        ' · change range ' +
        fmt(effect - width) +
        ' to ' +
        fmt(effect + width) +
        '. ' +
        (width > 1e-12
          ? 'Shift needed to reach zero ' +
            fmt(Math.abs(effect) / width) +
            ' residual SD. ' +
            (width >= Math.abs(effect)
              ? 'The direction is sensitive at one SD.'
              : width * 2 >= Math.abs(effect)
                ? 'The direction holds at one SD but can change at two SD.'
                : 'The direction holds even at two SD.')
          : 'No material shift in this contrast.'),
    )
  }
  const widest = scenarios(check, fit).at(-1)
  if (widest)
    lines.push(
      Math.abs(effect) <= half
        ? 'The original 95% interval already includes zero. A consistent point estimate direction cannot establish a difference.'
        : widest.width >= Math.abs(effect) - half
          ? 'Revisit the inference. The one SD shift can exceed the original interval’s distance from zero. Refit under plausible missingness assumptions before claiming a difference.'
          : 'The one SD shift is smaller than the original interval’s distance from zero. This check does not recalculate uncertainty.',
    )
  if (total('gaps') + total('terminal'))
    lines.push(
      'Ranges shift conditional means by up to one residual SD (' +
        fmt(sd) +
        ') in either direction per group and pattern. Structure and covariance stay fixed. These scenarios assess direction only. They do not give confidence intervals or establish informative dropout.',
    )
  else
    lines.push(
      'No eligible missing visits to stress-test. Informative dropout cannot be ruled out.',
    )
  return lines
}

export function scenarios(check: Check, fit: Candidate) {
  const b = check.missing.blocks,
    sd = Math.sqrt(fit.noise)
  const ranges = []
  if (b.some((g) => g.gaps))
    ranges.push({
      name: 'Earlier visits',
      width: sd * b.reduce((s, g) => s + Math.abs(g.gapWeight), 0),
    })
  if (b.some((g) => g.terminal))
    ranges.push({
      name: 'Possible dropout',
      width: sd * b.reduce((s, g) => s + Math.abs(g.terminalWeight), 0),
    })
  if (ranges.length === 2)
    ranges.push({ name: 'Both patterns', width: ranges[0].width + ranges[1].width })
  return ranges
}
