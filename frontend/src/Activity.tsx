import { useEffect, useState } from 'react'
import { Download, History, RefreshCw } from 'lucide-react'
import { api, download, type Workspace } from './api'
import type { PipelinePin } from './LabPipelines'
import { usd } from './usage'

type Event = {
  id: number
  created: string
  actor: string
  action: string
  detail: {
    proposal?: string
    decision?: string
    digest?: string
    configuration?: PipelinePin
    visibility?: string
    members?: string[]
    project?: string
    context?: string[]
    artifact?: string
    artifacts?: number
    version?: number
    records?: number | null
    added?: number
    revision?: number
    format?: 'markdown' | 'ris' | 'watch_csv'
    username?: string
    role?: string
    reviewTools?: string[]
    sources?: Record<string, string> | null
    dailyUsd?: string | null
    reserveUsd?: string | null
    dailyLimit?: number | null
    scheduled?: boolean
    days?: number
    retentionDays?: number | null
    chats?: number
    turns?: number
    attachments?: number
    cutoff?: string
    tools?: string[]
    mode?: string
    route?: string
    reasoning?: string
    policy?: Record<string, { levels: string[] }>
  }
}

const fileEvents: Record<string, string> = {
  'library.upload': 'File added',
  'library.describe': 'File description changed',
  'library.rename': 'File renamed',
  'library.move': 'File moved',
  'library.copy': 'File copied',
  'library.preview': 'File previewed',
  'library.ask': 'Picture sent with a question',
  'library.download': 'File downloaded',
  'library.delete': 'File deleted',
  'library.restore': 'File restored',
  'library.erase': 'File deleted forever',
}

function describe(event: Event) {
  const d = event.detail
  if (d.proposal && d.digest) {
    const labels = {
      propose: 'Propose run',
      confirm: 'Confirm proposal',
      readiness: 'Check runner readiness',
      execute: 'Authorize one synthetic run',
      reconnect: 'Reconnect to existing run',
      reject: 'Decline proposal',
    }
    return [
      labels[d.decision as keyof typeof labels],
      d.decision === 'execute' || d.decision === 'reconnect' ? 'Project pipeline' : 'Review only',
      'SHA-256 ' + d.digest.slice(0, 12),
    ].join(' · ')
  }
  if (d.configuration) {
    const pin = d.configuration
    return [
      pin.pipeline + ' ' + pin.version,
      pin.profile,
      'Revision ' + pin.revision.slice(0, 12),
      'Fingerprint ' + pin.fingerprint.slice(0, 12),
    ].join(' · ')
  }
  if (d.days) return 'Inactivity period · ' + d.days + (d.days === 1 ? ' day' : ' days')
  if (d.cutoff)
    return [
      d.chats + (d.chats === 1 ? ' chat' : ' chats'),
      d.turns + (d.turns === 1 ? ' turn' : ' turns'),
      d.attachments + (d.attachments === 1 ? ' attachment' : ' attachments'),
      'Before ' + d.cutoff.slice(0, 10) + ' UTC',
    ].join(' · ')
  if (d.retentionDays !== undefined)
    return d.retentionDays
      ? 'Manual cleanup after ' + d.retentionDays + (d.retentionDays === 1 ? ' day' : ' days')
      : 'Chat cleanup disabled'
  if (d.dailyUsd !== undefined)
    return d.dailyUsd && d.reserveUsd
      ? usd(d.dailyUsd) + ' per day · ' + usd(d.reserveUsd) + ' reserved per call'
      : 'Daily model budget disabled'
  if (d.sources !== undefined) {
    const scope =
      d.sources === null
        ? 'Server settings'
        : Object.entries(d.sources)
            .map(([name, service]) => (name === service ? name : name + ' via ' + service))
            .join(', ') || 'Public search off'
    return (
      scope +
      (d.reviewTools?.length ? ' · Review first for ' + d.reviewTools.join(', ') : '') +
      ' · ' +
      (d.dailyLimit === null ? 'Unlimited requests' : d.dailyLimit + ' requests per day')
    )
  }
  if (d.visibility)
    return [
      d.visibility === 'lab' ? 'Everyone in the lab' : ['Owner', ...(d.members || [])].join(', '),
    ].join(' · ')
  if (d.policy)
    return (
      Object.entries(d.policy)
        .map(([key, rule]) => [key, ...rule.levels].join(' · '))
        .join(', ') || 'All models paused'
    )
  return [
    d.username,
    d.role,
    d.route,
    d.reasoning,
    d.mode,
    d.tools?.join(', '),
    d.format === 'markdown'
      ? 'Notes (Markdown)'
      : d.format === 'ris'
        ? 'Library (RIS)'
        : d.format === 'watch_csv'
          ? 'PubMed coverage (CSV)'
          : undefined,
    d.artifact
      ? 'Analysis · v' + d.version
      : d.artifacts !== undefined
        ? 'Analysis list · ' + d.artifacts + ' saved versions'
        : event.action === 'Project data served'
          ? 'Notes and instructions'
          : d.context?.join(', '),
    d.revision && 'Revision ' + d.revision,
    d.records != null &&
      (d.records > 0 || !d.context) &&
      d.records + (d.records === 1 ? ' record' : ' records'),
    d.added && d.added + ' added',
  ]
    .filter(Boolean)
    .join(' · ')
}

type Page = { events: Event[]; next: string | null }

export function Activity({ ws }: { ws: Workspace }) {
  const [kind, setKind] = useState('all')
  const [project, setProject] = useState('')
  const [refresh, setRefresh] = useState(0)
  const query = new URLSearchParams({ kind })
  if (project) query.set('project', project)
  return (
    <section className="lab-activity">
      <div className="activity-filters">
        <label>
          Activity type
          <select value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="all">All events</option>
            <option value="access">Project data access</option>
            <option value="exports">Project exports</option>
          </select>
        </label>
        <label>
          Project
          <select value={project} onChange={(e) => setProject(e.target.value)}>
            <option value="">All projects</option>
            {ws.projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
          </select>
        </label>
      </div>
      <small>
        {kind === 'exports'
          ? 'These events show when Solvio prepared notes or library data for download. The browser may not have saved the file.'
          : kind === 'access'
            ? 'Includes project loads, refreshes, exports and shared material selected for a run. A load can include records the researcher never opened.'
            : 'Times are local. Events exclude questions, answers, notes and document contents.'}
      </small>
      <ActivityFeed
        key={query.toString() + ':' + refresh}
        ws={ws}
        query={query.toString()}
        refresh={() => setRefresh((n) => n + 1)}
      />
    </section>
  )
}

function ActivityFeed({
  ws,
  query,
  refresh,
}: {
  ws: Workspace
  query: string
  refresh: () => void
}) {
  const [events, setEvents] = useState<Event[]>([])
  const [before, setBefore] = useState('')
  const [next, setNext] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    let active = true
    api<Page>('lab/activity?' + query + (before ? '&before=' + before : ''))
      .then((page) => {
        if (!active) return
        setEvents((rows) => [...rows, ...page.events])
        setNext(page.next)
      })
      .catch((e) => {
        if (active) setError(e.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [query, before])

  function saveHistory() {
    const data = {
      lab: ws.lab?.id,
      exportedAt: new Date().toISOString(),
      filters: Object.fromEntries(new URLSearchParams(query)),
      next,
      events,
    }
    download('solvio-activity.json', JSON.stringify(data, null, 2) + '\n')
  }
  const names = new Map(ws.projects.map((p) => [p.id, p.title]))
  return (
    <>
      <div className="activity-actions">
        <small role="status">{loading ? 'Loading activity…' : events.length + ' shown'}</small>
        <button className="icon" title="Refresh activity" onClick={refresh}>
          <RefreshCw />
        </button>
        <button
          className="subtle"
          disabled={!events.length || loading || !!error}
          onClick={saveHistory}
        >
          <Download />
          Export shown (JSON)
        </button>
      </div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      {!loading && !error && !events.length && <p>No activity matches these filters.</p>}
      {events.map((event) => {
        const id = event.detail.project
        const summary = describe(event)
        return (
          <div className="lab-event" key={event.id}>
            <History size={15} aria-hidden="true" />
            <div>
              <strong>{fileEvents[event.action] ?? event.action}</strong>
              <small>
                {event.detail.scheduled ? 'Scheduler · authorized by ' + event.actor : event.actor}{' '}
                · <time dateTime={event.created}>{new Date(event.created).toLocaleString()}</time>
              </small>
              {id && (
                <small className="event-project" title={id}>
                  {id === 'lab' ? 'Lab files' : (names.get(id) || 'Unavailable project') + ' · ' + id.slice(0, 8)}
                </small>
              )}
              {summary && <small>{summary}</small>}
            </div>
          </div>
        )
      })}
      {next && !error && (
        <button
          className="subtle"
          disabled={loading}
          onClick={() => {
            setLoading(true)
            setBefore(next)
          }}
        >
          {loading ? 'Loading…' : 'Show older events'}
        </button>
      )}
    </>
  )
}
