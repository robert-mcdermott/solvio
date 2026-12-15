import { useEffect, useState } from 'react'
import { Download, MessageSquare } from 'lucide-react'
import { api, download, request, type RecoveredRef } from './api'
import { histogramPNG } from './bootstrap'
import { HistogramCanvas } from './HistogramCanvas'
import type { Artifact } from './artifacts'
import { ProjectComparison } from './ProjectComparison'
import type { Focus } from './chatFigures'

export type RecoveredItem = Omit<Artifact, 'operation'> & {
  operation: 'slurm-bootstrap' | 'nfcore-limma'
}
export function isProjectFigure(item: { operation: string }): item is RecoveredItem {
  return item.operation === 'slurm-bootstrap' || item.operation === 'nfcore-limma'
}
type Result = {
  summary: { included: number; excluded: number; estimate: number; interval95: [number, number] }
  manifest: string
  sha256: string
  histogram: string
}

export type LinkRecovered = (ref: RecoveredRef, title: string) => Promise<void>

export function recoveredDraft(ref: RecoveredRef, point?: Focus) {
  if (ref.kind === 'expression')
    return {
      name: 'Project comparison' + (point ? ' · ' + point.label : ' · Summary'),
      text: '',
      recovered: ref,
      selection: point,
    }
  return { name: 'Week 8 fatigue · Send summary with each question', text: '', recovered: ref }
}

export function RecoveredChoices({ project, link }: { project: string; link: LinkRecovered }) {
  const [items, setItems] = useState<RecoveredItem[]>([])
  const [expanded, setExpanded] = useState('')
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    api<{ items: { operation: string }[] }>('projects/' + project + '/artifacts')
      .then(({ items }) => {
        if (live) setItems(items.filter(isProjectFigure))
      })
      .catch(() => {
        if (live) setFailed(true)
      })
    return () => {
      live = false
    }
  }, [project])
  if (failed) return <p role="status">Project figures unavailable.</p>
  if (!items.length) return null
  return (
    <>
      <h3 className="context-heading">Project figures</h3>
      <p>
        Link a figure to this chat. Ask a question to send its summary and any selected gene to your
        model.
      </p>
      {items.map((item) => (
        <div key={item.id}>
          <button
            className="link"
            aria-expanded={expanded === item.id}
            onClick={() => setExpanded(expanded === item.id ? '' : item.id)}
          >
            {item.title} · {new Date(item.created).toLocaleString()}
          </button>
          {item.id === expanded &&
            (item.operation === 'nfcore-limma' ? (
              <ProjectComparison project={project} artifact={item.id} link={link} inChat />
            ) : (
              <RecoveredResult project={project} artifact={item.id} link={link} inChat />
            ))}
        </div>
      ))}
    </>
  )
}

export function RecoveredResult({
  project,
  artifact,
  manifest,
  inChat,
  link,
  ask,
}: {
  project: string
  artifact: string
  manifest?: string
  inChat?: boolean
  link?: LinkRecovered
  ask?: () => void
}) {
  const endpoint =
    'projects/' +
    project +
    '/artifacts/' +
    artifact +
    (manifest ? '?manifest=' + encodeURIComponent(manifest) : '')
  const [linking, setLinking] = useState(false)
  const [linkError, setLinkError] = useState('')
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
      const response = await request(endpoint + (manifest ? '&' : '?') + 'download=png')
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
  const { summary, manifest: digest, sha256 } = data.result
  return (
    <section className="recovered-result" aria-label="Recovered workflow result">
      <Week8Figure png={data.png} summary={summary} />
      <div className="row">
        {link && (
          <button
            className="subtle"
            disabled={linking || saving}
            onClick={async () => {
              setLinking(true)
              setLinkError('')
              try {
                await link({ artifact, manifest: digest }, 'Week 8 fatigue · Synthetic cohort')
              } catch (e) {
                setLinkError((e as Error).message)
              } finally {
                setLinking(false)
              }
            }}
          >
            <MessageSquare size={15} />{' '}
            {linking ? 'Linking…' : inChat ? 'Link to this chat' : 'Open in chat'}
          </button>
        )}
        {ask && (
          <button className="subtle" onClick={ask}>
            <MessageSquare size={15} />
            Ask about this figure
          </button>
        )}
        <button className="subtle" disabled={saving} onClick={exportPNG}>
          <Download size={15} /> {saving ? 'Checking access…' : 'Download PNG'}
        </button>
      </div>
      {linkError && <p role="alert">{linkError}</p>}
      <details>
        <summary>Verification details</summary>
        <p>
          Manifest SHA-256 <code>{digest}</code>
        </p>
        <p>
          PNG SHA-256 <code>{sha256}</code>
        </p>
      </details>
    </section>
  )
}

export function Week8Figure({ png, summary }: { png: Blob; summary: Result['summary'] }) {
  return (
    <>
      {' '}
      <p>
        <strong>Mean {summary.estimate.toFixed(3)} points</strong> · 95% bootstrap interval{' '}
        {summary.interval95.map((v) => v.toFixed(3)).join(' to ')}
      </p>
      <figure className="bootstrap-histogram">
        <HistogramCanvas
          png={png}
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
    </>
  )
}
