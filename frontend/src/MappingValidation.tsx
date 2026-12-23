import { useState, type ReactNode } from 'react'
import { zipSync, strToU8 } from 'fflate'
import { download } from './api'
import { jsonFingerprint } from './chatReplay'
import { readSources } from './DictionaryCard'
import { mappingCsv } from './dictionaryReview'
import { factorScript } from './factorScript'
import { applyMappings, interpret } from './mappingRun'
import type { Snapshot } from './resultSummary'

const fmt = (x: number) => String(+x.toPrecision(5))
function bundle(result: Awaited<ReturnType<typeof applyMappings>>) {
  const script = factorScript(result.plan, !!result.rawCsv)
  const files: Record<string, string> = {
    'training.csv': result.training,
    'validation.csv': result.validation,
    'study.R': script,
    'manifest.json': JSON.stringify(result.snapshot.mappingRun, null, 2),
    'review.csv': mappingCsv(result.review),
    'report.txt': result.snapshot.text + '\n\n' + result.details,
    'README.txt':
      'Run from this directory with base R.\nRscript --vanilla study.R training.csv validation.csv' +
      (result.rawCsv ? ' diagnostic.csv' : '') +
      '\n\nThe two analysis tables contain the participant ID, outcome and selected predictors. Blanks are missing. The optional diagnostic copy uses original predictor values for sensitivity checks only. The manifest lists SHA-256 hashes for training then validation. Retain the original dictionary and cohort files separately.\n',
  }
  if (result.rawCsv) files['diagnostic.csv'] = result.rawCsv
  const bytes = zipSync(
    Object.fromEntries(Object.entries(files).map(([k, v]) => [k, strToU8(v)])),
    { mtime: new Date(2020, 0, 1) },
  )
  return new Blob([new Uint8Array(bytes)], { type: 'application/zip' })
}

export function MappingValidation({
  result,
  ask,
  replay,
  children,
}: {
  result: Snapshot
  ask?: () => void
  replay: boolean
  children?: ReactNode
}) {
  const run = result.mappingRun!
  const { after, before, metric, baseline, complete, totals, sources } = run
  const [conclusion, support, loss] = interpret(run)
  const [status, setStatus] = useState('')
  const [selected, choose] = useState(0)
  async function verify(save: boolean) {
    setStatus('Checking…')
    try {
      const check = await applyMappings(
        await readSources(sources),
        run.reviewId,
        run.reviewHash,
        run,
      )
      const hash = (s: Snapshot) => jsonFingerprint([s.chart, s.mappingRun, s.text])
      if ((await hash(check.snapshot)) !== (await hash(result)))
        throw Error('Validation differs from the saved result. No dataset was exported.')
      if (save) download('harmonized-validation.zip', bundle(check))
      setStatus('Both analysis copies and the validation results match the saved run.')
    } catch (e) {
      setStatus((e as Error).message)
    }
  }
  const peak = Math.max(baseline, before?.score ?? 0, after.score, Number.EPSILON)
  const rows: [string, number][] = [['Training mean', baseline]]
  if (before) rows.push(['Uncorrected', before.score])
  rows.push(['Harmonized', after.score])
  return (
    <section className="result-card dictionary-card" aria-label="Harmonized validation">
      <small>
        Independent cohort · {complete[0]}/{totals[0]} training and {complete[1]}/{totals[1]}{' '}
        validation rows complete
      </small>
      <h3>{result.chart.title}</h3>
      <p>
        <strong>{conclusion}</strong>
      </p>
      <figure className="mapping-score">
        <figcaption>{metric} on cohort B · Lower is better</figcaption>
        {rows.map(([label, value]) => (
          <div key={label}>
            <span>{label}</span>
            <span>
              <i style={{ width: (value / peak) * 100 + '%' }} />
            </span>
            <strong>{fmt(value)}</strong>
          </div>
        ))}
      </figure>
      {before && (
        <small>
          The uncorrected score deliberately ignores predictor mappings. Use it only to check
          sensitivity.
        </small>
      )}
      <p>{loss}</p>
      <p>{support}</p>
      <div className="mapping-options">
        {run.factors.map((name, i) => (
          <button
            className="subtle"
            type="button"
            key={name}
            aria-pressed={i === selected}
            onClick={() => choose(i)}
          >
            {name}
          </button>
        ))}
      </div>
      <p>
        Omitting <strong>{run.factors[selected]}</strong> changed external squared error by{' '}
        {fmt(after.gains[selected])}% of baseline error
        {before ? ' (uncorrected ' + fmt(before.gains[selected]) + '%)' : ''}. Positive values favor
        keeping this predictor.
      </p>
      <details>
        <summary>Mappings, exclusions and decision rules</summary>
        {result.text
          .split('\n')
          .slice(6, -1)
          .map((line) => (
            <p key={line}>{line}</p>
          ))}
        <p>
          Only IDs and model fields enter the copies. Rows missing any model value stay in the files
          and are excluded from scoring. Training uses cohort A alone. The model must beat its
          training mean overall and in at least 488 of 500 paired resamples of B. A predictor also
          needs training support and the same external advantage over a model omitting it.
        </p>
        <p>
          A change in either decision counts as a changed conclusion. The paired interval uses fixed
          predictions and measures uncertainty from validation rows alone. This does not establish
          clinical importance or causation. Verify the mappings and repeat in a fresh cohort.
        </p>
        {sources.map((p) => (
          <div key={p.id}>
            {p.name} v{p.number}
          </div>
        ))}
        {run.copies.map((hash, i) => (
          <p key={hash}>
            {i ? 'Validation' : 'Training'} SHA-256 <code>{hash}</code>
          </p>
        ))}
      </details>
      {replay && (
        <>
          <div className="mapping-options">
            <button
              type="button"
              className="subtle"
              disabled={status === 'Checking…'}
              onClick={() => verify(true)}
            >
              Download datasets and R code
            </button>
            <button
              type="button"
              className="subtle"
              disabled={status === 'Checking…'}
              onClick={() => verify(false)}
            >
              Reproduce validation
            </button>
            {ask && (
              <button type="button" className="subtle" onClick={() => ask()}>
                Ask about this comparison
              </button>
            )}
          </div>
          <small>
            Download includes participant IDs and selected values. The original files are unchanged.
          </small>
        </>
      )}
      {status && <p role="status">{status}</p>}
      {children}
    </section>
  )
}
