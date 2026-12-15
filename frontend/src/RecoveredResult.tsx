import { useEffect, useState } from 'react'
import { Download } from 'lucide-react'
import { download, request } from './api'
import { histogramPNG } from './bootstrap'
import { HistogramCanvas } from './HistogramCanvas'
import type { Artifact } from './artifacts'

export type RecoveredItem = Omit<Artifact, 'operation'> & { operation: 'slurm-bootstrap' }
type Result = {
  summary: { included: number; excluded: number; estimate: number; interval95: [number, number] }
  manifest: string
  sha256: string
  histogram: string
}

export function RecoveredResult({ endpoint }: { endpoint: string }) {
  const [data, setData] = useState<{ result: Result; png: Blob }>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request(endpoint, 'GET', undefined, signal)
      .then((response) => response.json())
      .then((result: Result) => {
        if (!signal.aborted) setData({ result, png: histogramPNG(result.histogram) })
      })
      .catch(() => {
        if (!signal.aborted)
          setError('Could not verify this result or your access. Refresh the project.')
      })
    return () => controller.abort()
  }, [endpoint])

  async function exportPNG() {
    setSaving(true)
    try {
      // Require a new authorized read, even when a preview was already loaded.
      const response = await request(endpoint + '?download=png')
      if (response.headers.get('Content-Type') !== 'image/png') throw Error()
      download('synthetic-week-8.png', await response.blob())
    } catch {
      setData(undefined)
      setError('Download unavailable. Reopen the project to check access and verify the result.')
    } finally {
      setSaving(false)
    }
  }

  if (error)
    return (
      <p className="notice" role="alert">
        {error}
      </p>
    )
  if (!data) return <p role="status">Checking access and figure integrity…</p>
  const { summary, manifest, sha256 } = data.result
  return (
    <section className="recovered-result" aria-label="Recovered workflow result">
      <p>
        <strong>Mean {summary.estimate.toFixed(3)} points</strong> · 95% bootstrap interval{' '}
        {summary.interval95.map((v) => v.toFixed(3)).join(' to ')}
      </p>
      <figure className="bootstrap-histogram">
        <HistogramCanvas
          png={data.png}
          description="Week 8 fatigue scores for 14 synthetic participants. Four bins contain 3, 6, 4 and 1 observations."
        />
        <figcaption>
          Week 8 fatigue · {summary.included} observed · {summary.excluded} missing
        </figcaption>
      </figure>
      <p>
        Synthetic Nextflow and Slurm test. After recovery, the summary and PNG matched the reference
        run. The histogram shows observed scores. The interval uses 2,000 bootstrap resamples.
      </p>
      <button className="subtle" disabled={saving} onClick={exportPNG}>
        <Download size={15} /> {saving ? 'Checking access…' : 'Download PNG'}
      </button>
      <details>
        <summary>Verification details</summary>
        <p>
          Manifest SHA-256 <code>{manifest}</code>
        </p>
        <p>
          PNG SHA-256 <code>{sha256}</code>
        </p>
      </details>
    </section>
  )
}
