import { useEffect, useRef, useState } from 'react'
import { api, type Project } from './api'
import { latestTableWorkflows } from './savedTableRequest'
import { WorkflowReview } from './WorkflowReview'
import type { ReusedWorkflow, SavedWorkflow, WorkflowItem, WorkflowRecord } from './workflowHistory'

export function ChatWorkflow({
  name,
  project,
  projects,
  startProject,
  open,
  close,
}: {
  name: string
  project?: Project
  projects: Project[]
  startProject: (id: string) => void
  open: (file: File, workflow: ReusedWorkflow) => void
  close: () => void
}) {
  const heading = useRef<HTMLElement>(null)
  const [items, setItems] = useState<WorkflowItem[]>()
  const [choice, choose] = useState<string>()
  const [saved, setSaved] = useState<SavedWorkflow>()
  const [error, fail] = useState('')
  const [retry, refresh] = useState(0)
  const id = project?.id
  const path = 'projects/' + id + '/artifacts'
  useEffect(() => {
    heading.current?.scrollIntoView({ block: 'start' })
    if (!id) return
    let live = true
    api<{ items: WorkflowItem[] }>(path)
      .then((data) => {
        if (!live) return
        const latest = latestTableWorkflows(data.items)
        setItems(latest)
        const exact = latest.filter((item) => item.title.toLowerCase() === name.toLowerCase())
        if (name && exact.length === 1) choose(exact[0].id)
      })
      .catch((e) => {
        if (live) fail(e.message)
      })
    return () => {
      live = false
    }
  }, [id, path, name, retry])
  const selected = items?.find((item) => item.id === choice)
  useEffect(() => {
    if (!selected || !id) return
    let live = true
    api<WorkflowRecord>(path + '/' + selected.id)
      .then((snapshot) => {
        if (!live) return
        if (snapshot.schemaVersion !== 'solvio.table-workflow.v1')
          throw Error('Unsupported workflow format.')
        setSaved({ item: selected, project: id, snapshot })
      })
      .catch((e) => {
        if (live) fail(e.message)
      })
    return () => {
      live = false
    }
  }, [selected, id, path])
  return (
    <section className="task-plan" aria-label="Saved table workflows" ref={heading}>
      <header>
        <strong>Saved table workflows {project && ' · ' + project.title}</strong>
        <button className="link" onClick={close}>
          Back to chat
        </button>
      </header>
      {!project ? (
        projects.length ? (
          <>
            <p>
              Choose where to start a new project chat. Only that project’s table workflows will be
              checked. The current conversation stays here.
            </p>
            {projects.map((p) => (
              <button key={p.id} className="subtle" onClick={() => startProject(p.id)}>
                Continue in {p.title}
              </button>
            ))}
          </>
        ) : (
          <p>
            No projects available. To create a reusable workflow, run a multi-step table analysis
            and choose Save workflow to project.
          </p>
        )
      ) : error ? (
        <p role="alert" className="notice">
          {error}{' '}
          <button
            className="link"
            onClick={() => {
              fail('')
              setItems(undefined)
              choose(undefined)
              setSaved(undefined)
              refresh((n) => n + 1)
            }}
          >
            Reload workflows
          </button>
        </p>
      ) : !items || (selected && !saved) ? (
        <p role="status">Loading saved workflows…</p>
      ) : saved ? (
        <>
          <h3>
            {saved.item.title} · v{saved.item.version}
          </h3>
          <button
            className="link"
            onClick={() => {
              choose(undefined)
              setSaved(undefined)
            }}
          >
            Choose another workflow
          </button>
          <WorkflowReview
            saved={saved}
            items={[saved.item]}
            open={({ file, projectWorkflow }) => {
              if (projectWorkflow) open(file, projectWorkflow)
            }}
          />
        </>
      ) : !items.length ? (
        <p>
          No table workflows saved here yet. After running a multi-step table analysis, choose Save
          workflow to project.
        </p>
      ) : (
        <>
          <p>
            {name
              ? 'Choose the intended workflow before attaching a file.'
              : 'Select a workflow to review its latest version with a public table.'}
          </p>
          {items.map((item) => (
            <button key={item.id} className="subtle" onClick={() => choose(item.id)}>
              {item.title} · v{item.version} · {item.rows} rows ·{' '}
              {new Date(item.created).toLocaleString()}
            </button>
          ))}
        </>
      )}
    </section>
  )
}
