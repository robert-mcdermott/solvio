import { fitProgram, fitPayload, type Recipe } from '../browser-python/fit-program.mjs'
import { index, localPlan, schema, type Field, type Plan } from './dataPlans.ts'
import { correlate } from './correlation.ts'
import type { Dataset } from './dataset'
import type { Runtime } from './browserBootstrap'
import { hash } from './visits.ts'

export type FitPlan = Recipe & Pick<Plan, 'x' | 'missing'> & { y: string }
export const methods = { ols: 'Ordinary least squares', theil_sen: 'Theil–Sen' }
export const wantsFit = (s: string) =>
  /\b(linear regression|regression line|simple regression|fit (?:a |the )?(?:(?:straight|robust|regression) )?(?:line|trend)|trendline|theil[ –-]sen|least squares|ols|robust fit)\b/i.test(
    s,
  )

export function fitPlan(raw: unknown, fields: Field[]): FitPlan {
  const invalid = () => Error('Choose two different numeric columns and valid fit settings.')
  if (!raw || typeof raw !== 'object' || Object.keys(raw).length !== 6) throw invalid()
  const { operation, x, y, missing, xScale, yScale } = raw as FitPlan
  if (
    !['blank', 'common'].includes(missing) ||
    x === y ||
    ![x, y].every((k) => fields.some((f) => f.id === k && f.kind === 'number'))
  )
    throw invalid()
  fitProgram({ operation, xScale, yScale })
  return { operation, x, y, missing, xScale, yScale }
}

// Recognize explicit scale requests only. Keep column labels out of regular expressions.
function axisScale(
  question: string,
  axis: 'x' | 'y',
  field: Field | undefined,
  fallback: Recipe['xScale'],
) {
  const label = field?.label.replace(/\s*\([^()]+\)\s*$/, '')
  const words = (s: string) =>
    s
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, ' ')
      .trim()
  const text = ' ' + words(question) + ' '
  const names = [axis, ...(label ? [words(label)] : [])].filter(Boolean)
  for (const scale of ['linear', 'log10'] as const) {
    if (
      names.some(
        (name) =>
          text.includes(' ' + scale + ' ' + name + ' ') ||
          text.includes(' ' + name + ' ' + scale + ' ') ||
          text.includes(' ' + name + ' to ' + scale + ' '),
      ) ||
      text.includes('both axes ' + scale + ' ') ||
      text.includes(' ' + scale + ' both axes ')
    )
      return scale
  }
  return fallback
}

export function suggestFit(
  question: string,
  fields: Field[],
  previous?: Plan,
  fit?: FitPlan,
): FitPlan {
  const { plan } = localPlan(
    'scatter ' + question.replace(/\bregression\b/gi, '').replace(/\bon\b/i, 'against'),
    fields,
    previous,
  )
  const prior = previous?.operation === 'scatter' ? previous : undefined
  const eligible = fields.filter(
    (f) => f.kind === 'number' && !/^(id|visit|row|index)$/i.test(f.label),
  )
  const defaults = !plan.x && !plan.y && (!question || eligible.length === 2)
  const x = plan.x || prior?.x || (defaults && eligible[0]?.id) || '',
    y = plan.y || prior?.y || (defaults && eligible[1]?.id) || ''
  const same = fit && x === fit.x && y === fit.y
  return {
    x,
    y,
    missing: previous || /\bblanks? only\b/i.test(question) ? plan.missing : 'common',
    operation: /robust|theil/i.test(question)
      ? 'theil_sen'
      : /ols|least squares/i.test(question)
        ? 'ols'
        : (fit?.operation ?? 'ols'),
    xScale: axisScale(
      question,
      'x',
      fields.find((f) => f.id === x),
      same ? fit.xScale : 'linear',
    ),
    yScale: axisScale(
      question,
      'y',
      fields.find((f) => f.id === y),
      same ? fit.yScale : 'linear',
    ),
  }
}

export function prepareFit(table: Dataset, settings: FitPlan) {
  const plan = fitPlan(settings, schema(table))
  const { x, y, missing, operation, xScale, yScale } = plan
  const { points, excluded } = correlate(table, index(x), index(y), missing, '', '')
  const limit = operation === 'ols' ? 2000 : 300
  if (points.length < 3 || points.length > limit)
    throw Error('This fit requires 3 to ' + limit + ' complete pairs. Found ' + points.length + '.')
  const rows = points.map((p) => {
    if ((xScale === 'log10' && p.x <= 0) || (yScale === 'log10' && p.y <= 0))
      throw Error('Log10 needs positive values. Check data row ' + p.row + '.')
    return [p.x, p.y]
  })
  const scaledX = points.map((p) => (xScale === 'linear' ? p.x : Math.log10(p.x)))
  if (scaledX.every((v) => v === scaledX[0]))
    throw Error('X must vary on the selected scale among complete pairs.')
  const recipe = { operation, xScale, yScale }
  const source = fitProgram(recipe)
  const input = fitPayload(operation, rows)
  return { plan, recipe, source, input, points, excluded }
}
type Review = ReturnType<typeof prepareFit>
type Output = {
  slope: number
  intercept: number
  rmse: number
  x: number[]
  y: number[]
  fitted: number[]
  residuals: number[]
}
export function checkOutput(review: Review, output: Output) {
  const { points, plan } = review
  const { slope, intercept, rmse, x, y, fitted, residuals } = output
  const fail = () => Error('Could not verify this fit. Check the scales and numeric range.')
  if (
    ![slope, intercept, rmse].every(Number.isFinite) ||
    rmse < 0 ||
    ![x, y, fitted, residuals].every(
      (a) => Array.isArray(a) && a.length === points.length && a.every(Number.isFinite),
    )
  )
    throw fail()
  const close = (a: number, b: number, scale = Math.max(Math.abs(a), Math.abs(b))) =>
    Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) <= scale * 1e-10
  const transform = (a: number, scale: string) => (scale === 'linear' ? a : Math.log10(a))
  const magnitude = Math.max(...y.map(Math.abs), ...fitted.map(Math.abs))
  const diagnostics = points.map((p, i) => {
    const product = slope * x[i]
    if (
      !close(x[i], transform(p.x, plan.xScale)) ||
      !close(y[i], transform(p.y, plan.yScale)) ||
      !close(
        fitted[i],
        intercept + product,
        Math.max(Math.abs(intercept), Math.abs(product), magnitude),
      ) ||
      !close(residuals[i], y[i] - fitted[i], Math.max(magnitude, Math.abs(residuals[i])))
    )
      throw fail()
    return { row: p.row, x: x[i], y: y[i], fitted: fitted[i], residual: residuals[i] }
  })
  if (!close(Math.hypot(...residuals) / Math.sqrt(points.length), rmse)) throw fail()
  return { slope, intercept, rmse, diagnostics }
}

export async function runFit(
  review: Review,
  runtime: Runtime,
  signal: AbortSignal,
  create = (url: string) => new Worker(url, { type: 'module', credentials: 'omit' }),
) {
  const { source, input, recipe } = review
  if (
    !/^[a-f0-9]{64}$/.test(runtime.digest) ||
    fitProgram(recipe) !== source ||
    input !==
      fitPayload(
        recipe.operation,
        review.points.map(({ x, y }) => [x, y]),
      )
  )
    throw Error('Review this fit again.')
  const [programHash, inputHash] = await Promise.all([hash(source), hash(input)])
  signal.throwIfAborted()
  const worker = create('/assets/python-' + runtime.digest + '/fit-worker.mjs')
  let timer: ReturnType<typeof setTimeout> | undefined
  let cancel: () => void
  try {
    const output = await new Promise<Output>((resolve, reject) => {
      const fail = () =>
        reject(Error('Browser Python failed. Check the numeric range and runtime files.'))
      cancel = () => reject(signal.reason)
      signal.addEventListener('abort', cancel, { once: true })
      timer = setTimeout(() => reject(Error('Browser Python timed out.')), 30000)
      worker.onerror = worker.onmessageerror = fail
      let ready = false
      worker.onmessage = ({ data }) => {
        if (signal.aborted || !data || data.failed) return fail()
        if (!ready) {
          if (
            data.source !== source ||
            data.python !== runtime.python ||
            data.version !== runtime.version
          )
            return fail()
          ready = true
          worker.postMessage(JSON.parse(input))
        } else {
          try {
            resolve(JSON.parse(data.output))
          } catch {
            fail()
          }
        }
      }
      worker.postMessage(recipe)
    })
    return { ...review, ...checkOutput(review, output), programHash, inputHash, runtime }
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', cancel!)
    worker.terminate()
  }
}
export type FitResult = Awaited<ReturnType<typeof runFit>>

export function diagnosticsCsv(result: FitResult) {
  const { plan, diagnostics } = result
  return (
    [
      [
        'row',
        plan.xScale === 'linear' ? 'x' : 'log10_x',
        plan.yScale === 'linear' ? 'y' : 'log10_y',
        'fitted',
        'residual',
      ],
      ...diagnostics.map((p) => [p.row, p.x, p.y, p.fitted, p.residual]),
    ]
      .map((row) => row.join(','))
      .join('\r\n') + '\r\n'
  )
}
