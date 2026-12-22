import { index } from './dataPlans.ts'
import type { Dataset } from './dataset.ts'
import { isMissing } from './descriptive.ts'
import type { MixedPlan, Person } from './mixed.ts'
import { siteKeys } from './siteValidation.ts'
import { critical95 } from './studyAnalysis.ts'

export type Profile = {
  n: number
  observations: number
  missing: number
  terminal: number
  outside: number
  unscored: number
  time: number
  first: number
  whole: number
  secondGroup: number
}
export type SiteProfile = Profile & {
  signed: number
  squared: number
  squaredBias: number
  secondSquared: number
  withGaps: number
  gapSquared: number
  half: number
}
const empty = (): Profile => ({
  n: 0,
  observations: 0,
  missing: 0,
  terminal: 0,
  outside: 0,
  unscored: 0,
  time: 0,
  first: 0,
  whole: 0,
  secondGroup: 0,
})
function record(
  p: Profile,
  arm: number,
  values: Map<number, number | null>,
  range?: { first: number; last: number },
) {
  let last = -Infinity,
    first = Infinity,
    y0 = 0,
    n = 0,
    time = 0
  for (const [t, y] of values) {
    if (y === null) {
      p.missing++
      continue
    }
    last = Math.max(last, t)
    if (range && (t < range.first || t > range.last)) {
      p.outside++
      continue
    }
    if (t < first) {
      first = t
      y0 = y
    }
    time += t
    if (Number.isInteger(y)) p.whole++
    n++
  }
  if (!n) {
    p.unscored++
    return
  }
  for (const [t, y] of values) if (y === null && t > last) p.terminal++
  p.n++
  p.secondGroup += arm
  p.observations += n
  p.first += y0
  p.time += time / n
}

export function siteAudit(
  train: Dataset,
  validation: Dataset,
  plan: MixedPlan,
  people: Map<string, Person>,
  groups: { name: string; first: number; last: number }[],
) {
  const field = plan.site!
  const j = index(field),
    k = train.columns.indexOf(validation.columns[j])
  const keys = siteKeys(validation, field)
  if (k < 0 || [plan.subject, plan.time, plan.outcome, plan.group].includes(k))
    throw Error('Use a separate site column with the same header in both files.')
  const normalize = (s: string) => s.trim().toLowerCase()
  const development = new Set(train.rows.map((r) => normalize(r[k])))
  if (
    [...development].some((s) => isMissing(s, 'common')) ||
    keys.some((v) => development.has(normalize(v)))
  )
    throw Error('Every training row needs a site. Reserve different sites for validation.')
  if (new Set(keys.map(normalize)).size !== keys.length)
    throw Error('Resolve inconsistent capitalization in site labels.')
  const seen = new Map<string, string>()
  const assign = (id: string, site: string) => {
    if (seen.has(id) && seen.get(id) !== site)
      throw Error(
        'A participant belongs to multiple sites. Check IDs before comparing institutions.',
      )
    seen.set(id, site)
  }
  for (const r of train.rows) assign(normalize(r[plan.subject]), normalize(r[k]))
  const reference = empty()
  for (const p of people.values())
    record(
      reference,
      groups.findIndex((g) => g.name === p.name),
      p.values,
    )
  const sites: SiteProfile[] = keys.map(() => ({
    ...empty(),
    signed: 0,
    squared: 0,
    squaredBias: 0,
    secondSquared: 0,
    withGaps: 0,
    gapSquared: 0,
    half: 0,
  }))
  return {
    row: (id: string, r: string[]) => assign(id, r[j]),
    person: (id: string, arm: number, values: Map<number, number | null>, errors: number[]) => {
      const s = sites[keys.indexOf(seen.get(id)!)]
      record(s, arm, values, groups[arm])
      if (!errors.length) return
      const mean = errors.reduce((a, v) => a + v, 0) / errors.length
      s.signed += mean
      s.squaredBias += mean ** 2
      const loss = errors.reduce((a, v) => a + v * v, 0) / errors.length
      s.squared += loss
      if ([...values.values()].some((y) => y === null)) {
        s.withGaps++
        s.gapSquared += loss
      }
      if (arm) s.secondSquared += loss
    },
    finish: () => {
      const small = sites.findIndex((s) => s.n < 8)
      if (small >= 0)
        throw Error(
          'Site ' +
            (small + 1) +
            ' has fewer than eight participants with in-range outcomes. Review coverage before comparing sites.',
        )
      for (const s of sites)
        s.half =
          critical95(s.n - 1) *
          Math.sqrt(Math.max(0, s.squaredBias - s.signed ** 2 / s.n) / (s.n * (s.n - 1)))
      return { reference, sites }
    },
  }
}
export type Transfer = { reference: Profile; sites: SiteProfile[] }
const fmt = (v: number) => String(+v.toPrecision(4))
export const percent = (v: number) => fmt(100 * v) + '%'
export function siteResult(study: Transfer, i: number) {
  const site = study.sites[i]
  const others = study.sites.filter((_, j) => j !== i)
  const offset = others.reduce((s, v) => s + v.signed, 0) / others.reduce((s, v) => s + v.n, 0)
  const { n, signed, half, squared } = site
  const bias = signed / n,
    mse = squared / n
  const spread = Math.sqrt(Math.max(0, mse - bias * bias))
  const share = study.reference.secondGroup / study.reference.n
  const standardized =
    site.secondGroup >= 8 && n - site.secondGroup >= 8
      ? Math.sqrt(
          (share * site.secondSquared) / site.secondGroup +
            ((1 - share) * Math.max(0, squared - site.secondSquared)) / (n - site.secondGroup),
        )
      : null

  // Per-person change in MSE for a common offset c is c² - 2c * mean(error).
  function correction(c: number) {
    const delta = c * c - 2 * c * bias
    const margin = 2 * Math.abs(c) * half
    const status =
      delta + margin < 0 ? 'Lower error' : delta - margin > 0 ? 'Higher error' : 'Uncertain'
    return { offset: c, rmse: Math.sqrt(Math.max(0, mse + delta)), delta, margin, status }
  }
  const gapError =
    site.withGaps >= 8 && n - site.withGaps >= 8
      ? Math.sqrt(site.gapSquared / site.withGaps) -
        Math.sqrt(Math.max(0, squared - site.gapSquared) / (n - site.withGaps))
      : null
  return {
    site,
    bias,
    half,
    spread,
    standardized,
    gapError,
    rmse: Math.sqrt(mse),
    full: correction(offset),
    partial: correction(offset / 2),
  }
}

export const missingRate = (p: Profile) => p.missing / (p.missing + p.observations + p.outside)
export function siteNotes(study: Transfer, internal: number | null, grouped: boolean) {
  const { reference: r, sites } = study
  const results = sites.map((_, i) => siteResult(study, i))
  const worst = results.reduce((a, b) => (a.rmse >= b.rmse ? a : b))
  const s = worst.site
  const label = 'Site ' + (sites.indexOf(s) + 1)
  const gap = (x: number) => (x > 0 ? '+' : '') + fmt(x)
  const compare = (a: number, b: number) => gap(100 * (a - b)) + ' pp'
  const summary = (key: 'full' | 'partial') => {
    const lower = results.filter((t) => t[key].status === 'Lower error').length
    const higher = results.filter((t) => t[key].status === 'Higher error').length
    return (
      lower + ' lower, ' + higher + ' higher, ' + (sites.length - lower - higher) + ' uncertain'
    )
  }
  return [
    'Across institutions',
    label +
      ' had the largest external RMSE (' +
      fmt(worst.rmse) +
      ')' +
      (internal === null ? '.' : ' versus ' + fmt(internal) + ' in training cross-validation.') +
      (internal !== null && worst.rmse <= internal
        ? ' No site exceeded that internal error.'
        : '') +
      ' Bias ' +
      fmt(worst.bias) +
      ' and residual spread ' +
      fmt(worst.spread) +
      '. ' +
      (Math.abs(worst.bias) > worst.spread
        ? 'Check for a systematic offset.'
        : 'A constant shift alone leaves most squared error unexplained.'),
    label +
      ' differences from training · first observed outcome ' +
      gap(s.first / s.n - r.first / r.n) +
      ', mean visit time ' +
      gap(s.time / s.n - r.time / r.n) +
      (grouped ? ', second group ' + compare(s.secondGroup / s.n, r.secondGroup / r.n) : '') +
      ', missing ' +
      compare(missingRate(s), missingRate(r)) +
      ', whole-number values ' +
      compare(s.whole / s.observations, r.whole / r.observations) +
      '. Check case mix, timing, rounding and follow-up before attributing a cause.',
    ...(worst.standardized === null
      ? []
      : [
          'Using training group proportions changes this site’s RMSE by ' +
            gap(worst.standardized - worst.rmse) +
            '. This checks only the recorded group mix.',
        ]),
    ...(worst.gapError === null
      ? []
      : [
          'At ' +
            label +
            ', participants with explicit gaps had RMSE ' +
            gap(worst.gapError) +
            ' relative to participants without gaps. Missing outcomes cannot be scored.',
        ]),
    'Paired site checks · full offset ' +
      summary('full') +
      '. Half offset ' +
      summary('partial') +
      '. Offsets use other validation sites only. Exploratory intervals exclude calibration uncertainty. Confirm on a fresh site before use.',
    results.some((v) => v.full.status === 'Higher error' || v.partial.status === 'Higher error')
      ? 'At least one correction increased error. Avoid a common correction across sites.'
      : 'Check whether any improvement is large enough to matter in outcome units.',
  ]
}
