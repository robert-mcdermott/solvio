import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, FolderPlus, Layers, Trash2 } from 'lucide-react'
import { api, type Workspace, type Project } from './api'
import { reopen, snapshot, type Artifact, type Saved } from './artifacts'
import { operations } from './dataPlans'
import { Modal } from './Dialogs'
import type { FigureSettings, Result } from './replay'

const path = (id: string) => 'projects/' + id + '/artifacts'
export type SaveOptions = {
  ws: Workspace
  current?: string
  created: (project: Project) => void
}

export function SaveAnalysis({
  options,
  base,
  file,
  result,
  figure,
  done,
  close,
}: {
  options: SaveOptions
  base?: Saved
  file: File
  result: Result
  figure: FigureSettings
  done: (saved: Saved) => void
  close: () => void
}) {
  const { ws, current, created } = options
  const [project, setProject] = useState(base?.project || current || ws.projects[0]?.id || '')
  const [newTitle, setNewTitle] = useState('')
  const [separate, setSeparate] = useState(false)
  const [title, setTitle] = useState(
    base?.item.title ??
      (
        ('points' in result ? result.report.yColumn.name : result.report.column.name) + ' analysis'
      ).slice(0, 100),
  )
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const parent = !separate && base?.item
  const destination = ws.projects.find((p) => p.id === project)
  const label = parent ? 'Save version ' + (parent.version + 1) : 'Save analysis'
  return (
    <Modal
      title="Save to project"
      close={() => {
        if (!working) close()
      }}
    >
      <form
        className="stack"
        onSubmit={async (event) => {
          event.preventDefault()
          if (working) return
          setWorking(true)
          setError('')
          try {
            let id = project
            const data = snapshot(file, result, figure, parent ? { parent: parent.id } : { title })
            if (!id) {
              const target = await api<Project>('projects', 'POST', { title: newTitle.trim() })
              created(target)
              setProject(target.id)
              id = target.id
            }
            const item = await api<Artifact>(path(id), 'POST', data)
            done({ project: id, item })
          } catch (e) {
            setError((e as Error).message)
            setWorking(false)
          }
        }}
      >
        <label>
          Project
          <select
            value={project}
            disabled={working || !!base}
            onChange={(e) => setProject(e.target.value)}
          >
            {ws.projects.map((p) => (
              <option value={p.id} key={p.id}>
                {p.title}
                {p.restricted ? ' · Restricted' : ''}
              </option>
            ))}
            {!base && <option value="">Create a new project</option>}
          </select>
        </label>
        {!project && (
          <label>
            Project name
            <input
              required
              maxLength={100}
              disabled={working}
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
            />
          </label>
        )}
        {base && (
          <label className="lock-project">
            <input
              type="checkbox"
              disabled={working}
              checked={separate}
              onChange={(e) => setSeparate(e.target.checked)}
            />
            Save as a separate analysis in this project
          </label>
        )}
        <label>
          Analysis name
          <input
            required
            disabled={working || !!parent}
            maxLength={100}
            value={parent ? parent.title : title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <div className="save-disclosure">
          <strong>
            {result.report.input.rows.toLocaleString()} rows · {result.report.input.columns} columns
          </strong>
          <p>
            {parent
              ? 'Reuse the full table on the server and save the new settings and results. Earlier versions stay available.'
              : 'Upload the entire table, including unused columns, plus the settings and results to the Solvio server.'}
          </p>
          <p>
            {!ws.lab
              ? 'Private to your account.'
              : !project
                ? 'This new project will be visible to everyone in ' + ws.lab.name + '.'
                : destination?.restricted
                  ? 'Everyone with access to this restricted project can read the table.'
                  : 'Everyone with project access in ' + ws.lab.name + ' can read the table.'}{' '}
            Only save public, non-sensitive data.
          </p>
          <p>The filename and chat stay out of the save. Nothing goes to a model.</p>
        </div>
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <button
          className="primary"
          disabled={
            working ||
            (!parent && !title.trim()) ||
            (!project && !newTitle.trim()) ||
            (!!project && !destination)
          }
        >
          <FolderPlus size={16} />
          {working ? 'Saving…' : project ? label : 'Create project and save'}
        </button>
      </form>
    </Modal>
  )
}

export type OpenArtifact = (data: Awaited<ReturnType<typeof reopen>>) => void

export function ProjectArtifacts({
  id,
  canDelete,
  open,
}: {
  id: string
  canDelete: boolean
  open: OpenArtifact
}) {
  const [items, setItems] = useState<Artifact[]>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [remove, setRemove] = useState<Artifact>()
  const live = useRef(false)
  useEffect(() => {
    live.current = true
    api<{ items: Artifact[] }>(path(id))
      .then((data) => {
        if (live.current) setItems(data.items)
      })
      .catch((e) => {
        if (live.current) setError(e.message)
      })
    return () => {
      live.current = false
    }
  }, [id])
  async function act(item: Artifact, deleting = false) {
    if (busy) return
    setError('')
    setBusy(item.id)
    const endpoint = path(id) + '/' + item.id
    try {
      if (deleting) {
        await api(endpoint, 'DELETE')
        setItems((list) => list?.filter((a) => a.series !== item.series))
      } else {
        const data = await api<{ report: string; table: string }>(endpoint)
        const session = await reopen(data, { project: id, item })
        if (live.current) open(session)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy('')
      setRemove(undefined)
    }
  }
  const grouped = new Map<string, Artifact[]>()
  for (const item of items || []) {
    const group = grouped.get(item.series) ?? []
    group.push(item)
    grouped.set(item.series, group)
  }
  function entry(item: Artifact) {
    return (
      <button className="artifact-open" disabled={!!busy} onClick={() => act(item)} key={item.id}>
        <span>
          <strong>{item.title}</strong>
          <small>
            v{item.version} · {operations[item.operation]} · {item.rows.toLocaleString()} rows ·{' '}
            {new Date(item.created).toLocaleDateString()}
          </small>
        </span>
        {busy === item.id ? remove ? 'Deleting…' : 'Opening…' : <ArrowUpRight size={18} />}
      </button>
    )
  }
  return (
    <>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {!items && !error && <p role="status">Loading analyses…</p>}
      {items?.length === 0 ? (
        <div className="project-empty">
          <Layers size={25} />
          <b>No saved analyses yet</b>
          <p>
            Signed-in project editors can save a summary, group comparison or scatter plot from Data
            Chat.
          </p>
        </div>
      ) : (
        items && (
          <p className="project-hint">
            Open a version to verify the table and recalculate the results in your browser.
          </p>
        )
      )}
      {Array.from(grouped.values(), ([latest, ...earlier]) => (
        <div className="saved-analysis" key={latest.series}>
          <div className="row">
            {entry(latest)}
            {canDelete && (
              <button
                className="icon"
                disabled={!!busy}
                title={'Delete ' + latest.title}
                onClick={() => setRemove(latest)}
              >
                <Trash2 size={16} />
              </button>
            )}
          </div>
          {!!earlier.length && (
            <details>
              <summary>Earlier versions ({earlier.length})</summary>
              {earlier.map(entry)}
            </details>
          )}
        </div>
      ))}
      {remove && (
        <Modal
          title="Delete saved analysis?"
          close={() => {
            if (!busy) setRemove(undefined)
          }}
        >
          <div className="stack">
            <p>
              Delete “{remove.title}”, its table and all {remove.version} saved{' '}
              {remove.version === 1 ? 'version' : 'versions'} for everyone with project access? This
              cannot be undone.
            </p>
            <button disabled={!!busy} className="danger" onClick={() => act(remove, true)}>
              Delete permanently
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
