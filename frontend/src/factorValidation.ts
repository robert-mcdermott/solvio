import { correctFactors } from './factorCorrection.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, measurement, profile, sum } from './descriptive.ts'
import { independentRisk } from './studyAnalysis.ts'
import { fitPrediction } from './modelRefinement.ts'
import { snapshot } from './resultSummary.ts'

// File references are replaced with "this table" in mention order.
// Match explicit roles before the general two-file routing.
export function correctionFollowup(q: string) {
  return (
    /^(?:(?:please|can you|could you|now) )?(?:(?:propose|try|compare|evaluate|investigate) (?:a |the |possible )?(?:corrective strategies|corrections?|improvements?|fixes)|(?:improve|correct|recalibrate|fix) (?:it|this|the|this model|the model))[, ]+(?:and |then )?(?:test|check|evaluate|validate)(?: (?:it|them|the change|the correction|the best one|the result|the best strategy))? (?:on|in|against|using) this table(?: and (?:update|revise) (?:the )?(?:conclusion|conclusions|report))?[.?!]*$/i.test(
      q.trim(),
    ) ||
    /^(?:(?:please|can you|could you|now) )?(?:independently )?(?:test|evaluate|try|validate|check) (?:a |the |this |that |your |possible )?(?:(?:saved|best|proposed|spline|recommended) )?(?:corrections?|corrective strategies|improvements?|recalibration|alternative model) (?:on|in|against|using|with) this table(?: and (?:update|revise) (?:the )?(?:report|conclusions?))?[.?!]*$/i.test(
      q.trim(),
    )
  )
}
export function correctionQuestion(q: string) {
  if (q.length > 2000) return
  const m = q
    .trim()
    .match(
      /^(.+? this table)[,;?. ]+(?:and |then )?(?:calibrate|recalibrate|validate|choose corrections|compare (?:corrections|corrective strategies))(?: it| the model)? (?:on|using|in) this table[,;?. ]+(?:and |then )?(?:test|evaluate|check|validate)(?: it| the correction| the best correction| the best strategy| improvements| corrections| the result)? (?:on|using|in|against) this table(?: and (?:update|revise) (?:the )?(?:report|conclusions?))?[.?!]*$/i,
    )
  if (m && m[1].split('this table').length === 2) return m[1]
}

// Keep automatic execution limited to a whole, unambiguous two-cohort request.
const validation =
  /^(?:externally )?(?:validate|test|check|evaluate)(?: (?:it|them|these|those|this|the)(?: (?:model|findings|predictors|factors|results))?)? (?:on|in|against|using|with) (?:this table|(?:the )?(?:second|other|independent|validation) (?:file|table|cohort|dataset))(?:[.?!,; ]+(?:and )?(?:(?:investigate|explain|check|diagnose|tell me) (?:why(?: (?:it|they|the (?:model|findings|results|predictors)) (?:fails?|failed|might fail|may fail|doesn['’]t|don['’]t|didn['’]t|do not) (?:to )?(?:generali[sz]e|transfer|replicate))?|(?:what|which (?:findings|predictors)) (?:holds? up|transfers?|changed|generalize)|(?:any )?(?:differences|failures|performance drops?))|what holds up|why might (?:it|they) fail to generali[sz]e))?[.?!]*$/i
export function validationFollowup(q: string) {
  const text = q
    .trim()
    .replace(/^(?:please |can you |now )/i, '')
    .replace(
      /^(?:does it|do (?:they|these (?:predictors|findings|results))) (?:generali[sz]e|transfer|hold up) (?:to|in|on) /i,
      'validate on ',
    )
  return text.length <= 2000 && validation.test(text)
}
export function trainingQuestion(q: string) {
  if (q.length > 2000) return
  const parts = q
    .trim()
    .split(
      /(?:[.?!,;]\s*|\s+)(?:and |then )?(?=(?:externally )?(?:validate|test|check|evaluate|does it|do they|do these)\b)/i,
    )
  if (parts.length === 2 && validationFollowup(parts[1])) return parts[0].trim()
}

type Evidence = { name: string; gain: number; backed: boolean }
const mean = (v: number[]) => sum(v) / v.length
const fmt = (x: number) => String(+x.toPrecision(4))
const normalized = (s: string) => s.trim().toLowerCase()
const id = /^(?:(?:subject|participant|patient|person|study|record|case|sample)?id|pid)$/
export function identities(t: Dataset, seen: Set<string>) {
  const indices = t.columns.flatMap((s, i) =>
    id.test(normalized(s).replace(/[ _-]/g, '')) ? [i] : [],
  )
  if (indices.length !== 1)
    throw Error('Use one unique participant ID column in each cohort to check for overlap.')
  for (const row of t.rows) {
    const key = normalized(row[indices[0]])
    if (isMissing(key, 'common') || seen.has(key))
      throw Error(
        'Participant IDs must be complete, unique and disjoint across cohorts. Check for repeated participants.',
      )
    seen.add(key)
  }
  return indices[0]
}

function independentTable(training: Dataset, test: Dataset, columns: number[], second?: Dataset) {
  if (test.rows.length > 5000) throw Error('Use at most 5,000 validation rows.')
  const risk = independentRisk(test, profile(test, 'common'))
  if (risk) throw Error(risk)
  const seen = new Set<string>()
  identities(training, seen)
  if (second) identities(second, seen)
  identities(test, seen)
  const fields = columns.map((j) => {
    const name = normalized(training.columns[j])
    const matches = test.columns.flatMap((s, i) => (normalized(s) === name ? [i] : []))
    if (matches.length !== 1 || training.columns.filter((s) => normalized(s) === name).length !== 1)
      throw Error(
        'Match the header and units of ' + training.columns[j] + ' exactly in both cohorts.',
      )
    const levels = new Set(
      training.rows.map((r) => normalized(r[j])).filter((v) => !isMissing(v, 'common')),
    )
    return { index: matches[0], name, binary: levels.size === 2, levels }
  })
  const rows = test.rows
    .map((r) =>
      fields.map(({ index, name, binary, levels }) => {
        const value = normalized(r[index])
        if (isMissing(value, 'common')) return null
        const num = measurement(value)
        if (binary ? !levels.has(value) : num === null || /^0\d/.test(value))
          throw Error(
            'Check the validation coding and units for ' +
              name +
              '. Use the training labels and numeric format.',
          )
        return binary ? Number(['1', 'yes', 'true', 'case'].includes(value)) : num
      }),
    )
    .filter((r): r is number[] => r.every((v) => v !== null))
  if (rows.length < 30) throw Error('Use at least 30 complete validation rows.')
  const y = rows.map((r) => r[0])
  if (!fields[0].binary && new Set(y).size < 5)
    throw Error(
      'The validation outcome has fewer than five values. Check the scale and coding against the continuous training outcome.',
    )
  if (new Set(y).size < 2 || (fields[0].binary && Math.min(sum(y), y.length - sum(y)) < 10))
    throw Error(
      'Check variation in the validation outcome. Binary validation requires at least 10 observations in each class.',
    )
  return columns.map((_, j) => rows.map((r) => r[j]))
}

export type ValidationTrace = {
  actual: number[]
  fields: number[][]
  predictions: number[]
  errors: number[]
}

export function validateFactors(
  training: Dataset,
  test: Dataset,
  columns: number[],
  values: number[][],
  binary: boolean,
  factors: Evidence[],
  cv: number,
  positive: (a: number[], b: number[]) => number,
  third?: Dataset,
  observeLoss?: (trace: ValidationTrace) => void,
) {
  // Freeze the full and every reduced model before reading validation values.
  const [y, ...x] = values
  const fit = (indices: number[]) => fitPrediction([y, ...indices.map((i) => x[i])], [], binary)
  const all = x.map((_, i) => i)
  const full = fit(all)
  const reduced = all.map((j) => fit(all.filter((i) => i !== j)))
  const [actual, ...fields] = independentTable(training, test, columns)
  const n = actual.length
  // A reordered copy can have new IDs and a different file digest.
  const signatures = (cols: number[][]) =>
    cols[0].map((_, i) => cols.map((c) => c[i]).join(',')).sort()
  if (n === y.length && signatures(values).join(';') === signatures([actual, ...fields]).join(';'))
    throw Error(
      'The same analysis rows appear in both files. Choose an independent validation cohort.',
    )
  const loss = (pred: number[]) => {
    const errors = actual.map((v, i) => (pred[i] - v) ** 2)
    if (!errors.every((v) => Number.isFinite(v) && v <= 1e100))
      throw Error('Validation predictions are unstable. Check units and scales.')
    return errors
  }
  if (third) {
    return correctFactors(
      training.columns[columns[0]],
      factors.map((r) => r.name),
      binary,
      values,
      [actual, ...fields],
      full,
      reduced,
      () => {
        const next = independentTable(training, third, columns, test)
        const key = signatures(next).join(';')
        if ([values, [actual, ...fields]].some((v) => signatures(v).join(';') === key))
          throw Error(
            'The test cohort repeats earlier analysis rows. Choose an untouched third cohort.',
          )
        return next
      },
      [training.rows.length, test.rows.length, third.rows.length],
    )
  }
  const predictions = full.predictions(fields)
  const baseline = mean(y)
  const base = loss(actual.map(() => baseline))
  const errors = loss(predictions)
  observeLoss?.({ actual, fields, predictions, errors })
  const mse = mean(errors),
    nullMse = mean(base)
  const wins = positive(base, errors)
  const metric = binary ? 'Brier score' : 'RMSE'
  const score = (v: number) => fmt(binary ? v : Math.sqrt(v))
  const good = mse < nullMse && wins >= 488
  const omittedErrors: number[][] = []
  const diagnostics = factors.map((r, j) => {
    const omitted = loss(reduced[j].predictions(fields.filter((_, i) => i !== j)))
    omittedErrors.push(omitted)
    const gain = (100 * (mean(omitted) - mse)) / nullMse
    const repeats = positive(omitted, errors)
    const reverse = gain < 0 ? positive(errors, omitted) : 0
    const column = columns[j + 1]
    const valColumn = test.columns.findIndex(
      (s) => normalized(s) === normalized(training.columns[column]),
    )
    const missing = (t: Dataset, k: number) =>
      t.rows.filter((r) => isMissing(r[k], 'common')).length / t.rows.length
    const missingShift = 100 * (missing(test, valColumn) - missing(training, column))
    const center = mean(x[j]),
      sd = Math.sqrt(mean(x[j].map((v) => (v - center) ** 2)))
    const lo = Math.min(...x[j]),
      hi = Math.max(...x[j])
    const shift = (mean(fields[j]) - center) / sd
    const outside = fields[j].filter((v) => v < lo || v > hi).length
    return {
      name: r.name,
      internal: r.gain,
      backed: r.backed,
      gain,
      repeats,
      reverse,
      missingShift,
      shift,
      outside,
      retained: r.backed && good && gain > 0 && repeats >= 488,
    }
  })
  const transferred = diagnostics.filter((r) => r.retained)
  const lost = diagnostics.filter((r) => r.backed && !r.retained)
  const negative = diagnostics.filter((r) => r.gain < 0).sort((a, b) => a.gain - b.gain)[0]
  const shift = diagnostics.slice().sort((a, b) => Math.abs(b.shift) - Math.abs(a.shift))[0]
  const limits = x.map((v) => [Math.min(...v), Math.max(...v)])
  const outside = actual.map((_, i) =>
    fields.some((v, j) => v[i] < limits[j][0] || v[i] > limits[j][1]),
  )
  const out = errors.filter((_, i) => outside[i]),
    inside = errors.filter((_, i) => !outside[i])
  const gap = mean(predictions) - mean(actual)
  const complete = [y.length / training.rows.length, n / test.rows.length]
  // Probe a failed training signal first. Fix the split at the training median.
  // Do not search the test data for the most favorable threshold.
  const suspect = lost.slice().sort((a, b) => b.internal - a.internal)[0] ?? negative
  function investigate(j: number) {
    const sorted = x[j].slice().sort((a, b) => a - b)
    const boundary =
      sorted[0] === 0 && sorted.at(-1) === 1 && sorted.every((v) => v === 0 || v === 1)
        ? 0.5
        : sorted[Math.floor((sorted.length - 1) / 2)]
    const groups = [true, false].map((low) => {
      const indices = fields[j].flatMap((v, i) => (v <= boundary === low ? [i] : []))
      if (indices.length < 10) return
      const bias = mean(indices.map((i) => predictions[i] - actual[i]))
      const gain = (100 * mean(indices.map((i) => omittedErrors[j][i] - errors[i]))) / nullMse
      return { n: indices.length, bias, gain }
    })
    const [lower, upper] = groups
    if (!lower || !upper) return
    return { name: factors[j].name, boundary, lower, upper }
  }
  const split = suspect ? investigate(diagnostics.indexOf(suspect)) : undefined
  const label = training.columns[columns[0]]
  const verdict = [
    good
      ? 'The frozen model beat the training mean in the second cohort.'
      : mse >= nullMse
        ? 'The frozen model failed to beat the training mean in the second cohort.'
        : 'The external improvement over the training mean was uncertain.',
    transferred.length
      ? 'Passed both sets of checks · ' + transferred.map((r) => r.name).join(', ') + '.'
      : lost.length
        ? ''
        : 'No individual predictor passed both sets of checks.',
    lost.length
      ? 'Training signals still unconfirmed · ' + lost.map((r) => r.name).join(', ') + '.'
      : '',
    negative
      ? 'Omitting ' +
        negative.name +
        ' reduced observed external error.' +
        (negative.reverse < 488
          ? ' This difference was uncertain.'
          : ' Confirm on fresh data before changing the model.')
      : '',
    split && split.lower.gain * split.upper.gain < 0
      ? 'The predictive contribution of ' +
        split.name +
        ' changed direction across the split at ' +
        fmt(split.boundary) +
        '. Check subgroup differences.'
      : '',
    Math.abs(shift.shift) >= 0.5
      ? 'The largest mean shift was ' + shift.name + ' (' + fmt(shift.shift) + ' training SD).'
      : '',
  ]
    .filter(Boolean)
    .join(' ')
  const notes = [
    verdict,
    metric +
      ' · training cross-validation ' +
      score(cv) +
      ' → external ' +
      score(mse) +
      '. Training mean on external rows ' +
      score(nullMse) +
      '. Lower is better. ' +
      y.length +
      '/' +
      training.rows.length +
      ' → ' +
      n +
      '/' +
      test.rows.length +
      ' complete rows.',
    'Training → external contribution (% of respective baseline squared error), paired validation wins, mean shift in training SD and rows outside training range.',
    ...diagnostics.map(
      (r) =>
        r.name +
        ' · ' +
        fmt(r.internal) +
        '% → ' +
        fmt(r.gain) +
        '%, ' +
        r.repeats +
        '/500, shift ' +
        fmt(r.shift) +
        ', outside ' +
        r.outside +
        '. ' +
        (r.retained
          ? 'Passed both checks.'
          : r.backed
            ? r.gain > 0
              ? 'Positive but unconfirmed.'
              : 'No external gain.'
            : 'Exploratory only.'),
    ),
    ...(split
      ? [
          'Follow-up on ' +
            split.name +
            ' · split at ' +
            fmt(split.boundary) +
            ' using training values. At or below (n=' +
            split.lower.n +
            ') vs above (n=' +
            split.upper.n +
            '), contributions were ' +
            fmt(split.lower.gain) +
            '% vs ' +
            fmt(split.upper.gain) +
            '% of overall external baseline error. Mean predicted minus observed was ' +
            fmt(split.lower.bias) +
            ' vs ' +
            fmt(split.upper.bias) +
            '. This descriptive split was triggered by observed performance.',
        ]
      : []),
    'Calibration · validation mean predicted ' +
      fmt(mean(predictions)) +
      ' vs observed ' +
      fmt(mean(actual)) +
      '. Training outcome mean ' +
      fmt(baseline) +
      '. Mean prediction error ' +
      fmt(gap) +
      ' accounts for ' +
      (mse > 0 ? fmt((100 * gap * gap) / mse) + '% of external squared error.' : 'no error.'),
    ...(diagnostics.some((d) => Math.abs(d.missingShift) >= 10)
      ? [
          'Missingness shifts of at least 10 percentage points · ' +
            diagnostics
              .filter((d) => Math.abs(d.missingShift) >= 10)
              .map((d) => d.name + ' ' + fmt(d.missingShift))
              .join(', ') +
            '. Check measurement availability.',
        ]
      : []),
    'Coverage · ' +
      out.length +
      ' rows outside any training range. ' +
      (out.length >= 10 && inside.length >= 10
        ? metric + ' outside ' + score(mean(out)) + ' vs inside ' + score(mean(inside)) + '.'
        : 'Too few rows for a comparison by range.') +
      (Math.abs(complete[1] - complete[0]) >= 0.1
        ? ' Complete-row coverage changed by at least 10 percentage points. Check selection bias.'
        : ''),
    'The ' +
      (binary
        ? 'logistic (event ' +
          training.rows.find((r) =>
            ['1', 'yes', 'true', 'case'].includes(normalized(r[columns[0]])),
          )![columns[0]] +
          ')'
        : 'linear') +
      ' model and each omission model were fit on the training cohort alone. Positive bars favor keeping a factor. Contributions divide the increase in mean squared error by the training-mean forecast error on that cohort. Baseline beaten in ' +
      wins +
      '/500 paired validation resamples.',
    'Confirmation requires passing the training checks (five folds, Holm correction, influence and resampling), then lower external error for the full model versus both the baseline and the reduced model in aggregate and in at least 488 of 500 paired resamples with predictions fixed.',
    ...(suspect
      ? [
          'Next check · compare how and when ' +
            suspect.name +
            ' was measured in each cohort before dropping it. Verify any revised model on untouched data.',
        ]
      : []),
    'Exploratory diagnostics cannot establish the cause of a performance change. Verify units, coding, timing, cohort independence and missing data. No model was updated on validation outcomes.',
  ]
  const result = snapshot(
    'External predictors of ' + label,
    'Error increase when omitted · % of each baseline MSE',
    diagnostics.map((r) => ({ label: r.name, value: r.gain })),
    notes,
    false,
  )
  result.chart.training = diagnostics.map((r) => r.internal)
  return {
    figure: undefined,
    report: {
      diagnostics,
      split,
      n,
      mse,
      nullMse,
      wins,
      gap,
      complete,
      external: mean(actual),
      outside: out.length,
      insideError: inside.length >= 10 ? mean(inside) : null,
      outsideError: out.length >= 10 ? mean(out) : null,
    },
    snapshot: result,
  }
}
