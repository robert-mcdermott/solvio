import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import { download, request } from './api'
import { watchCsv, type WatchCheck } from './watchCoverage'

const labels = {
  checked: 'All matches checked',
  empty: 'No matches',
  partial: 'Partial coverage',
  failed: 'Failed',
  paused: 'Access changed',
  unknown: 'Coverage unknown',
}

export function PubMedQuery({ query }: { query: string }) {
  return (
    <>
      <code>{query}</code>
      <a
        href={'https://pubmed.ncbi.nlm.nih.gov/?term=' + encodeURIComponent(query)}
        target="_blank"
        rel="noreferrer"
      >
        Open search on PubMed ↗
      </a>
    </>
  )
}

export function WatchHistory({
  path,
  id,
  version,
  checks,
}: {
  path: string
  id: string
  version: number
  checks: WatchCheck[]
}) {
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  useEffect(() => () => pending.current?.abort(), [])
  const partial = checks.filter((c) => c.status === 'partial').length
  const failures = checks.filter((c) => c.status === 'failed' || c.status === 'paused').length
  async function save() {
    if (pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setError('')
    setBusy(true)
    try {
      const response = await request(
        path,
        'POST',
        { action: 'export', id, version },
        controller.signal,
      )
      const data: { history: WatchCheck[] } = await response.json()
      if (!controller.signal.aborted)
        download('solvio-pubmed-coverage.csv', watchCsv(data.history), 'text/csv')
    } catch (e) {
      if (!controller.signal.aborted) setError((e as Error).message)
    } finally {
      pending.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }
  return (
    <details className="watch-history">
      <summary>
        Coverage history · {checks.length} {checks.length === 1 ? 'check' : 'checks'}
        {partial > 0 && <span> · {partial} partial</span>}
        {failures > 0 && <span> · {failures} interrupted</span>}
      </summary>
      <div className="watch-row">
        <p className="fine">
          Up to 30 recent checks. PubMed creation dates use UTC. Windows overlap, so counts can
          include the same paper twice.
        </p>
        <button className="subtle" disabled={busy} onClick={save}>
          <Download />
          Coverage CSV
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      <ol aria-label="Recent PubMed checks">
        {checks.map((check) => (
          <li key={check.time} className={'coverage-' + check.status}>
            <div className="watch-row">
              <strong>{labels[check.status]}</strong>
              <time dateTime={check.time}>
                {new Date(check.time).toLocaleString(undefined, {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                })}
              </time>
            </div>
            {check.from && check.through && (
              <div>
                {check.from} to {check.through} UTC
              </div>
            )}
            {check.error ? (
              <div>{check.error} The digest did not change.</div>
            ) : (
              <>
                {check.count != null && check.count > 0 && (
                  <div>
                    {check.checked == null
                      ? check.count + ' matches · Checked count unavailable'
                      : check.checked + ' of ' + check.count + ' checked'}
                    {check.kept != null && ' · ' + check.kept + ' retained'}
                    {check.added != null && ' · ' + check.added + ' added'}
                  </div>
                )}
                {check.count != null && check.count > 0 && check.checked != null && (
                  <div aria-hidden="true" className="coverage-bar">
                    <div
                      style={{ width: Math.min(100, (100 * check.checked) / check.count) + '%' }}
                    />
                  </div>
                )}
              </>
            )}
            {check.query && (
              <details>
                <summary>View query</summary>
                <PubMedQuery query={check.query} />
              </details>
            )}
          </li>
        ))}
      </ol>
    </details>
  )
}
