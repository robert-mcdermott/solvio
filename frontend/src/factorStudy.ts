import { validateFactors, type ValidationTrace } from './factorValidation.ts'
import type { Dataset } from './dataset.ts'
import { isMissing, profile, sum } from './descriptive.ts'
import { independentRisk } from './studyAnalysis.ts'
import { eventFor, regressionFields } from './regressionPlan.ts'
import { fitPrediction, validationFolds } from './modelRefinement.ts'
import { linearModel } from './linearModel.ts'
import { logisticModel } from './logisticModel.ts'
import { checkFit } from './checkFit.ts'
import { coefficientTest, correct } from './patternChecks.ts'
import { snapshot, isSample } from './resultSummary.ts'

export type FactorPlan = {
  outcome: number
  predictors: number[]
  automatic: boolean
  external?: string
  transport?: string
  previous?: number[]
}

type Request = { outcome: string; factors?: string[] }
const norm = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .replace(/[._ -]+/g, ' ')
const maxTerms = 7

// Outcome-first questions are distinct from asking about a nominated exposure.
// Consume only known suffixes. Unmatched restrictions cannot become column names.
export function factorRequest(goal: string): Request | undefined {
  const q = goal
    .trim()
    .replace(/\s+/g, ' ')
    .replace(/^(?:(?:please|can you|could you) )?/i, '')
    .replace(
      /^(?:(?:inspect|explore|look at|take a look at|analy[sz]e|using|use|given) )?(?:this (?:table|file|data|dataset|csv)|my (?:data|csv|dataset|table))[,.:]?\s+(?:and |to )?/i,
      '',
    )
    .replace(
      /\s+(?:in|from|using|on|for|based on) (?:this (?:table|file|data|dataset|csv)|my (?:data|csv|dataset|table)|the (?:data|dataset|table))\b/gi,
      '',
    )
    .replace(/[.?!]+$/, '')
  const match = q.match(
    /^(?:(?:what|which) (?:(?:other|baseline) )?(?:variables|factors|measurements|features|predictors|columns) (?:best |might |could )?(?:help )?(?:predict|explain|matter for|are predictive of|are most predictive of)|what (?:best )?(?:predicts|explains|drives|helps predict|might explain|could explain)|(?:investigate|explore|identify|find) (?:the )?(?:possible |main |competing )?(?:predictors|explanations|factors) (?:of|for)|(?:investigate|explore|find out|figure out|see|determine|tell me) what (?:predicts|explains|drives)) (.+)$/i,
  )
  if (
    !match ||
    /\b(?:baseline (?:variables|factors|predictors)|adjust\w*|subgroup\w*|caus\w*|confound\w*|logistic|linear regression|nonlinear|interaction\w*|imput\w*|time to|repeated|longitudinal|external|independent cohort|prospective|validation cohort|from storage|server|no download|train on|stratif\w*)\b/i.test(
      q,
    )
  )
    return
  const parts = match[1].split(
    /[?;!]\s*|\.\s+|,?\s+and (?=compare |check |include |investigate |show |test |give |explain |make |tell )/i,
  )
  if (
    parts
      .slice(1)
      .some(
        (s) =>
          !/^(?:(?:compare|check|investigate|explore|test|consider|evaluate) (?:the )?(?:alternative|competing|different|possible|other)?\s*(?:explanations|predictors|models|robustness|missing data|all factors)|(?:show|tell|explain|check)(?: me)? (?:which (?:ones|findings|results|predictors) (?:hold up|matter)|what (?:holds up|matters|changes))|(?:include|make|give me|create|show|provide|prepare) (?:a |an )?(?:plot|chart|figure|reproducible report|report)(?: and (?:a )?(?:report|plot|chart|figure))?)$/i.test(
            s.trim(),
          ),
      )
  )
    return
  const split = parts[0].split(/\s+(?:using|with|based on)\s+/i)
  if (split.length > 2 || !split[0] || /[,<>@]/.test(split[0])) return
  const factors = split[1]?.split(/\s*(?:,\s*(?:and\s+)?|\band\b|\+)\s*/i)
  return { outcome: split[0].trim(), factors }
}

type Column = ReturnType<typeof profile>[number]
function eligible(c: Column) {
  const name = norm(c.name)
  return (
    c.name.length <= 40 &&
    !/[\p{Cc}\p{Cf}]/u.test(c.name) &&
    !/\b(?:id|pid|uid|key|identifier|site|institution|hospital|cluster|code|zip|record|row|index|date|year|month|day|timestamp|time|visit|household|family|subject|patient|participant|email|phone|name|dob|mrn|sequence|serial|barcode|location|address|batch)\b/i.test(
      name,
    ) &&
    !/(?:Id|ID)$/.test(c.name) &&
    !c.leadingZero &&
    (c.distinct === 2 ? eventFor(c).event !== undefined : !c.invalid && c.distinct >= 5)
  )
}
function candidate(c: Column, y: Column, table: Dataset) {
  const name = norm(c.name)
  return (
    c.index !== y.index &&
    eligible(c) &&
    !/^unnamed[: ]*\d+$/.test(name) &&
    !/^(?:patient|participant|subject|sample|person|record|donor|animal)(?:id|number|key|code)$/i.test(
      name,
    ) &&
    !(
      /^(?:x|n|no|number|order)$/.test(name) &&
      table.rows.every((row, i) => Number(row[c.index]) === i + Number(table.rows[0][c.index]))
    ) &&
    !/\b(?:post\w*|follow ?up|future|predicted|prediction|residual|fitted|after|delta|change|outcome|status|response|survival|duration|death|discharge|event|endpoint|target|label|result|diagnosis|censor\w*)\b/i.test(
      name,
    ) &&
    !(' ' + name + ' ').includes(' ' + norm(y.name) + ' ')
  )
}
function named(cols: Column[], label: string) {
  const matches = cols.filter((c) => norm(c.name) === norm(label))
  if (matches.length !== 1)
    throw Error(
      'Use one exact, unambiguous column name for “' +
        label +
        '”. Check the headers and requested restrictions.',
    )
  return matches[0].index
}
export function factorPlan(table: Dataset, request: Request): FactorPlan {
  const cols = profile(table, 'common')
  const outcome = named(cols, request.outcome)
  const possible = regressionFields(cols).filter((c) => candidate(c, cols[outcome], table))
  const predictors = request.factors
    ? request.factors.map((name) => named(cols, name))
    : possible.map((c) => c.index)
  if (predictors.length < 2 || predictors.length > maxTerms)
    throw Error(
      'Found ' +
        predictors.length +
        ' candidate factors. Name two to seven numeric or binary factors after “using”. Eligible fields include ' +
        (possible
          .slice(0, 10)
          .map((c) => c.name)
          .join(', ') || 'none') +
        '.',
    )
  return { outcome, predictors, automatic: !request.factors }
}

export type FactorEdit = { action: 'add' | 'remove'; name: string }
export function reviseFactors(table: Dataset, plan: FactorPlan, edit: FactorEdit): FactorPlan {
  const j = named(profile(table, 'common'), edit.name)
  const previous = plan.predictors
  if (edit.action === 'remove' ? !previous.includes(j) : previous.includes(j))
    throw Error(
      'That factor is already ' +
        (edit.action === 'remove' ? 'absent from' : 'in') +
        ' this model.',
    )
  const predictors = edit.action === 'remove' ? previous.filter((k) => k !== j) : [...previous, j]
  if (predictors.length < 2 || predictors.length > maxTerms)
    throw Error('Keep two to seven factors for a joint comparison.')
  return { outcome: plan.outcome, predictors, previous, automatic: false }
}

const fmt = (x: number) => String(+x.toPrecision(4))
const average = (x: number[]) => sum(x) / x.length
const interval = (t: { estimate: number; lower: number; upper: number }) =>
  fmt(t.estimate) + ' [' + fmt(t.lower) + ', ' + fmt(t.upper) + ']'
function fit(y: number[], x: number[][], binary: boolean) {
  const model = binary ? logisticModel(y, x, true) : linearModel(y, x)
  checkFit(y, x, model.terms, model)
  return model
}

// All specifications get exactly the same training/test split. Keep the null
// intercept inside each training set, including for prevalence prediction.
function evaluate(values: number[][], binary: boolean) {
  const folds = validationFolds(values[0].length)
  const splits = Array.from({ length: 5 }, (_, k) => {
    const train = values.map((col) => col.filter((_, i) => folds[i] !== k))
    const test = values.map((col) => col.filter((_, i) => folds[i] === k))
    const base = average(train[0])
    return { train, test, base }
  })
  function score(keys: number[]) {
    const cols = (v: number[][]) => [v[0], ...keys.map((j) => v[j])]
    const errors = splits.map(({ train, test, base }) => {
      const [observed, ...fields] = cols(test)
      const predictions = keys.length
        ? fitPrediction(cols(train), [], binary).predictions(fields)
        : observed.map(() => base)
      return observed.map((v, i) => (v - predictions[i]) ** 2)
    })
    const paired = errors.flat()
    const mse = average(paired)
    const losses = errors.map(average)
    if (!Number.isFinite(mse) || mse > 1e100)
      throw Error('Check extreme measurement scales before comparing prediction errors.')
    return { mse, losses, paired }
  }
  return score
}

// Resample the same paired test rows for every comparison. This assesses
// dependence on test composition only. The fitted models are held fixed.
function positiveResamples(reduced: number[], full: number[]) {
  const delta = reduced.map((v, i) => v - full[i])
  let seed = 871,
    positive = 0
  for (let b = 0; b < 500; b++) {
    let change = 0
    for (let i = 0; i < delta.length; i++) {
      seed = (seed * 16807) % 2147483647
      change += delta[seed % delta.length]
    }
    if (change > 0) positive++
  }
  return positive
}

export function factorStudy(table: Dataset, p: FactorPlan, validation?: Dataset, test?: Dataset, observeLoss?: (trace: ValidationTrace) => void) {
  if (
    p.transport !== test?.sha256 ||
    (test &&
      (!validation ||
        !p.transport ||
        p.transport === p.external ||
        p.transport === table.sha256 ||
        isSample(test))) ||
    p.external !== validation?.sha256 ||
    (validation &&
      (!p.external || p.external === table.sha256 || isSample(table) || isSample(validation)))
  )
    throw Error('Provide the original, distinct training and validation files.')
  const cols = profile(table, 'common')
  const risk = independentRisk(table, cols)
  if (risk) throw Error(risk)
  if (table.rows.length > 5000)
    throw Error('This in-browser model comparison supports up to 5,000 independent rows.')
  const fields = regressionFields(cols)
  const target = cols[p.outcome]
  if (!target || !fields.includes(target) || !eligible(target))
    throw Error(
      'Choose a continuous outcome or a binary endpoint coded 0/1, no/yes, false/true or control/case. Check the study design.',
    )
  const binary = target.distinct === 2
  const predictors = Array.from(new Set([...p.predictors, ...(p.previous ?? [])]))
  const selected = [target, ...predictors.map((j) => cols[j])]
  if (
    p.predictors.length < 2 ||
    p.predictors.length > maxTerms ||
    new Set(p.predictors).size !== p.predictors.length ||
    selected.slice(1).some((c) => !c || !fields.includes(c) || !candidate(c, target, table))
  )
    throw Error(
      'Use distinct eligible numeric or binary factors. Check for identifiers, endpoint-derived fields, grouped observations and unsupported categories.',
    )
  if (
    p.previous &&
    (p.automatic ||
      p.previous.length < 2 ||
      p.previous.length > maxTerms ||
      new Set(p.previous).size !== p.previous.length ||
      2 * predictors.length - p.previous.length - p.predictors.length !== 1)
  )
    throw Error('Revise one factor at a time.')
  const rows = table.rows.filter((r) => selected.every((c) => !isMissing(r[c.index], 'common')))
  const flags = selected.map((c) => (c.distinct === 2 ? c.examples[eventFor(c).event!] : null))
  const values = selected.map((c, j) =>
    rows.map((r) => (flags[j] === null ? Number(r[c.index]) : Number(r[c.index] === flags[j]))),
  )
  const y = values[0],
    n = y.length
  if (
    n < Math.max(30, 5 * (predictors.length + 1)) ||
    (binary && Math.min(sum(y), n - sum(y)) < 5 * predictors.length)
  )
    throw Error(
      'Insufficient complete rows or too few events for this comparison. Check missingness or name fewer predictors.',
    )
  const positions = (keys: number[]) => keys.map((j) => predictors.indexOf(j) + 1)
  const active = positions(p.predictors)
  const x = active.map((k) => values[k])
  const full = fit(y, x, binary)
  const terms = full.terms.map(coefficientTest)
  correct(terms)
  const score = evaluate(values, binary)
  const base = score([]),
    joint = score(active)
  if (!(base.mse > 0)) throw Error('The outcome lacks variation.')
  const unit = binary ? 1 : 0
  const influential = full.cooks.indexOf(Math.max(...full.cooks))
  const omit = (v: number[]) => v.filter((_, i) => i !== influential)
  let sensitivity
  try {
    sensitivity = fit(omit(y), x.map(omit), binary).terms
  } catch {
    sensitivity = undefined
  }
  const factors = active.map((k, i) => {
    const name = selected[k].name
    const adjusted = full.terms[i],
      crude = fit(y, [values[k]], binary).terms[0]
    const deletion = sensitivity?.[i]
    const reduced = score(active.filter((j) => j !== k))
    const wins = reduced.losses.filter((v, j) => v > joint.losses[j]).length
    const gain = (100 * (reduced.mse - joint.mse)) / base.mse
    const direction = Math.sign(adjusted.estimate - unit)
    const changed = direction * Math.sign(crude.estimate - unit) < 0
    const stable =
      direction !== 0 &&
      deletion &&
      (deletion.lower > unit ? 1 : deletion.upper < unit ? -1 : 0) === direction
    const positive = positiveResamples(reduced.paired, joint.paired)
    const backed =
      positive >= 488 &&
      terms[i].holm < 0.05 &&
      stable &&
      gain > 0 &&
      wins >= 4 &&
      joint.mse < base.mse
    return {
      name,
      crude: crude.estimate,
      adjusted: adjusted.estimate,
      lower: adjusted.lower,
      upper: adjusted.upper,
      holm: terms[i].holm,
      vif: adjusted.vif,
      deletion: deletion?.estimate,
      gain,
      wins,
      positive,
      changed,
      backed: !!backed,
    }
  })
  if (validation) {
    const external = validateFactors(
      table,
      validation,
      [p.outcome, ...p.predictors],
      [y, ...x],
      binary,
      factors,
      joint.mse,
      positiveResamples,
      test,
      observeLoss,
    )
    return { ...external, report: { ...external.report, factors, nTraining: n, cv: joint.mse } }
  }
  // For a reversal, fit each reduced model on exactly the same participants.
  // Report the dependencies without choosing a preferred adjustment set.
  const reversals = factors.filter((r) => r.changed)
  const probes = reversals.length
    ? active.map((_, i) => {
        try {
          return fit(
            y,
            x.filter((_, j) => j !== i),
            binary,
          ).terms
        } catch {
          return undefined
        }
      })
    : []
  const dependencies = reversals.map((r) => {
    const j = factors.indexOf(r)
    const restored = factors
      .filter((_, i) => {
        const t = probes[i]?.[j > i ? j - 1 : j]
        return i !== j && t && (t.estimate - unit) * (r.crude - unit) > 0
      })
      .map((c) => c.name)
    return { name: r.name, restored }
  })
  const prior = p.previous ? score(positions(p.previous)) : undefined
  const repeated =
    prior &&
    (prior.mse > joint.mse
      ? positiveResamples(prior.paired, joint.paired)
      : positiveResamples(joint.paired, prior.paired))
  const summary = (v: ReturnType<typeof score>) => ({ mse: v.mse, losses: v.losses })
  const metric = binary ? 'Brier score' : 'RMSE'
  const error = (v: number) => fmt(binary ? v : Math.sqrt(v))
  const supported = factors.filter((r) => r.backed).map((r) => r.name)
  const example = dependencies.find((d) => d.restored.length)
  const explanation = example
    ? 'For ' +
      example.name +
      ', leaving out ' +
      example.restored[0] +
      ' restored the crude direction.'
    : ''
  const changedField =
    p.previous && predictors.find((j) => !p.predictors.includes(j) || !p.previous!.includes(j))
  const conclusion = [
    joint.mse >= base.mse
      ? 'The joint model did not beat the training mean on held-out rows.'
      : supported.length
        ? supported.join(', ') +
          (supported.length === 1
            ? ' was the only factor to pass all checks.'
            : ' passed all checks.')
        : 'The model beat the training mean, but no single factor passed all checks.',
    reversals.length
      ? 'Adjustment reversed the point estimate for ' +
        reversals.map((r) => r.name).join(', ') +
        '. ' +
        explanation
      : '',
    !sensitivity ? 'The influence refit failed. Treat all findings as uncertain.' : '',
    n < table.rows.length * 0.8
      ? 'More than one fifth of rows were excluded. Check selection bias.'
      : '',
    factors.some((r) => r.vif >= 5)
      ? 'Predictors overlap strongly. Individual estimates may be unstable.'
      : '',
  ]
    .filter(Boolean)
    .join(' ')
  const comparison = prior
    ? (changedField === undefined
        ? ''
        : (p.predictors.includes(changedField) ? 'Added ' : 'Removed ') +
          cols[changedField].name +
          '. ') +
      'Previous → revised ' +
      metric +
      ' on the same ' +
      n +
      ' complete rows · ' +
      error(prior.mse) +
      ' → ' +
      error(joint.mse) +
      (error(prior.mse) === error(joint.mse)
        ? '. No change at this precision. '
        : joint.mse < prior.mse
          ? '. Prediction error fell. '
          : '. Prediction error rose. ') +
      (error(prior.mse) === error(joint.mse)
        ? ''
        : 'The same direction appeared in ' +
          repeated +
          '/500 paired resamples. ' +
          (repeated! < 488 ? 'Treat this difference as uncertain. ' : ''))
    : ''
  const label = target.name
  const notes = [
    comparison + conclusion,
    'Held-out ' +
      metric +
      ' · training mean ' +
      error(base.mse) +
      ' → joint model ' +
      error(joint.mse) +
      '. ' +
      n +
      ' of ' +
      table.rows.length +
      ' rows complete. ' +
      (binary ? sum(y) + ' events. ' : '') +
      'Lower error is better. These checks are exploratory.',
    (p.automatic
      ? 'Inspected ' + cols.length + ' columns and included all eligible fields'
      : 'Used the requested set') +
      '. ' +
      (p.automatic && cols.length > selected.length
        ? cols.length -
          selected.length +
          ' other fields were excluded by the header and data checks. '
        : '') +
      (binary ? 'Logistic regression · odds ratios' : 'Linear regression · slopes') +
      '. Crude → adjusted [95% CI], Holm p, estimate omitting the most influential row, folds helped.',
    ...factors.map(
      (r) =>
        r.name +
        ' · ' +
        fmt(r.crude) +
        ' → ' +
        interval({ estimate: r.adjusted, ...r }) +
        ', p ' +
        fmt(r.holm) +
        ', omit ' +
        (r.deletion == null ? 'unavailable' : fmt(r.deletion)) +
        ', ' +
        r.wins +
        '/5 folds, ' +
        r.positive +
        '/500 resamples' +
        (r.changed ? ' · reversed' : '') +
        (r.backed
          ? ' · held up'
          : r.gain <= 0
            ? ' · no predictive gain'
            : r.wins < 4
              ? ' · inconsistent across folds'
              : r.positive < 488
                ? ' · sensitive to test rows'
                : r.holm >= 0.05
                  ? ' · uncertain after multiple testing'
                  : joint.mse >= base.mse
                    ? ' · no joint improvement'
                    : ' · sensitive to row deletion') +
        '.',
    ),
    ...(dependencies.length
      ? [
          'Reversal check · factors whose individual removal restored each crude direction. ' +
            dependencies
              .map((d) => d.name + ' → ' + (d.restored.join(', ') || 'none found'))
              .join('. ') +
            '. ' +
            (probes.some((v) => !v) ? 'Some refits were unavailable. ' : '') +
            'Sign changes can reflect sampling variation.',
        ]
      : []),
    'Fields · missing counts before exclusions' +
      (flags.some(Boolean) ? ' and binary event levels' : '') +
      '. ' +
      selected
        .map((c, j) => c.name + ' ' + c.missing + (flags[j] ? ' (event ' + flags[j] + ')' : ''))
        .join(', ') +
      '.',
    'The chart shows the change in held-out mean squared error after removing each factor, as a percentage of the mean-only model error. Positive values favor keeping that factor. All models use identical complete rows and five deterministic folds.',
    'To pass, the model must beat the training mean. Keeping a factor must reduce error overall, in at least four folds and in at least 488 of 500 paired resamples of held-out rows. We also require Holm p < 0.05 across adjusted terms and a same-direction interval excluding the null after dropping the row with the largest Cook’s distance. Intervals are nominal. Resampling holds predictions fixed and checks test composition. It cannot establish independent replication.',
    'Confirm independent rows, pre-outcome timing, units and potential leakage. Missing rows can bias estimates. No causal conclusion follows.',
  ]
  return {
    figure: undefined,
    report: {
      factors,
      n,
      base: summary(base),
      joint: summary(joint),
      prior: prior && { ...summary(prior), repeated },
      binary,
      dependencies,
    },
    snapshot: snapshot(
      'Factors predicting ' + label,
      'Extra prediction error when omitted · % of baseline error',
      factors.map((r) => ({ label: r.name, value: r.gain })),
      notes,
      isSample(table),
    ),
  }
}
