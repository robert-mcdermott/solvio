import { useState, type ReactNode } from 'react'
import { zipSync, strToU8 } from 'fflate'
import { download } from './api'
import { jsonFingerprint } from './chatReplay'
import { readSources } from './DictionaryCard'
import { mappingCsv } from './dictionaryReview'
import { factorScript } from './factorScript'
import { ReplicationReview } from './ReplicationReview'
import { replicationScript } from './replicationScript'
import { evaluateMapping, testVerdict } from './mappingTest'
import { applyMappings, interpret } from './mappingRun'
import type { Snapshot } from './resultSummary'

const fmt = (x: number) => String(+x.toPrecision(5))
function bundle(
  result: Awaited<ReturnType<typeof applyMappings>>,
  locked?: Snapshot,
  extra?: Awaited<ReturnType<typeof evaluateMapping>>['extra'],
) {
  const script = factorScript(result.plan, !!result.rawCsv, locked?.mappingTest?.minimum)
  const test = locked?.mappingTest
  // The two-table diagnostics label the second input B. For a locked
  // comparison the opening verdict above already describes cohort C.
  const details = test
    ? ['External validation details for A and C', ...result.details.split('\n').slice(2)].join('\n')
    : result.details
  const files: Record<string, string> = {
    'training.csv': result.training,
    'validation.csv': result.validation,
    'study.R': script,
    'manifest.json': JSON.stringify(locked?.mappingTest ?? result.snapshot.mappingRun, null, 2),
    'review.csv': mappingCsv(result.review, test ? [test.outcome, ...test.factors] : undefined),
    'report.txt': (locked ?? result.snapshot).text + '\n\n' + details,
    'README.txt':
      'Run from this directory with base R.\nRscript --vanilla study.R training.csv validation.csv' +
      (result.rawCsv ? ' diagnostic.csv' : '') +
      '\n\nThe two analysis tables contain the participant ID, outcome and selected predictors. Blanks are missing. The optional diagnostic copy uses original predictor values for sensitivity checks only. The manifest lists SHA-256 hashes for the analysis copies. Retain the original dictionary and cohort files separately.\n',
  }
  if (locked) {
    files['README.txt'] +=
      '\nThis locked test uses training.csv (A) and validation.csv (C). The B dictionary was applied to C. In review.csv, the rules refer to dictionary B and the checks cover A and C. In manifest.json, copies are the original A and B hashes. evaluation.copyHash identifies the C copy. The diagnostic keeps the uncorrected C predictor values. Change is in the score units. Positive values favor harmonization. The met and beatsMean columns check the locked margin and training mean separately.\n'
  }
  if (extra) {
    files['earlier.csv'] = extra.earlier
    files['earlier-diagnostic.csv'] = extra.diagnostic
    files['investigate.R'] = replicationScript
    if (extra.groups) files['site-groups.csv'] = 'group\n' + extra.groups.join('\n') + '\n'
    files['README.txt'] +=
      '\nExploratory checks use earlier.csv and earlier-diagnostic.csv (B). Run in this extracted directory with Rscript --vanilla investigate.R training.csv validation.csv diagnostic.csv. Compare cohort-checks.csv and field-checks.csv with evaluation.exploration in manifest.json. Field order is outcome then predictors. Site numbers follow first appearance in C. When included, site-groups.csv follows validation.csv row order. The excluded outcome check requires at least ten known outcomes among excluded test rows. Reweighting changes one group proportion at a time with frozen predictions. These exploratory checks leave the locked verdict unchanged.\n'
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
          {before && (
            <details>
              <summary>Test these mappings on an untouched cohort</summary>
              <p>
                Choose a cohort that follows B’s dictionary. Set a meaningful absolute reduction
                before opening it. Ask “Lock these mappings for @me/test.csv with a minimum {metric}{' '}
                improvement of [value]”.
              </p>
            </details>
          )}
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

export function LockedValidation({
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
  const test = result.mappingTest!
  const { sources, minimum, evaluation: e, metric } = test
  const cohort = sources[4]
  const [status, setStatus] = useState('')
  async function verify(save: boolean) {
    if (!e) return
    setStatus('Checking…')
    try {
      const rebuilt = await evaluateMapping(test, e.lockId, readSources)
      const hash = (s: Snapshot) => jsonFingerprint([s.mappingTest, s.chart, s.text])
      if ((await hash(rebuilt.snapshot)) !== (await hash(result)))
        throw Error('The rebuilt result differs from this test. No files exported.')
      if (save) download('locked-test.zip', bundle(rebuilt.result, rebuilt.snapshot, rebuilt.extra))
      setStatus('The locked analysis and test result reproduced.')
    } catch (err) {
      setStatus((err as Error).message)
    }
  }
  const lines = e ? testVerdict(test) : []
  return (
    <section
      className="result-card dictionary-card"
      aria-label={e ? 'Locked test result' : 'Locked test plan'}
    >
      <small>
        {cohort.name} v{cohort.number} ·{' '}
        {e ? e.complete + '/' + e.total + ' complete test rows' : 'Test plan saved · C reserved'}
      </small>
      <h3>{result.chart.title}</h3>
      {e ? (
        <>
          <p>
            <strong>{lines[0]}</strong> {lines[1]}
          </p>
          <figure className="mapping-score">
            <figcaption>{metric} on C · Lower is better</figcaption>
            {result.chart.rows.map((r) => (
              <div key={r.label}>
                <span>{r.label}</span>
                <span>
                  <i
                    style={{
                      width:
                        (100 * r.value) / Math.max(e.baseline, e.before, e.after, Number.EPSILON) +
                        '%',
                    }}
                  />
                </span>
                <strong>{fmt(r.value)}</strong>
              </div>
            ))}
          </figure>
          <p>
            {lines[2]} {lines[3]}
          </p>
          <p>{result.text.split('\n').find((line) => line.startsWith('In B,'))}</p>
          {e.exploration && <ReplicationReview test={test} local={replay} />}
        </>
      ) : (
        <>
          <p>
            Predict {test.outcome} from {test.factors.join(', ')}. Use B’s reviewed rules on C with
            the model trained on A.
          </p>
          <p>
            Minimum reduction in {metric} <strong>{minimum}</strong>. Both the estimate and the
            lower 95% bound must reach this threshold.
          </p>
          <p>
            Check that C is independent and uses B’s units, coding, timing and methods.{' '}
            {replay && (
              <>
                Then ask <strong>“Run the locked test.”</strong>
              </>
            )}
          </p>
        </>
      )}
      <details>
        <summary>Locked rules and file versions</summary>
        <p>
          Compare uncorrected minus harmonized {metric} on the same complete rows. The uncorrected
          values deliberately ignore predictor mappings. The 95% interval uses 500 paired resamples
          with predictions fixed. Beating the training mean requires lower error overall and in at
          least 488 resamples. Neither check establishes clinical utility.
        </p>
        {sources.map((s) => (
          <p key={s.id}>
            {s.name} v{s.number} · <code>{s.sha256}</code>
          </p>
        ))}
        <p>
          Review SHA-256 · <code>{test.reviewHash}</code>
        </p>
      </details>
      {replay && (
        <div className="mapping-options">
          {e && (
            <>
              <button
                type="button"
                className="subtle"
                disabled={status === 'Checking…'}
                onClick={() => verify(false)}
              >
                Reproduce test
              </button>
              <button
                type="button"
                className="subtle"
                disabled={status === 'Checking…'}
                onClick={() => verify(true)}
              >
                Download test datasets and R code
              </button>
            </>
          )}
          {ask && (
            <button type="button" className="subtle" onClick={() => ask()}>
              {e ? 'Ask about this test' : 'Use this lock in chat'}
            </button>
          )}
        </div>
      )}
      {e && replay && (
        <small>
          The download includes participant IDs and selected values
          {e.exploration ? ' from all three cohorts' : ''}.
        </small>
      )}
      {status && <p role="status">{status}</p>}
      {children}
    </section>
  )
}
