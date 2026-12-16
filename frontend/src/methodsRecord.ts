import type { MeasurementSpec, MeasurementReview } from './api'
import type { Run } from './bootstrap'
import { fmt } from './measurementComparison.ts'

export type BrowserCalculation = Pick<Run, 'output' | 'profile'>

export function methodsRecord(
  spec: MeasurementSpec,
  execution?: MeasurementReview | BrowserCalculation,
) {
  const p = spec.paired
  const c = p?.longitudinal
  const browser = execution && 'output' in execution ? execution : undefined
  const review = execution && 'action' in execution ? execution : undefined
  const verified = review?.result
  const output = browser?.output ?? verified
  if (output && (output.included !== spec.included || output.excluded !== spec.excluded))
    throw Error('Result counts differ from the reviewed input.')
  const runtime =
    browser && browser.profile.engine === 'pyodide'
      ? {
          engine: 'pyodide',
          version: browser.profile.version,
          python: browser.profile.python,
          bootstrap: browser.profile.bootstrap,
          profile: browser.profile.profile,
        }
      : verified
        ? {
            engine: 'nextflow',
            session: verified.session,
            image: review?.runner?.image,
            histogram: verified.sha256,
          }
        : null
  return {
    schema: 'solvio.measurement-methods.v1',
    title: spec.title,
    version: spec.version,
    method: spec.method,
    input: spec.input,
    column: spec.column,
    unit: spec.unit,
    included: spec.included,
    excluded: spec.excluded,
    paired: p
      ? {
          baseline: p.baseline,
          followup: p.followup,
          digest: p.digest,
          missingBaseline: p.missingBaseline,
          missingFollowup: p.missingFollowup,
          missingBoth: p.missingBoth,
          schedule: c?.schedule ?? null,
          outside: c?.outside ?? null,
          complete: c?.complete ?? null,
        }
      : null,
    bootstrap: { resamples: 2000, seed: 42, confidence: 0.95, quantiles: 'inclusive' },
    runtime,
    result: output ? { estimate: output.estimate, interval95: output.interval95 } : null,
  }
}

export type MethodsRecord = ReturnType<typeof methodsRecord>

export function methodsText(record: MethodsRecord) {
  const { paired: p, runtime, result, unit, included, excluded, bootstrap } = record
  const s = p?.schedule
  const total = included + excluded
  const state =
    runtime?.engine === 'nextflow'
      ? 'Verified Nextflow result'
      : runtime
        ? 'Browser preview'
        : 'Analysis plan'
  const method = p ? 'Mean within-participant change' : 'Arithmetic mean'
  const lines = [`${record.title} · v${record.version} · ${state}`]
  if (p) {
    lines.push(
      `Change in ${s?.endpoint ?? 'the measurement'} was defined as ${p.followup} minus ${p.baseline}. The analysis uses the mean of the individual differences in ${unit}.`,
    )
    if (s) {
      const outside = p.outside === 1 ? 'One row fell' : p.outside + ' rows fell'
      lines.push(
        `Scheduled days were ${s.days.join(', ')} with inclusive windows of ±${s.tolerance} ${s.tolerance === 1 ? 'day' : 'days'}. Each participant contributed at most one observation per window. ${outside} outside these windows. Measurements at every visit were available for ${p.complete} of ${total} participants. Only the two selected visits were required for the comparison.`,
      )
    }
    lines.push(
      `Of ${total} participants, ${included} had both measurements. Exclusions by missing visit were baseline only (${p.missingBaseline}), follow-up only (${p.missingFollowup}) and both (${p.missingBoth}).`,
    )
  } else {
    lines.push(
      `The arithmetic mean of ${record.column} (${unit}) uses ${included} of ${total} rows. Missing observations excluded from the analysis totaled ${excluded}.`,
    )
  }
  const sampling = p ? 'participant differences' : 'observations'
  lines.push(
    'The analysis assumes independent ' +
      (p ? 'participants' : 'rows') +
      '. No values were imputed. Missing measurements may bias the estimate.',
  )
  lines.push(
    `The 95% percentile bootstrap interval uses ${bootstrap.resamples.toLocaleString('en-US')} resamples of ${included} ${sampling} each. Sampling with replacement uses the saved input order and Python random.Random (seed ${bootstrap.seed}). The limits are the inclusive 2.5th and 97.5th percentiles of the resampled means.`,
  )
  if (result) {
    const interval = result.interval95
    const limits = interval?.map(fmt)
    const bounds =
      interval && limits
        ? '95% interval ' +
          (limits[0] === limits[1] ? interval : limits).join(' to ') +
          ' ' +
          unit +
          '.'
        : 'Interval unavailable because the bootstrap limits coincide.'
    lines.push(`${method} was ${fmt(result.estimate)} ${unit}. ${bounds}`)
  } else lines.push('This review contains no computed bootstrap result.')
  if (runtime && 'python' in runtime)
    lines.push(
      `Calculated in the browser with Pyodide ${runtime.version} and Python ${runtime.python}.`,
    )
  return lines.join('\n\n')
}
