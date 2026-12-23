import { jsonFingerprint } from './chatReplay.ts'
import { identities } from './factorValidation.ts'
import {
  evaluateMapping,
  scoreHeldOut,
  signature,
  testVerdict,
  type MappingTest,
} from './mappingTest.ts'
import { bias, brief, gain, siteLabels, type Replication } from './replication.ts'
import type { Dataset } from './dataset.ts'
import type { Snapshot } from './resultSummary.ts'

type Pin = MappingTest['sources'][number]
type Kind = 'mix' | 'missing' | 'calibration' | 'site'
type Hypothesis = { kind: Kind; index: number; sign: number }
type Check = { interval: number[] } | { reason: 'groups' | 'sites' | 'unstable' }
type Rows = Parameters<typeof import('./replication.ts').investigateReplication>[0]
export type Followup = {
  version: 1
  parentId: string
  fresh: Pin
  tests: Hypothesis[]
  result?: { planId: string; copyHash: string; total: number; complete: number; checks: Check[] }
}

export const registerExplanations = (s: string) =>
  /^(?:(?:please|can you|could you|now) )?(?:lock|freeze|(?:pre-?)?register) (?:(?:these|the|our|your|those|proposed) )?(?:proposed )?(?:explanations?|hypotheses|follow[- ]?up(?: tests?)?) (?:for|on|against|using|with) this table[.!?]*$/i.test(
    s.trim(),
  )
export const runExplanations = (s: string) =>
  /^(?:please |now |can you |could you )?(?:run|test|evaluate|check|execute) (?:the |these |our |those )?(?:registered |locked )?(?:explanations?|hypotheses|explanation tests?|follow[- ]?up(?: tests?)?)[.!?]*$/i.test(
    s.trim(),
  )

// Only aggregates from the completed test can influence the questions.
export function propose(r: Replication) {
  const tests: Hypothesis[] = []
  const add = (kind: Kind, value: number, index = 0) => {
    if (Math.abs(value) > 1e-9) tests.push({ kind, index, sign: Math.sign(value) })
  }
  const target = gain(r.earlier),
    pooled = gain(r.test)
  let distance = Math.abs(target - pooled),
    mix = -1
  r.fields.forEach((f, i) => {
    if (f.standardized === undefined) return
    const d = Math.abs(target - f.standardized)
    if (d < distance - 1e-9) {
      mix = i
      distance = d
    }
  })
  if (mix >= 0) add('mix', r.fields[mix].standardized! - pooled, mix)
  if (r.excluded) add('missing', r.excluded.observed - r.test.observed)
  add('calibration', bias(r.test) - bias(r.earlier))
  let largest = 0,
    site = 0
  r.sites.forEach((g, i) => {
    const diff = gain(g) - g.without
    if (Math.abs(diff) > Math.abs(largest) + 1e-9) {
      largest = diff
      site = i + 1
    }
  })
  if (site) add('site', largest, site)
  return tests
}

export function prediction(parent: MappingTest, h: Hypothesis) {
  const r = parent.evaluation!.exploration!
  const higher = h.sign > 0
  const cmp = higher ? 'higher' : 'lower'
  switch (h.kind) {
    case 'mix': {
      const label = h.index === 0 ? 'outcome' : parent.factors[h.index - 1]
      return (
        'Matching B’s ' +
        label +
        ' mix (split at ' +
        r.fields[h.index].split +
        ') will ' +
        (higher ? 'increase' : 'decrease') +
        ' the score reduction in D.'
      )
    }
    case 'missing':
      return (
        'Among participants with known outcomes in D, the mean outcome will be ' +
        cmp +
        ' in excluded rows than in scored rows.'
      )
    case 'site':
      return (
        'The score reduction at Site ' +
        h.index +
        ' will be ' +
        cmp +
        ' than at the other sites pooled in D.'
      )
    case 'calibration':
      return (
        'The aligned mean prediction minus the observed mean in D will be ' +
        cmp +
        ' than B’s value (' +
        brief(bias(r.earlier)) +
        ').'
      )
  }
}
export const names = {
  mix: 'Population mix',
  missing: 'Missing measurements',
  calibration: 'Calibration',
  site: 'Site difference',
}
export const reasons = {
  groups: 'Too few observations in one or both groups.',
  sites: 'The original site labels could not be matched exactly in D.',
  unstable: 'Insufficient variation or unstable resamples.',
}
export function verdict(h: Hypothesis, check: Check) {
  if ('reason' in check) return 'Unavailable'
  const [v, l, u] = check.interval.map((x) => x * h.sign)
  return Math.min(v, l, u) > 0
    ? 'Supported'
    : Math.max(v, l, u) < 0
      ? 'Opposite direction'
      : 'Inconclusive'
}

export function interpretation(h: Hypothesis, check: Check) {
  if ('reason' in check) {
    if (h.kind === 'site' && check.reason === 'groups')
      return 'Each site needs 30 complete participants and, for binary outcomes, at least five in each class.'
    if (h.kind === 'missing' && check.reason === 'groups')
      return 'Fewer than ten excluded participants had a known outcome.'
    return reasons[check.reason]
  }
  switch (verdict(h, check)) {
    case 'Opposite direction':
      return 'The difference ran counter to the registered prediction. Reconsider this explanation.'
    case 'Inconclusive':
      return 'The data did not resolve the predicted direction.'
    default:
      return {
        mix: 'The estimated gain was sensitive to population composition in the predicted direction.',
        missing:
          'The scored participants differed from those excluded. Check how missing measurements affected selection.',
        calibration:
          'The shift in average prediction error relative to B recurred. Check calibration across the prediction range.',
        site: 'The site difference recurred. Compare measurement and recruitment practices across sites.',
      }[h.kind]
  }
}

export function explanationSnapshot(test: MappingTest): Snapshot {
  const { fresh, tests, result } = test.followup!
  const title = (result ? 'Explanation tests for ' : 'Registered explanations for ') + test.outcome
  const supported = result?.checks.filter((c, i) => verdict(tests[i], c) === 'Supported').length
  const unavailable = result?.checks.filter((c) => 'reason' in c).length
  const caveat = tests.some((h) => h.kind === 'mix' && h.index === 0)
    ? ' Matching outcome proportions uses known outcomes and cannot forecast future performance.'
    : ''
  const rows = tests.map((h, i) => ({
    label: names[h.kind],
    value: result
      ? { Supported: 1, 'Opposite direction': -1, Inconclusive: 0, Unavailable: 0 }[
          verdict(h, result.checks[i])
        ]
      : h.sign,
  }))
  const text = [
    title + '. Cohort D · ' + fresh.name + ' v' + fresh.number + '.',
    result
      ? supported +
        ' of ' +
        tests.length +
        ' predictions supported in D. ' +
        (unavailable ? unavailable + ' unavailable. ' : '') +
        result.complete +
        '/' +
        result.total +
        ' scored.'
      : 'Registered before reading D. Run only with independent participants and the same definitions, timing and coding as B.',
    ...tests.map((h, i) => {
      const c = result?.checks[i]
      return (
        prediction(test, h) +
        (c
          ? ' ' +
            verdict(h, c) +
            '. ' +
            interpretation(h, c) +
            ('reason' in c
              ? ''
              : ' Difference ' +
                brief(c.interval[0]) +
                ' (adjusted interval ' +
                brief(c.interval[1]) +
                ' to ' +
                brief(c.interval[2]) +
                ').')
          : '')
      )
    }),
    'Use the frozen model and mappings. Score reduction is uncorrected minus aligned ' +
      test.metric +
      '. Only D is resampled. Keep all ' +
      tests.length +
      ' tests in the family, including unavailable checks. Use 2,400 participant resamples and two-sided Bonferroni-adjusted percentile intervals targeting 95% family coverage. Support requires the estimate and both bounds strictly in the predicted direction.',
    'These checks test recurring patterns. They cannot establish causation.' + caveat,
    'Original C conclusion unchanged. ' + testVerdict(test).slice(0, 3).join(' '),
  ].join('\n')
  return {
    name: result ? 'explanation-results.txt' : 'registered-explanations.txt',
    text,
    mappingTest: test,
    chart: {
      synthetic: false,
      title,
      axis: result ? 'Direction relative to prediction' : 'Predicted direction',
      rows,
    },
  }
}

export function register(parent: MappingTest, parentId: string, fresh: Pin) {
  const r = parent.evaluation?.exploration
  if (!r || parent.followup)
    throw Error('Choose the original completed replication investigation in this chat.')
  if (
    parent.sources.some((p) => p.id === fresh.id || p.sha256 === fresh.sha256) ||
    [...parent.copies, parent.evaluation!.copyHash].includes(fresh.sha256)
  )
    throw Error('Choose a new independent cohort for the explanation tests.')
  const tests = propose(r)
  if (!tests.length)
    throw Error('No directional explanation could be specified from the earlier comparisons.')
  return explanationSnapshot({ ...parent, followup: { version: 1, parentId, fresh, tests } })
}

// Fixed seed and rank convention shared with the exported base R script.
// Draw whole participants, keeping original and aligned losses paired.
export function bootstrap(n: number, k: number, estimate: (indices: number[]) => number): Check {
  const idx = Array.from({ length: n }, (_, i) => i)
  const point = estimate(idx)
  const draws: number[] = []
  let seed = 871
  for (let b = 0; b < 2400; b++) {
    for (let j = 0; j < n; j++) {
      seed = (seed * 16807) % 2147483647
      idx[j] = seed % n
    }
    const value = estimate(idx)
    if (Number.isFinite(value)) draws.push(value)
  }
  draws.sort((x, y) => x - y)
  const tail = Math.floor((draws.length * 0.025) / k)
  const lo = draws[tail],
    hi = draws[draws.length - 1 - tail]
  if (
    draws.length < 2376 ||
    !Number.isFinite(point) ||
    hi - lo <= 1e-12 * Math.max(1, Math.abs(point))
  )
    return { reason: 'unstable' }
  return { interval: [point, lo, hi] }
}

export function checkExplanations(
  test: MappingTest,
  b: Rows,
  d: Rows,
  cSource: Dataset,
  dSource: Dataset,
) {
  const { tests } = test.followup!
  const { actual, errors, predictions } = d.aligned
  const n = actual.length,
    binary = test.metric === 'Brier score'
  const score = (m: number) => (binary ? m : Math.sqrt(m))
  const complete = d.rows.map((row) => row.slice(1).every(Boolean))
  let groups: number[] | undefined
  const checks = tests.map((h): Check => {
    if (h.kind === 'calibration') {
      const reference = bias(test.evaluation!.exploration!.earlier)
      return bootstrap(n, tests.length, (idx) => {
        let total = 0
        for (const i of idx) total += predictions[i] - actual[i]
        return total / n - reference
      })
    }
    if (h.kind === 'missing') {
      const known = d.rows.filter((row) => row[1])
      const values = known.map((row) =>
        binary
          ? Number(['1', 'yes', 'true', 'case'].includes(row[1].toLowerCase()))
          : Number(row[1]),
      )
      const included = known.map((row) => row.slice(1).every(Boolean))
      if (known.length - n < 10) return { reason: 'groups' }
      return bootstrap(known.length, tests.length, (idx) => {
        let excluded = 0,
          a = 0,
          z = 0
        for (const i of idx)
          if (included[i]) z += values[i]
          else {
            a += values[i]
            excluded++
          }
        return a / excluded - z / (idx.length - excluded)
      })
    }
    let left: boolean[],
      weight = 0
    if (h.kind === 'mix') {
      const cut = test.evaluation!.exploration!.fields[h.index].split!
      const side = (rows: Rows) =>
        (h.index === 0 ? rows.aligned.actual : rows.aligned.fields[h.index - 1]).map(
          (v) => v <= cut,
        )
      const earlier = side(b)
      weight = earlier.filter(Boolean).length / earlier.length
      left = side(d)
      const count = left.filter(Boolean).length
      if (Math.min(count, n - count) < 10) return { reason: 'groups' }
    } else {
      const c = siteLabels(cSource),
        fresh = siteLabels(dSource)
      if (
        !c.unique ||
        !fresh.unique ||
        fresh.unique.length !== c.unique.length ||
        !fresh.unique.every((s) => c.unique!.includes(s))
      )
        return { reason: 'sites' }
      const keys = fresh.groups.map((g) => c.unique!.indexOf(fresh.unique![g - 1]) + 1)
      const scored = keys.filter((_, i) => complete[i])
      for (let j = 1; j <= c.unique.length; j++) {
        const y = actual.filter((_, i) => scored[i] === j)
        const events = y.filter(Boolean).length
        if (y.length < 30 || (binary && Math.min(events, y.length - events) < 5))
          return { reason: 'groups' }
      }
      groups = keys
      left = scored.map((g) => g === h.index)
    }
    return bootstrap(n, tests.length, (idx) => {
      let count = 0,
        a = 0,
        before = 0,
        z = 0,
        after = 0
      for (const i of idx) {
        if (left[i]) {
          count++
          a += d.original.errors[i]
          z += errors[i]
        } else {
          before += d.original.errors[i]
          after += errors[i]
        }
      }
      const u = a / count,
        v = z / count,
        x = before / (n - count),
        y = after / (n - count)
      if (h.kind === 'site') return score(u) - score(v) - (score(x) - score(y))
      return (
        score(weight * u + (1 - weight) * x) -
        score(weight * v + (1 - weight) * y) -
        (score((before + a) / n) - score((after + z) / n))
      )
    })
  })
  return { checks, groups }
}

export async function evaluateExplanations(
  test: MappingTest,
  planId: string,
  load: Parameters<typeof evaluateMapping>[2],
) {
  const { followup: f, ...parent } = test
  if (!f || (f.result && f.result.planId !== planId))
    throw Error('Select the registered explanation plan.')
  const expected = register(parent, f.parentId, f.fresh).mappingTest!.followup!
  if ((await jsonFingerprint(expected.tests)) !== (await jsonFingerprint(f.tests)))
    throw Error('The registered predictions changed.')
  const originals = await load(parent.sources)
  const replay = await evaluateMapping(parent, parent.evaluation!.lockId, async (pins) =>
    pins.map((p) => originals.find((x) => x.pin.id === p.id)!),
  )
  if ((await jsonFingerprint(replay.snapshot.mappingTest)) !== (await jsonFingerprint(parent)))
    throw Error('The original investigation could not be reproduced. No fresh data opened.')
  const [fresh] = await load([f.fresh])
  const seen = new Set<string>()
  for (const entry of [...originals.slice(2), fresh]) identities(entry.table, seen)
  const prior = replay.prior
  const result = await scoreHeldOut(
    parent,
    planId,
    originals.slice(0, 4),
    prior,
    fresh,
    f.fresh,
    'D',
  )
  if (signature(result.validation) === signature(replay.result.validation))
    throw Error('Cohort D repeats the analysis rows from C.')
  const rows = result.comparisonRows!()
  const { checks, groups } = checkExplanations(
    test,
    prior.comparisonRows!(),
    rows,
    originals[4].table,
    fresh.table,
  )
  const record = {
    planId,
    copyHash: result.snapshot.mappingRun!.copies[1],
    total: rows.rows.length,
    complete: rows.aligned.actual.length,
    checks,
  }
  const snapshot = explanationSnapshot({ ...parent, followup: { ...f, result: record } })
  return { snapshot, result, groups, earlier: prior.validation }
}
