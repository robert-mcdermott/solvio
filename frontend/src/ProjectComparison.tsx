import { useEffect, useState } from 'react'
import { FolderPlus, MessageSquare } from 'lucide-react'
import { api, labId, request, type Project } from './api'
import type { Focus } from './chatFigures'
import type { Snapshot } from './resultSummary'
import type { LinkRecovered } from './RecoveredResult'
import { ResultCard } from './ChatResult'

export function ShareComparison({ turn, projects }: { turn: string; projects: Project[] }) {
  const [open, show] = useState(false)
  const [id, choose] = useState(projects[0]?.id)
  const [saved, done] = useState('')
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const target = projects.find((p) => p.id === id)
  if (!projects.length) return null
  if (saved) return <p role="status">Saved in {saved} → Artifacts. Your chat stays private.</p>
  if (!open)
    return (
      <button className="subtle" onClick={() => show(true)}>
        <FolderPlus size={16} /> {labId ? 'Share with project' : 'Save to project'}
      </button>
    )
  async function save() {
    if (!target || busy) return
    wait(true)
    fail('')
    try {
      await api('projects/' + target.id + '/artifacts', 'POST', { kind: 'pipelineResult', turn })
      done(target.title)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <section className="share-comparison" aria-label="Save pipeline comparison">
      <label>
        Project
        <select
          disabled={busy || projects.length === 1}
          value={id}
          onChange={(e) => choose(e.target.value)}
        >
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.title}
              {p.restricted ? ' · Restricted' : ''}
            </option>
          ))}
        </select>
      </label>
      <p>
        {labId
          ? 'Everyone with project access can explore, download and ask about this synthetic comparison.'
          : 'This copy is private to your account.'}{' '}
        The project keeps the complete results table, plot and run record. Your chat and notes stay
        private.
      </p>
      {error && <p role="alert">{error}</p>}
      <button className="primary" disabled={!target || busy} onClick={save}>
        {busy ? 'Saving…' : labId ? 'Share comparison' : 'Save comparison'}
      </button>{' '}
      <button className="subtle" disabled={busy} onClick={() => show(false)}>
        Cancel
      </button>
    </section>
  )
}

export type ComparisonExport = (format: 'tsv' | 'json' | 'svg') => Promise<Response>
type Preview = { snapshot: Snapshot; manifest: string }

export function ProjectComparison({
  project,
  artifact,
  manifest,
  link,
  inChat,
  ask,
  initial,
}: {
  project: string
  artifact: string
  manifest?: string
  link?: LinkRecovered
  inChat?: boolean
  ask?: (focus?: Focus) => void
  initial?: number
}) {
  const path = 'projects/' + project + '/artifacts/' + artifact
  const [data, setData] = useState<Preview>()
  const [error, fail] = useState('')
  const [linking, wait] = useState(false)
  const [linkError, report] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setData(undefined)
    fail('')
    request(
      path + (manifest ? '?manifest=' + encodeURIComponent(manifest) : ''),
      'GET',
      undefined,
      controller.signal,
    )
      .then((r) => r.json())
      .then((result: Preview) => {
        if (controller.signal.aborted) return
        if (
          !result.snapshot.pipelineResult ||
          result.snapshot.figure?.kind !== 'volcano' ||
          (manifest && result.manifest !== manifest)
        )
          throw Error()
        setData(result)
      })
      .catch(() => {
        if (!controller.signal.aborted)
          fail('Comparison unavailable. Check the result and your project access.')
      })
    return () => controller.abort()
  }, [path, manifest])
  if (error)
    return (
      <p role="alert" className="notice">
        {error}
      </p>
    )
  if (!data) return <p role="status">Checking project access and comparison…</p>
  const authorize: ComparisonExport = async (format) => {
    try {
      const response = await request(
        path + '?manifest=' + encodeURIComponent(data.manifest) + '&download=' + format,
      )
      const mime = format === 'tsv' ? 'text/tab-separated-values' : 'application/json'
      if (!response.headers.get('Content-Type')?.startsWith(mime)) throw Error()
      return response
    } catch (e) {
      fail('Download unavailable. Reopen the project to check access and verify the result.')
      throw e
    }
  }
  async function open() {
    if (!link || !data || linking) return
    wait(true)
    report('')
    try {
      await link(
        { kind: 'expression', artifact, manifest: data.manifest },
        data.snapshot.chart.title,
      )
    } catch (e) {
      report((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <section aria-label="Project pipeline comparison">
      {link && (
        <button className="subtle" disabled={linking} onClick={open}>
          <MessageSquare size={16} />
          {linking ? 'Linking…' : inChat ? 'Link to this chat' : 'Open in chat'}
        </button>
      )}
      {linkError && (
        <p role="alert" className="notice">
          {linkError}
        </p>
      )}
      <ResultCard result={data.snapshot} ask={ask} initial={initial} authorize={authorize} />
      <small>
        {link
          ? 'Opening in chat saves a link to this project result.'
          : 'Linked from project Artifacts.'}{' '}
        Questions send the synthetic summary and any selected gene to your model.
      </small>
    </section>
  )
}
