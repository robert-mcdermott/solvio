import { useState, useEffect, useRef } from 'react'
import { request, download } from './api'
import { checkedInputs, replayFiles, type ReplayPlan } from './releaseReplay'

export function ReleaseReplayPanel({ plan }: { plan: ReplayPlan }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const task = useRef<AbortController | null>(null)
  useEffect(() => () => task.current?.abort(), [])
  async function save(includeData: boolean) {
    if (task.current) return
    setError('')
    const controller = new AbortController()
    const { signal } = controller
    task.current = controller
    setBusy(true)
    try {
      const [{ zipSync, strToU8 }, script] = await Promise.all([
        import('fflate'),
        import('./releaseReplay.R?raw'),
      ])
      const files = includeData
        ? await checkedInputs(plan, async (source) => {
            const response = await request('files/versions/' + source.id, 'GET', undefined, signal)
            return response.arrayBuffer()
          })
        : {}
      if (signal.aborted) return
      const readme = [
        'Solvio · Independent R verification of the primary study estimates',
        includeData
          ? 'Private archive. This includes original research files. Store securely.'
          : 'This archive contains summaries and file metadata. Supply the original files at the paths below, without editing or re-saving them.',
        'Extract the ZIP. From the extracted folder, run Rscript --vanilla verify.R with digest and jsonlite installed. Cox regression also requires survival. Repeated measures require sandwich.',
        'R matches rows by exact participant ID and uses complete cases and the saved binary coding. Linear models use t intervals. Logistic and Cox models use Wald intervals on the log scale. Cox models use Breslow ties.',
        ...(plan.original.repeated
          ? [
              'R links the visit table to the roster, checks complete visits and cluster sizes and uses participant-clustered HC1 covariance with a t interval on participants minus one degrees of freedom. R also reconstructs recorded target-time sensitivity fits using the schedule in study.json. This verifies the marginal coefficient only.',
            ]
          : []),
        'The check covers the first model term, its interval and the shift from the reference, including shared-case models when recorded. It checks reported scale transformations against the paired measurements. It cannot identify the actual units. Tolerance is 1e-8 absolute plus 1e-6 relative. It does not repeat study protocol validation or verify the scientific interpretation.',
        ...(plan.releases.some((r) => r.alertReview)
          ? [
              'R checks saved alert criteria against the refitted estimates, including alternative visit times when available. A mismatch stops replay even if an estimate is near a decision boundary.',
            ]
          : []),
        'File map in execution order. Index 0 holds the original inputs.',
        replayFiles(plan)
          .map(
            ({ path, source }) =>
              path + '  ←  ' + source.name + ' v' + source.number + '  SHA-256 ' + source.sha256,
          )
          .join('\n'),
      ].join('\n\n')
      const zip = zipSync(
        {
          ...files,
          'README.txt': strToU8(readme),
          'verify.R': strToU8(script.default),
          'study.json': strToU8(JSON.stringify(plan, null, 2)),
        },
        { level: 0 },
      )
      download(
        includeData ? 'study-replay-private.zip' : 'study-replay.zip',
        new Blob([new Uint8Array(zip)], { type: 'application/zip' }),
      )
    } catch (e) {
      if (!signal.aborted)
        setError(e instanceof Error ? e.message : 'Could not prepare the R archive.')
    } finally {
      task.current = null
      if (!signal.aborted) setBusy(false)
    }
  }
  return (
    <details data-study-replay="" tabIndex={-1}>
      <summary>Reproduce estimates in R</summary>
      <p>
        Check the first predictor, 95% intervals and shifts across these releases, including{' '}
        {plan.original.repeated
          ? 'participant counts and cluster-robust intervals for the marginal model. Install the R package sandwich for these fits.'
          : 'recorded shared-participant fits.'}{' '}
        Run the included script offline. Both archives contain model results and file metadata.
      </p>
      <button type="button" className="subtle" disabled={busy} onClick={() => void save(false)}>
        Download R replay without data
      </button>
      <p>
        Only include study data if you can store it securely on this device. The private ZIP
        contains the full original files and all updates in this comparison, including unused
        columns. Maximum 64 MiB combined.
      </p>
      <button type="button" className="link" disabled={busy} onClick={() => void save(true)}>
        Download private ZIP with study data
      </button>
      {busy && <p role="status">Preparing archive…</p>}
      {error && <p role="alert">{error}</p>}
    </details>
  )
}
