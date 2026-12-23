import type { Dataset } from './dataset.ts'
import { isMissing, measurement } from './descriptive.ts'
import { snapshot } from './resultSummary.ts'
import { fitCoxRows } from './survivalInference.ts'
import { privateColumn } from './tableGuide.ts'

export type SurvivalValidationPlan = {
  external: string
  id: number
  time: number
  event: number
  predictors: number[]
  horizon: number
  unit: string
}

export function survivalValidationGoal(q: string) {
  return (
    /\b(?:cox|survival|time[ -]to[ -]event)\b/i.test(q) &&
    /\b(?:validat\w*|transport\w*|generali[sz]\w*|holds? up|test (?:it|on|in|against)|independent cohort)\b/i.test(
      q,
    )
  )
}

// The file resolver replaces each @reference with "this table" in mention
// order. Never quietly use a stated test file for training.
export function checkCohortOrder(goal: string) {
  const parts = goal.split('this table')
  if (parts.length !== 3)
    throw Error('Give each cohort once, training first and validation second.')
  const [before, between, after] = parts
  const validationFirst =
    /\b(?:test|validat\w*) (?:it |the model )?(?:on |in |using |against )?$/i.test(before)
  const trainingSecond =
    /\b(?:train\w*|fit|develop\w*) (?:it |the model )?(?:on |in |using |from )?$/i.test(between)
  if (
    validationFirst ||
    trainingSecond ||
    /^ (?:as |is )?(?:the )?(?:validation|test)\b/i.test(between) ||
    /^ (?:as |is )?(?:the )?(?:training|development)\b/i.test(after) ||
    /\b(?:test|validation) (?:set|cohort|data|file)[ ,:]*$/i.test(before)
  )
    throw Error('Mention the training table first and the independent validation table second.')
}

const normalized = (s: string) => s.toLowerCase().replace(/[_ -]/g, '')
const idPattern = /^(?:(?:subject|participant|patient|person|study|record|case)?id|pid)$/
const clean = (s: string) =>
  s
    .toLowerCase()
    .replace(/[ _-]+/g, ' ')
    .trim()
export function validationPlan(t: Dataset, q: string, v?: Dataset): SurvivalValidationPlan {
  if (!v?.sha256 || t.sha256 === v.sha256)
    throw Error(
      'Provide distinct cohorts with independent participants, training first and validation second.',
    )
  if (
    /\b(?:competing|weibull|forest|parametric|elastic net|ridge|lasso|fine.gray|kaplan|log.rank|multiple events|time[- ](?:dependent|varying|updated)|landmark|delayed entry|recurrent|repeated|interaction\w*|imput\w*|logistic|spline\w*|log|nonlinear|strat\w*|recalibrat\w*|refit|exclude\w*|zero|censor\w*|coded|subset|adjust\w*|efron)\b/i.test(
      q,
    )
  )
    throw Error(
      'Use complete baseline rows with one endpoint, 1 for the event and 0 for censoring. Name all numeric predictors together after “using”.',
    )
  if (
    /\b(?:first (?:table|file|cohort) (?:is|as|for) (?:the )?(?:test|validation)|(?:train|fit|develop)\w* (?:it |the model )?(?:on|in|using) (?:the )?second)\b/i.test(
      q,
    )
  )
    throw Error('Mention the training table first and the independent validation table second.')
  const fields = t.columns.map(normalized)
  function column(pattern: RegExp, role: string) {
    const indices = fields.flatMap((name, i) => (pattern.test(name) ? [i] : []))
    if (indices.length !== 1)
      throw Error('Use one unambiguous ' + role + ' column in both cohorts.')
    return indices[0]
  }
  const id = column(idPattern, 'participant ID')
  const event = column(
    /^(?:event|status|failure|death|eventstatus|eventindicator)$/,
    'event (1) or censored (0)',
  )
  const time = column(
    /^(?=\w)(?:time|duration|followup|rfstime|survivaltime|followuptime)?(?:days?|months?|years?|weeks?)?$/,
    'follow-up time',
  )
  const horizons = [...q.matchAll(/\b(\d+(?:\.\d+)?)[ -]+(days?|weeks?|months?|years?)\b/gi)]
  if (
    horizons.length !== 1 ||
    /[-−]\s*\d/.test(q) ||
    +horizons[0][1] <= 0 ||
    +horizons[0][1] > 1e100
  )
    throw Error('Give one prediction horizon in the units of the time column, such as 365 days.')
  const [, h, units] = horizons[0]
  const unit = units.toLowerCase().replace(/s$/, '') + 's'
  const suffix = fields[time].match(/(day|week|month|year)s?$/)?.[1]
  if (suffix && suffix + 's' !== unit)
    throw Error('Use the same units for the horizon and follow-up column.')
  if (
    /\b(?:curves?|km|ROC|auc|brier|nomogram|stepwise|cross.validation|hazard ratios?|categorical|resampl\w*|multistate|switch|reverse|drop|remove)\b/i.test(
      q,
    )
  )
    throw Error(
      'External validation compares Cox risk ranking and calibration. Request that comparison separately from other analyses.',
    )
  const list = q
    .replace(/\b(?:using|with) this table\b/gi, 'this table')
    .replace(/,?\s+(?:and )?then (?=validate|test|compare|check|explain)/gi, '. ')
    .match(
      /\b(?:using|predictors?\s*(?:are|:)|with)\s+(.+?)(?=\s+(?:in|on|from|for|at|to|across|against|generali[sz]\w*|holds? up|trained|as predictors?|and (?:test|validate|compare|explain|check|diagnose|plot))\b|[.?!;]|$)/i,
    )
  if (!list)
    throw Error('Name one to six numeric baseline predictors after “using”, in order of priority.')
  const predictors = list[1].split(/\s*(?:,\s*(?:and\s+)?|\+|\band\b)\s*/i).map((label) => {
    const matches = t.columns.flatMap((s, j) => (clean(s) === clean(label) ? [j] : []))
    const j = matches[0]
    if (
      matches.length !== 1 ||
      privateColumn(t.columns[j]) ||
      [id, time, event].includes(j) ||
      t.columns[j].length > 50
    )
      throw Error(
        'Each predictor must be a distinct baseline measurement in both tables. Check the column names after “using”.',
      )
    return j
  })
  if (predictors.length > 6 || new Set(predictors).size !== predictors.length)
    throw Error('Use up to six distinct numeric predictors.')
  return { external: v.sha256, id, time, event, predictors, horizon: +h, unit }
}

type Row = { time: number; event: boolean; x: number[] }
const sum = (a: number[]) => a.reduce((s, v) => s + v, 0)
const mean = (a: number[]) => sum(a) / a.length
const norm = (a: number[]) => Math.sqrt(sum(a.map((x) => x * x)))
const f = (v: number) => String(+v.toPrecision(4))
const pct = (v: number) => (100 * v).toFixed(1) + '%'
function cohort(t: Dataset, columns: string[], seen: Set<string>, h: number) {
  const indexes = columns.map((name) => {
    const match = t.columns.flatMap((s, j) => (s.toLowerCase() === name.toLowerCase() ? [j] : []))
    if (match.length !== 1)
      throw Error('Both cohorts need matching headers and units for ' + name + '.')
    return match[0]
  })
  const rows: Row[] = []
  let missing = 0
  for (const record of t.rows) {
    const [id, time, status, ...values] = indexes.map((j) => record[j])
    const key = id.toLowerCase().replace(/^0+(?=\d+$)/, '')
    if (isMissing(id, 'common') || seen.has(key))
      throw Error(
        'Participant IDs must be present, unique and disjoint. Check for repeats or overlapping cohorts.',
      )
    seen.add(key)
    const duration = measurement(time)
    if (!duration || duration <= 0 || !/^[01]$/.test(status))
      throw Error(
        'Check every follow-up time and event. Use positive times, 1 for event and 0 for censored. Missing endpoints and competing events are unsupported.',
      )
    const x = values.map((s) => {
      if (isMissing(s, 'common')) return null
      const n = measurement(s)
      if (n === null)
        throw Error(
          'Use numeric baseline predictors. Recode categories explicitly before validation.',
        )
      return n
    })
    if (x.includes(null)) {
      missing++
      continue
    }
    rows.push({ time: duration, event: status === '1', x: x as number[] })
  }
  rows.sort((a, b) => b.time - a.time)
  const events = rows.filter((r) => r.event).length
  const atRisk = rows.filter((r) => r.time >= h).length
  if (events < 10 || rows.length < 30)
    throw Error(
      'Too little information for external validation. Each cohort needs at least 30 complete rows and 10 events.',
    )
  if (atRisk < 10 || !rows.some((r) => r.event && r.time <= h))
    throw Error(
      'Choose a horizon with events and at least 10 still at risk in each cohort. Predictions were not extrapolated.',
    )
  return {
    rows,
    stats: {
      n: rows.length,
      events,
      missing,
      atRisk,
      censoredEarly: rows.filter((r) => !r.event && r.time < h).length,
    },
  }
}

// Descending follow-up. At a tied time compare failures to censored subjects,
// never to each other. Two sweeps count each person's contribution to both
// numerator and denominator, including as a longer-lived comparator.
export function concordance(rows: Row[], scores: number[]) {
  const n = rows.length
  const ranks = new Map([...new Set(scores)].sort((a, b) => a - b).map((v, i) => [v, i + 1]))
  const rank = scores.map((s) => ranks.get(s)!)
  const pairs = new Float64Array(n),
    credit = new Float64Array(n)
  for (const forward of [true, false]) {
    const tree = new Float64Array(n + 1)
    let count = 0
    function add(j: number) {
      count++
      for (let k = rank[j]; k <= n; k += k & -k) tree[k]++
    }
    function prefix(k: number) {
      let v = 0
      for (; k > 0; k -= k & -k) v += tree[k]
      return v
    }
    function include(j: number) {
      const mid = (prefix(rank[j]) + prefix(rank[j] - 1)) / 2
      credit[j] += forward ? mid : count - mid
      pairs[j] += count
    }
    for (let i = forward ? 0 : n - 1; i >= 0 && i < n;) {
      const step = forward ? 1 : -1
      let end = i
      while (rows[end]?.time === rows[i].time) end += step
      if (forward) {
        for (let j = i; j !== end; j++) if (!rows[j].event) add(j)
        for (let j = i; j !== end; j++) if (rows[j].event) include(j)
        for (let j = i; j !== end; j++) if (rows[j].event) add(j)
      } else {
        for (let j = i; j !== end; j--) if (rows[j].event) include(j)
        for (let j = i; j !== end; j--) if (rows[j].event) add(j)
        for (let j = i; j !== end; j--) if (!rows[j].event) include(j)
      }
      i = end
    }
  }
  const total = sum([...pairs]) / 2
  if (!total) throw Error('No comparable event pairs.')
  const c = sum([...credit]) / (2 * total)
  const influence = Array.from(credit, (v, j) => (v - c * pairs[j]) / total)
  return { c, influence, se: norm(influence) }
}

// At the horizon, compare the average frozen Breslow risk with marginal
// Kaplan–Meier risk. Both include participants censored before the horizon.
function cumulative(rows: Row[], h: number, lp?: number[]) {
  let risk = 0,
    hazard = 0,
    survival = 1,
    greenwood = 0
  for (let i = 0; i < rows.length;) {
    const time = rows[i].time
    let d = 0
    do {
      risk += lp ? Math.exp(lp[i]) : 1
      if (rows[i].event) d++
      i++
    } while (rows[i]?.time === time)
    if (time <= h && d) {
      hazard += d / risk
      survival *= 1 - d / i
      if (i > d) greenwood += d / (i * (i - d))
    }
  }
  return { hazard, observed: 1 - survival, se: survival * Math.sqrt(greenwood) }
}
function interval(x: number, se: number) {
  return f(x) + ' (95% CI ' + f(x - 1.96 * se) + ' to ' + f(x + 1.96 * se) + ')'
}

export function validateSurvival(t: Dataset, p: SurvivalValidationPlan, v?: Dataset) {
  if (!v || !v.sha256 || p.external !== v.sha256 || t.sha256 === p.external)
    throw Error('Use the original independent validation table.')
  const columns = [p.id, p.time, p.event, ...p.predictors].map((i) => t.columns[i])
  if (
    columns.some((c) => !c) ||
    new Set(columns).size !== columns.length ||
    !idPattern.test(normalized(columns[0]))
  )
    throw Error('Check the original column mapping.')
  const seen = new Set<string>()
  const a = cohort(t, columns, seen, p.horizon),
    b = cohort(v, columns, seen, p.horizon)
  const labels = columns.slice(3)
  const shift = labels.map((name, i) => {
    const x = a.rows.map((r) => r.x[i]),
      y = b.rows.map((r) => r.x[i])
    const m = mean(x),
      sd = norm(x.map((z) => z - m)) / Math.sqrt(x.length - 1)
    if (!(sd > 0) || !Number.isFinite(sd)) throw Error('No training variation in ' + name + '.')
    const lo = Math.min(...x),
      hi = Math.max(...x)
    if (
      new Set(x).size === 2 &&
      x.every((z) => z === 0 || z === 1) &&
      y.some((z) => z !== 0 && z !== 1)
    )
      throw Error(
        'Check binary coding for ' +
          name +
          '. Validation values differ from the 0/1 training codes.',
      )
    const outside = y.filter((z) => z < lo || z > hi).length
    const skew = mean(x.map((z) => ((z - m) / sd) ** 3))
    return { name, lo, hi, standardized: (mean(y) - m) / sd, outside, skew, nonnegative: lo >= 0 }
  })
  // Check extrapolation separately, keeping the original model and endpoint.
  const supported = b.rows.filter((r) => r.x.every((z, j) => z >= shift[j].lo && z <= shift[j].hi))
  const specs = [{ label: 'Linear terms', log: -1, width: labels.length }]
  if (labels.length > 1) specs.push({ label: labels[0] + ' alone', log: -1, width: 1 })
  const log = shift
    .map((s, i) => ({ i, ...s }))
    .filter((s) => s.nonnegative && s.skew > 1 && new Set(a.rows.map((r) => r.x[s.i])).size > 2)
    .sort((a, b) => b.skew - a.skew)[0]
  if (log) specs.push({ label: 'log(1 + ' + log.name + ')', log: log.i, width: labels.length })
  const observed = cumulative(b.rows, p.horizon)
  let original: number[] = []
  const failures: string[] = []
  const models = specs.flatMap(({ label, log, width }, i) => {
    try {
      const design = (r: Row) => r.x.slice(0, width).map((z, k) => (k === log ? Math.log1p(z) : z))
      if (log >= 0 && b.rows.some((r) => r.x[log] < 0))
        throw Error('Validation values fall outside the nonnegative transformation domain.')
      const fit = fitCoxRows(
        a.rows.map((r) => ({ ...r, x: design(r) })),
        labels.slice(0, width),
        'breslow',
      )
      const beta = fit.coefficients.map((c) => c.estimate)
      const score = (r: Row) => sum(design(r).map((z, k) => z * beta[k]))
      const center = mean(a.rows.map(score))
      const train = a.rows.map((r) => score(r) - center),
        test = b.rows.map((r) => score(r) - center)
      if ([...train, ...test].some((x) => !Number.isFinite(x) || Math.abs(x) > 500))
        throw Error('Extreme scores. Check measurement scales and predictor ranges.')
      let within = null
      if (
        i === 0 &&
        supported.length !== b.rows.length &&
        supported.length >= 30 &&
        supported.filter((r) => r.event).length >= 10
      ) {
        try {
          const { c, se } = concordance(
            supported,
            supported.map((r) => score(r) - center),
          )
          within = { c, se, n: supported.length }
        } catch {
          /* Tied events can leave no comparable pairs in this subset. */
        }
      }
      const apparent = concordance(a.rows, train).c
      const { c, se, influence } = concordance(b.rows, test)
      if (!i) original = influence
      const changeSE = norm(influence.map((z, k) => z - original[k]))
      const { hazard } = cumulative(a.rows, p.horizon, train)
      const predicted = mean(test.map((z) => -Math.expm1(-hazard * Math.exp(z))))
      let slope = null
      try {
        if (Math.max(...test) === Math.min(...test))
          throw Error('No variation in validation scores.')
        const check = fitCoxRows(
          b.rows.map((r, k) => ({ ...r, x: [test[k]] })),
          ['Score'],
          'breslow',
        )
        const { estimate, se } = check.coefficients[0]
        slope = { estimate, se, ph: check.ph?.p ?? null }
      } catch {
        /* Unstable calibration must not discard valid ranking results. */
      }
      return [
        { label, within, beta, ph: fit.ph?.p ?? null, apparent, c, se, changeSE, predicted, slope },
      ]
    } catch (e) {
      if (!i) throw e
      failures.push(label + ' unavailable. ' + (e as Error).message)
      return []
    }
  })
  const first = models[0]
  const h = p.horizon + ' ' + p.unit
  const ranked = models.filter((m) => m.se > 0 && m.c - 1.96 * m.se > 0.5).length
  const stronger = models
    .slice(1)
    .filter((m) => m.changeSE > 0 && m.c - first.c > 1.96 * m.changeSE)
  const interpretation = [
    !first.slope
      ? 'The original score could not be calibrated reliably.'
      : first.slope.estimate + 1.96 * first.slope.se < 0
        ? 'Higher scores tracked lower hazards. Check event coding and population differences.'
        : first.slope.estimate + 1.96 * first.slope.se < 1
          ? 'The original model exaggerated risk differences between participants.'
          : first.slope.estimate - 1.96 * first.slope.se > 1
            ? 'The original model understated risk differences between participants.'
            : '',
    first.slope &&
    Math.abs(first.slope.estimate - 1) > 1.96 * first.slope.se &&
    models
      .slice(1)
      .some(
        (m) =>
          m.slope &&
          Math.abs(m.slope.estimate - 1) < Math.abs(first.slope!.estimate - 1) &&
          Math.abs(m.predicted - observed.observed) > Math.abs(first.predicted - observed.observed),
      )
      ? 'A slope closer to 1 came with a larger average risk error.'
      : '',
    stronger.length
      ? 'Ranking improved for ' +
        stronger.map((m) => m.label).join(', ') +
        '. Check absolute risk separately.'
      : models.length > 1
        ? 'No alternative clearly improved ranking.'
        : '',
    models.some((m) => (m.ph ?? 1) < 0.05 || (m.slope?.ph ?? 1) < 0.05)
      ? 'Effects may vary over time. Treat pooled slopes cautiously.'
      : '',
    failures.length ? 'Some alternatives could not be evaluated.' : '',
  ]
    .filter(Boolean)
    .join(' ')
  const summary =
    ranked === models.length
      ? 'Every evaluated model ranked event risk above chance in validation.'
      : ranked
        ? 'Evidence for above-chance ranking depended on the specification.'
        : 'No model clearly ranked event risk above chance in validation.'
  const risk = first.predicted - observed.observed
  const largest = shift
    .slice()
    .sort((a, b) => Math.abs(b.standardized) - Math.abs(a.standardized))[0]
  const results = models.map((m, i) => {
    const delta = m.c - first.c
    const slope = m.slope
    return [
      m.label +
        ' · validation C ' +
        (m.se ? interval(m.c, m.se) : f(m.c) + ' (uncertainty unavailable)') +
        '.',
      i
        ? 'Paired change ' +
          (m.changeSE
            ? interval(delta, m.changeSE) +
              (Math.abs(delta) > 1.96 * m.changeSE
                ? delta > 0
                  ? ' favors this alternative.'
                  : ' favors the original.'
                : ' is inconclusive.')
            : f(delta) + ' (no measurable variation).')
        : '',
      'Predicted risk ' + pct(m.predicted) + '.',
      slope
        ? 'Calibration slope ' +
          interval(slope.estimate, slope.se) +
          (slope.estimate + 1.96 * slope.se < 0
            ? ' suggests reversed risk ordering.'
            : Math.abs(slope.estimate - 1) > 1.96 * slope.se
              ? slope.estimate < 1
                ? ' suggests an overly wide score spread.'
                : ' suggests a compressed score spread.'
              : ' is compatible with 1.')
        : 'Calibration slope unavailable.',
      'Time trend p · training ' +
        (m.ph === null ? 'unavailable' : f(m.ph)) +
        ', validation ' +
        (slope?.ph == null ? 'unavailable' : f(slope.ph)) +
        '.',
    ]
      .filter(Boolean)
      .join(' ')
  })
  const notes = [
    summary +
      ' At ' +
      h +
      ' the original model predicted ' +
      pct(first.predicted) +
      ' risk versus ' +
      pct(observed.observed) +
      ' observed (' +
      (Math.abs(risk) * 100).toFixed(2) +
      ' percentage points ' +
      (risk >= 0 ? 'higher' : 'lower') +
      '). ' +
      interpretation,
    'Training → validation · ' +
      a.stats.n +
      ' → ' +
      b.stats.n +
      ' complete participants, ' +
      a.stats.events +
      ' → ' +
      b.stats.events +
      ' events, ' +
      a.stats.missing +
      ' → ' +
      b.stats.missing +
      ' excluded for missing predictors, ' +
      a.stats.censoredEarly +
      ' → ' +
      b.stats.censoredEarly +
      ' censored before ' +
      h +
      ', ' +
      a.stats.atRisk +
      ' → ' +
      b.stats.atRisk +
      ' still at risk.',
    'Largest mean shift · ' +
      largest.name +
      ' ' +
      f(largest.standardized) +
      ' training SD. ' +
      shift.map((s) => s.name + ' outside training range ' + s.outside).join(', ') +
      '. Early censoring ' +
      pct(a.stats.censoredEarly / a.stats.n) +
      ' → ' +
      pct(b.stats.censoredEarly / b.stats.n) +
      '. Check population mix, units, missingness and follow-up.',
    ...(supported.length === b.rows.length
      ? []
      : [
          first.within
            ? 'Restricting validation to ' +
              first.within.n +
              ' people inside all training ranges gave C ' +
              (first.within.se ? interval(first.within.c, first.within.se) : f(first.within.c)) +
              (first.within.se && first.within.c - 1.96 * first.within.se > 0.5
                ? '. Ranking was above chance in this subset.'
                : '. Above-chance ranking is uncertain in this subset.')
            : 'Only ' +
              supported.length +
              ' people were inside all training ranges. Insufficient information to repeat the ranking check.',
        ]),
    ...results,
    ...failures,
    ...(a.stats.events < labels.length * 10
      ? ['Few training events per coefficient. Check for overfitting.']
      : []),
    'Cox model · ' +
      columns[1] +
      ' in ' +
      p.unit +
      ', ' +
      columns[2] +
      ' = 1 for event, 0 for censoring. Baseline predictors in order · ' +
      labels.join(', ') +
      '. Confirm independent participants, matching time origins, endpoint definitions and units.',
    'Training-only fits with Breslow ties. Alternatives use the first predictor alone or log-transform the most right-skewed nonnegative predictor when training skewness exceeds 1. All fits use the same complete rows. No validation refitting for prediction.',
    'Harrell C uses all follow-up and depends on censoring. Training C is optimistic. Paired 95% intervals use validation participant influence values conditional on training. Score slopes use validation Cox fits. Time trend flags use elapsed-time tests at p < 0.05.',
    'Observed Kaplan–Meier risk ' +
      pct(observed.observed) +
      ' (Greenwood SE ' +
      pct(observed.se) +
      ')' +
      ' assumes independent censoring. Risk gaps are descriptive. Exploratory comparisons are unadjusted for multiplicity. Confirm any change in another cohort.',
  ]
  return {
    report: { training: a.stats, validation: b.stats, shift, models, observed, failures },
    figure: undefined,
    snapshot: snapshot(
      'External survival validation',
      'Harrell C · 0.5 is chance · higher is better',
      models.flatMap((m) => [
        { label: m.label + ' · training', value: m.apparent },
        { label: m.label + ' · validation', value: m.c },
      ]),
      notes,
      false,
    ),
  }
}
