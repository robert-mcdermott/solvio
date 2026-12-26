import type { StoragePlan } from './storageSummary'
import { formatOf } from './storedQuestions.ts'

type Fit = { degree: 1 | 2; coefficients: number[]; rmse: number; diagnostics: string; r: string }
export type StoredPipeline = {
  source: string
  program: string
  pairs: string
  outcome: string
  predictor: string
  used: number
  missing: number
  minimum: number
  maximum: number
  center: number
  scale: number
  signal: number
  fits: Fit[]
  selected: 1 | 2
  lower_x: number
  upper_x: number
  change: number
  se: number
  points: [number, number, number, number][]
}

// A direction must be stated. A symmetric "association between A and B"
// does not establish which variable to predict.
export function pipelineRequest(name: string, size: number, goal: string): StoragePlan | undefined {
  const format = formatOf(name)
  if (
    !format ||
    format === 'xlsx' ||
    goal.length > 1500 ||
    /\b(?:skip|except|exclude|not|never|avoid|no sharing|don['’]t|browser|remote|slurm|docker|weighted|paired|repeated|longitudinal|survival|logistic|adjust\w*|stratify|control for|among|where|if|filter|subset|only|sensitive|private|confidential|without (?!downloading))\b/i.test(
      goal,
    )
  )
    return
  // Keep ordinary small-table verification on its project workflow. Only
  // escalate a small delimited table for an explicit storage or curve request.
  const explicit =
    /\b(?:from storage|on the server|without downloading|no download|(?:R and Python|Python and R) (?:pipeline|to)|nonlinear(?:ity)?|curvature)\b/i.test(
      goal,
    )
  if (!explicit && size <= 16 * 1024 ** 2 && !['hdf5', 'parquet'].includes(format)) return
  const body = goal
    .replace(/^(?:(?:can|could|would) you )?(?:please )?/i, '')
    .replace(
      /^(?:run (?:an? )?(?:R and Python|Python and R) pipeline (?:on|using) this table[:,]? |use (?:R and Python|Python and R) to )/i,
      '',
    )
    .replace(/^(?:using|in|from) this table[,.:]? /i, '')
    .replace(/[?.!]+$/, '')
    .replace(/ (?:in|using|from|on) this table$/i, '')
    .replace(
      /[.,]? (?:and |then )?(?:write|generate|create|include) (?:a )?(?:reproducible )?report$/i,
      '',
    )
    .replace(/[?.,]? (?:and |then )?(?:check|test|look) for (?:nonlinearity|curvature)$/i, '')
    .replace(
      /[.,]? (?:and |then )?(?:verify |run |check )?(?:in|using|with) (?:R and Python|Python and R)$/i,
      '',
    )
    .replace(/ (?:from storage|on the server|without downloading(?: it)?|no download)$/i, '')
    .replace(/ (?:in|using|from|on) this table$/i, '')
    .replace(/^(?:from storage|on the server),? /i, '')
  const predict = /^(?:how (?:well )?)?does (.+?) predict (.+)$/i.exec(body)
  const match = predict
    ? [body, predict[2], predict[1]]
    : (/^(?:model|predict|plot|fit) (.+?) (?:as a function of|against|on|from|versus|vs\.?|using) (.+)$/i.exec(
        body,
      ) ??
      /^(?:how )?does (.+?) (?:change|vary) with (.+)$/i.exec(body) ??
      /^(?:investigate |explore |check |show me )?(?:whether |how )?(.+?) (?:changes|varies) with (.+)$/i.exec(
        body,
      ))
  if (!match) return
  const [y, x] = match.slice(1).map((s) => s.trim().replace(/^["'`]|["'`]$/g, ''))
  if (
    y === x ||
    ![y, x].every(
      (s) =>
        /^[\p{L}\p{N}_ .()+%:/-]{1,100}$/u.test(s) &&
        !/\b(?:this table|and|or|by|with|report|pipeline|overall|quadratic|linear|nonlinear|spline|predict|model|fitted|using|in this)\b/i.test(
          s,
        ),
    )
  )
    return
  return { format, field: y, predictors: [x], method: 'pipeline' }
}

export const fmt = (x: number) => String(+x.toPrecision(5))
export const label = (d: number) => (d === 2 ? 'Quadratic' : 'Linear')
export function explainPipeline(p: StoredPipeline) {
  const { outcome: y, predictor: x, selected, used, missing, fits, change, se } = p
  const lo = change - 1.96 * se,
    hi = change + 1.96 * se
  const gain = fits.length === 2 ? 100 * (1 - fits[1].rmse / fits[0].rmse) : 0
  const [a, b, c] = fits[selected - 1].coefficients
  const z = c ? -b / (2 * c) : NaN
  const turn = p.center + p.scale * z
  const shape =
    turn > p.minimum && turn < p.maximum
      ? ' The fitted curve has a ' +
        (c > 0 ? 'minimum' : 'maximum') +
        ' of ' +
        fmt(a + b * z + c * z * z) +
        ' near ' +
        x +
        ' = ' +
        fmt(turn) +
        '. The quartile contrast alone misses this reversal in the fitted curve.'
      : ''
  return [
    label(selected) +
      ' fit for ' +
      y +
      ' by ' +
      x +
      ' · ' +
      used.toLocaleString('en-US') +
      ' complete pairs · ' +
      missing.toLocaleString('en-US') +
      ' excluded',
    'Predicted ' +
      y +
      ' changed by ' +
      fmt(change) +
      ' as ' +
      x +
      ' went from ' +
      fmt(p.lower_x) +
      ' to ' +
      fmt(p.upper_x) +
      ' (25th to 75th percentile). Approximate 95% HC3 interval ' +
      fmt(lo) +
      ' to ' +
      fmt(hi) +
      '.' +
      (lo <= 0 && hi >= 0 ? ' This interval includes zero.' : '') +
      shape,
    'Python assembled complete pairs. R fitted a line and returned residuals and leverage. Python verified both for every row.',
    'Curvature screen ' +
      fmt(p.signal) +
      ' · ' +
      (fits.length === 1
        ? 'Below 0.05, so the pipeline stopped after the linear fit. This does not establish linearity.'
        : 'At least 0.05, so R fitted a quadratic. Leave-one-out error ' +
          (gain < 0 ? 'increased' : 'decreased') +
          ' by ' +
          fmt(Math.abs(gain)) +
          '%. ' +
          (selected === 2
            ? 'The reduction met the 5% threshold.'
            : 'The linear model was retained.')),
    fits.map((f) => label(f.degree) + ' RMSE ' + fmt(f.rmse)).join(' · '),
    'Exploratory, unadjusted association. Assumes independent rows. Intervals omit model-selection uncertainty. Missing observations can bias the result. Check performance on independent data.',
  ]
}
