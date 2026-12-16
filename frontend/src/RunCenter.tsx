import { useEffect, useState } from 'react'
import {
  Activity,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CirclePause,
  CircleX,
  ClipboardCheck,
  Clock3,
  Folder,
  LockKeyhole,
  RefreshCw,
} from 'lucide-react'
import { request, type Mode, type Workspace } from './api'
import { modes } from './prompts'
import './runs.css'

const groups = {
  all: 'All',
  queued: 'Queued',
  active: 'Running',
  awaiting: 'Review',
  complete: 'Complete',
  ended: 'Failed or stopped',
}
type Group = keyof typeof groups
const states = {
  running: [Activity, 'Running'],
  awaiting: [ClipboardCheck, 'Needs review'],
  complete: [CircleCheck, 'Complete'],
  failed: [CircleX, 'Failed'],
  stopped: [CirclePause, 'Stopped'],
  queued: [Clock3, 'Queued'],
} as const

type Run = {
  id: string
  thread_id: string
  created: string
  status: Exclude<keyof typeof states, 'queued'>
  queued: boolean
  stage: string
  model: string
  mode: Mode | 'collection'
  title: string
  preview: string
  project: string | null
  expires: string | null
}
type Page = { counts: Record<Group, number>; runs: Run[]; next: string | null }

const date = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
  hour: 'numeric',
  minute: '2-digit',
})

function runDetail(run: Run) {
  if (run.status === 'awaiting' && run.expires)
    return 'Review by ' + date.format(new Date(run.expires))
  if (run.status !== 'running') return ''
  if (run.queued) {
    if (run.stage === 'Queued') return 'Waiting for a worker'
    if (run.stage === 'Resuming saved search') return 'Waiting to resume a saved search'
    return run.stage
  }
  return run.stage.startsWith('Queued') ? 'Starting' : run.stage
}

function RunRow({ run, project, open }: { run: Run; project?: string; open: () => void }) {
  const status = run.queued ? 'queued' : run.status
  const [Icon, label] = states[status]
  const preview = run.preview.replace(/\s+/g, ' ').trim()
  const chat = preview.startsWith(run.title.replace(/…$/, '')) ? '' : run.title
  const mode = run.mode === 'collection' ? 'Project library' : modes[run.mode].label
  const detail = runDetail(run)
  return (
    <button className={'run-row ' + status} onClick={open}>
      <span className="run-state">
        <Icon size={15} />
        {label}
      </span>
      <time dateTime={run.created} title={new Date(run.created).toLocaleString()}>
        {date.format(new Date(run.created))}
      </time>
      <strong>{preview || run.title}</strong>
      <span className="run-context">
        {[project, chat, mode, run.model].filter(Boolean).join(' · ')}
      </span>
      {detail && <span className="run-detail">{detail}</span>}
      <ChevronRight className="run-open" size={17} aria-hidden="true" />
    </button>
  )
}

export function RunCenter({
  ws,
  open,
}: {
  ws: Workspace
  open: (thread: string, run: string) => void
}) {
  const [group, setGroup] = useState<Group>('all')
  const [plans, setPlans] = useState(false)
  const [project, setProject] = useState('')
  const [pages, setPages] = useState<string[]>([])
  const [page, setPage] = useState<Page>()
  const [error, setError] = useState('')
  const [revision, refresh] = useState(0)
  const before = pages.at(-1)
  const projects = new Map(ws.projects.map((p) => [p.id, p.title]))
  const missingProject = project && !projects.has(project)

  useEffect(() => {
    const params = new URLSearchParams({ status: group })
    if (plans) params.set('plans', '1')
    if (project) params.set('project', project)
    if (before) params.set('before', before)
    const controller = new AbortController()
    const { signal } = controller
    let timer: number
    let loading = false
    async function load() {
      window.clearTimeout(timer)
      if (loading || document.hidden || signal.aborted) return
      loading = true
      let delay = 20000
      try {
        const response = await request('runs?' + params, 'GET', undefined, signal)
        const next: Page = await response.json()
        if (signal.aborted) return
        setPage(next)
        setError('')
        if (next.counts.queued || next.counts.active || next.counts.awaiting) delay = 5000
      } catch (e) {
        if (signal.aborted) return
        setPage(undefined)
        setError(e instanceof Error ? e.message : 'Could not load research activity.')
      } finally {
        loading = false
        if (!signal.aborted && !document.hidden) timer = window.setTimeout(load, delay)
      }
    }
    load()
    document.addEventListener('visibilitychange', load)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', load)
    }
  }, [group, plans, project, before, revision])

  function changePage(next: string[]) {
    setPage(undefined)
    setError('')
    setPages(next)
  }

  return (
    <div className="run-center">
      <div className="run-controls">
        <span>
          <LockKeyhole size={14} />
          Only you · {ws.lab?.name || 'Personal'}
        </span>
        <label>
          <input
            type="checkbox"
            checked={plans}
            onChange={(e) => {
              setPlans(e.target.checked)
              changePage([])
            }}
          />
          Research plans
        </label>
        {(projects.size > 0 || missingProject) && (
          <label>
            <Folder size={15} />
            <select
              aria-label="Filter by project"
              value={project}
              onChange={(e) => {
                setProject(e.target.value)
                changePage([])
              }}
            >
              <option value="">All projects</option>
              {missingProject && (
                <option value={project} disabled>
                  Project unavailable
                </option>
              )}
              {ws.projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.title}
                </option>
              ))}
            </select>
          </label>
        )}
        <button
          className="icon"
          title="Refresh research activity"
          onClick={() => refresh((r) => r + 1)}
        >
          <RefreshCw size={16} />
        </button>
      </div>
      <div role="group" aria-label="Filter by status" className="run-filters">
        {(Object.keys(groups) as Group[]).map((key) => (
          <button
            key={key}
            aria-pressed={key === group}
            onClick={() => {
              if (key === group) return
              setGroup(key)
              changePage([])
            }}
          >
            {groups[key]}
            {page && <span>{page.counts[key]}</span>}
          </button>
        ))}
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !page ? (
        <p role="status">Loading activity…</p>
      ) : page.runs.length ? (
        <div className="run-list" key={before || 'latest'}>
          {page.runs.map((run) => (
            <RunRow
              key={run.id}
              run={run}
              project={run.project ? projects.get(run.project) : undefined}
              open={() => open(run.thread_id, run.id)}
            />
          ))}
        </div>
      ) : (
        <div className="run-empty" role="status">
          <Activity size={26} />
          <h3>
            {group === 'all' && !project && !before
              ? 'No research activity yet'
              : 'No matching runs'}
          </h3>
          <p>
            {group === 'all' && !project && !before
              ? 'Ask a question in a chat to start tracking your work here.'
              : 'Choose another filter or return to the latest activity.'}
          </p>
        </div>
      )}
      {(before || page?.next) && (
        <div className="run-pages">
          <button
            className="link"
            disabled={!before}
            onClick={() => changePage(pages.slice(0, -1))}
          >
            <ChevronLeft size={14} />
            Newer
          </button>
          <button className="link" disabled={!before} onClick={() => changePage([])}>
            Latest
          </button>
          <button
            className="link"
            disabled={!page?.next}
            onClick={() => page?.next && changePage([...pages, page.next])}
          >
            Older
            <ChevronRight size={14} />
          </button>
        </div>
      )}
    </div>
  )
}
