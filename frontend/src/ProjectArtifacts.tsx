import type { MeasurementItem, MeasurementData } from './measurementData'
import { workflowTitle, type ProjectRecord, type ReusedSkill } from './skillHistory'
import { WorkflowReview, WorkflowEstimates } from './WorkflowReview'
import type { WorkflowItem, SavedWorkflow, ReusedWorkflow } from './workflowHistory'
import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, ChevronDown, ChevronUp, FolderPlus, Layers, Trash2 } from 'lucide-react'
import {
  RecoveredResult,
  isProjectFigure,
  type LinkRecovered,
  type RecoveredItem,
} from './RecoveredResult'
import { ProjectComparison } from './ProjectComparison'
import { api, download, type Workspace, type Project } from './api'
import { reopen, snapshot, type Artifact, type Saved, type Reopened } from './artifacts'
import { AnnDataHistory, loadSummary } from './SavedAnnData'
import type { AnnDataItem, Summary } from './anndataHistory'
import { operations } from './dataPlans'
import { Modal } from './Dialogs'
import type { FigureSettings, Result } from './replay'

const path = (id: string) => 'projects/' + id + '/artifacts'
export type SaveOptions = {
  reuseTable?: (file: File, workflow: ReusedWorkflow) => void
  ws: Workspace
  current?: string
  created: (project: Project) => void
}

type SaveProps = { options: SaveOptions; close: () => void } & (
  | {
      workflow: ProjectRecord
      base?: SavedWorkflow<ProjectRecord>
      done: (saved: SavedWorkflow<ProjectRecord>) => void
    }
  | {
      file: File
      result: Result
      figure: FigureSettings
      base?: Saved
      done: (saved: Saved) => void
    }
)

export function SaveAnalysis(props: SaveProps) {
  const { options, base, close } = props
  const workflow = 'workflow' in props ? props.workflow : undefined
  const { ws, current, created } = options
  const [project, setProject] = useState(base?.project || current || ws.projects[0]?.id || '')
  const [newTitle, setNewTitle] = useState('')
  const [separate, setSeparate] = useState(false)
  const [title, setTitle] = useState(
    base?.item.title ??
      ('workflow' in props
        ? workflowTitle(props.workflow)
        : ('points' in props.result
            ? props.result.report.yColumn.name
            : props.result.report.column.name) + ' analysis'
      ).slice(0, 100),
  )
  const [error, setError] = useState('')
  const [working, setWorking] = useState(false)
  const parent = !separate && base?.item
  const destination = ws.projects.find((p) => p.id === project)
  const label = parent
    ? 'Save version ' + (parent.version + 1)
    : workflow
      ? 'Save workflow'
      : 'Save analysis'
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
            const choice = parent ? { parent: parent.id } : { title: title.trim() }
            const data =
              'workflow' in props
                ? { kind: 'workflow', snapshot: props.workflow, ...choice }
                : snapshot(props.file, props.result, props.figure, choice)
            if (!id) {
              const target = await api<Project>('projects', 'POST', {
                title: newTitle.trim(),
              })
              created(target)
              setProject(target.id)
              id = target.id
            }
            if ('workflow' in props) {
              const item = await api<WorkflowItem>(path(id), 'POST', data)
              props.done({ project: id, item, snapshot: props.workflow })
            } else {
              const item = await api<Artifact>(path(id), 'POST', data)
              props.done({ project: id, item })
            }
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
          {workflow ? 'Workflow name' : 'Analysis name'}
          <input
            required
            disabled={working || !!parent}
            maxLength={100}
            value={parent ? parent.title : title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </label>
        <div className="save-disclosure">
          {'workflow' in props ? (
            <>
              <strong>
                {props.workflow.rows.toLocaleString()} rows ·{' '}
                {'steps' in props.workflow.plan
                  ? props.workflow.plan.steps.length + ' steps'
                  : workflowTitle(props.workflow)}
              </strong>
              <p>
                Save the selected headers, units, settings, fingerprints and aggregate results
                below. Check for sensitive names, small groups and unique values. Keep the original
                CSV or TSV for replay. No table rows or plotted points are uploaded.{' '}
                {'tested' in props.workflow &&
                  'Matrix assignments use column positions. Sample names and gene lists stay in the browser.'}
              </p>
              <WorkflowEstimates current={props.workflow} />
            </>
          ) : (
            <>
              <strong>
                {props.result.report.input.rows.toLocaleString()} rows ·{' '}
                {props.result.report.input.columns} columns
              </strong>
              <p>
                {parent
                  ? 'Reuse the full table on the server and save the new settings and results. Earlier versions stay available.'
                  : 'Upload the entire table, including unused columns, plus the settings and results to the Solvio server.'}
              </p>
            </>
          )}
          <p>
            {!ws.lab
              ? 'Private to your account.'
              : !project
                ? 'This new project will be visible to everyone in ' + ws.lab.name + '.'
                : destination?.restricted
                  ? 'Everyone with access to this restricted project can read this analysis.'
                  : 'Everyone with project access in ' +
                    ws.lab.name +
                    ' can read this analysis.'}{' '}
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

export type OpenArtifact = (data: {
  file: File
  reopened?: Reopened
  projectWorkflow?: ReusedWorkflow
  projectSkill?: ReusedSkill
}) => void

type Item = MeasurementItem | Artifact | AnnDataItem | WorkflowItem | RecoveredItem
function isWorkflow(item: Item): item is WorkflowItem {
  return (
    item.operation === 'workflow' ||
    item.operation === 'survival' ||
    item.operation === 'expression'
  )
}
function isAnnData(item: Item): item is AnnDataItem {
  return (
    item.operation === 'ad-summary' ||
    item.operation === 'ad-coverage' ||
    item.operation === 'ad-annotations'
  )
}

export function ProjectArtifacts({
  id,
  canDelete,
  linkRecovered,
  open,
}: {
  id: string
  canDelete: boolean
  linkRecovered?: LinkRecovered
  open: OpenArtifact
}) {
  const [items, setItems] = useState<Item[]>()
  const [expanded, setExpanded] = useState('')
  const [workflow, setWorkflow] = useState<SavedWorkflow<ProjectRecord>>()
  const [review, setReview] = useState<{ item: AnnDataItem; data: Summary }>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [remove, setRemove] = useState<Item>()
  const live = useRef(false)
  useEffect(() => {
    live.current = true
    api<{ items: Item[] }>(path(id))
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
  async function act(item: Item, deleting = false) {
    if (busy) return
    setError('')
    setBusy(item.id)
    const endpoint = path(id) + '/' + item.id
    try {
      if (deleting) {
        await api(endpoint, 'DELETE')
        setItems((list) => list?.filter((a) => a.series !== item.series))
      } else if (item.operation === 'nf-mean') {
        const input = await api<MeasurementData>(endpoint)
        download(
          'measurement-v' + item.version + '.json',
          JSON.stringify(input, null, 2),
          'application/json',
        )
      } else if (isProjectFigure(item)) {
        setExpanded((current) => (current === item.id ? '' : item.id))
      } else if (isWorkflow(item)) {
        const data = await api<ProjectRecord>(endpoint)
        if (live.current) setWorkflow({ project: id, item, snapshot: data })
      } else if (isAnnData(item)) {
        const data = await loadSummary(id, item)
        if (live.current) setReview({ item, data })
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
  const reviews = items?.filter(isAnnData) ?? []
  const grouped = new Map<string, Item[]>()
  for (const item of items || []) {
    const group = grouped.get(item.series) ?? []
    group.push(item)
    grouped.set(item.series, group)
  }
  function entry(item: Item) {
    const recovered = isProjectFigure(item)
    const showing = expanded === item.id
    return (
      <button
        className="artifact-open"
        disabled={!!busy}
        onClick={() => act(item)}
        key={item.id}
        aria-expanded={recovered ? showing : undefined}
      >
        <span>
          <strong>{item.title}</strong>
          <small>
            {item.operation === 'nf-mean' ? (
              <>
                Project measurement · v{item.version} · {item.rows} rows · Download input · Use
                /workflow in chat
              </>
            ) : item.operation === 'nfcore-limma' ? (
              <>
                Verified synthetic comparison · {item.rows} genes ·{' '}
                {new Date(item.created).toLocaleDateString()}
              </>
            ) : recovered ? (
              <>
                Recovered Slurm test · {item.rows} participants ·{' '}
                {new Date(item.created).toLocaleDateString()}
              </>
            ) : isAnnData(item) ? (
              <>
                AnnData ·{' '}
                {item.operation === 'ad-summary'
                  ? 'Donor summary'
                  : item.operation === 'ad-coverage'
                    ? 'Donor coverage'
                    : 'Annotation completeness'}{' '}
                · {item.rows.toLocaleString()} observations ·{' '}
                {new Date(item.created).toLocaleString()}
              </>
            ) : (
              <>
                v{item.version} ·{' '}
                {isWorkflow(item)
                  ? {
                      workflow: 'Table workflow',
                      expression: 'Differential expression',
                      survival: 'Kaplan–Meier survival',
                    }[item.operation]
                  : operations[item.operation]}{' '}
                · {item.rows.toLocaleString()} rows · {new Date(item.created).toLocaleDateString()}
              </>
            )}
          </small>
        </span>
        {busy === item.id ? (
          remove ? (
            'Deleting…'
          ) : (
            'Opening…'
          )
        ) : recovered ? (
          showing ? (
            <ChevronUp size={18} />
          ) : (
            <ChevronDown size={18} />
          )
        ) : (
          <ArrowUpRight size={18} />
        )}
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
          <p>Choose Save to project after running a supported analysis in Data Chat.</p>
        </div>
      ) : (
        items && (
          <p className="project-hint">
            {reviews.length > 0 && 'Open an AnnData review to see saved results or compare runs. '}
            {items.some(isWorkflow) &&
              'Open a workflow to compare saved runs or reuse its steps on another table. '}
            {items.some((a) => a.operation === 'slurm-bootstrap') &&
              'Open a recovered result to verify and download its figure. '}
            {items.some((a) => a.operation === 'nfcore-limma') &&
              'Open a comparison to explore the plot, download the results or link it to a private chat. '}
            {items.some((a) => !isWorkflow(a) && !isAnnData(a) && !isProjectFigure(a)) &&
              'Open a table version to verify the input and recalculate the results in your browser.'}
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
          {latest.operation === 'slurm-bootstrap' && expanded === latest.id && (
            <RecoveredResult project={id} artifact={latest.id} link={linkRecovered} />
          )}
          {latest.operation === 'nfcore-limma' && expanded === latest.id && (
            <ProjectComparison project={id} artifact={latest.id} link={linkRecovered} />
          )}
          {!!earlier.length && (
            <details>
              <summary>Earlier versions ({earlier.length})</summary>
              {earlier.map(entry)}
            </details>
          )}
        </div>
      ))}
      {workflow && (
        <WorkflowReview
          saved={workflow}
          items={(items ?? []).filter(
            (a): a is WorkflowItem => a.series === workflow.item.series && isWorkflow(a),
          )}
          open={open}
          close={() => setWorkflow(undefined)}
        />
      )}
      {review && (
        <AnnDataHistory
          {...review}
          project={id}
          items={reviews}
          close={() => setReview(undefined)}
        />
      )}
      {remove && (
        <Modal
          title="Delete saved analysis?"
          close={() => {
            if (!busy) setRemove(undefined)
          }}
        >
          <div className="stack">
            {remove.operation === 'nf-mean' ? (
              'Remove all saved inputs for this workflow? Chat summaries and histograms will remain. Individual trajectories will no longer load.'
            ) : remove.operation === 'nfcore-limma' ? (
              <p>
                Delete this project comparison for everyone? Linked charts and new follow-ups will
                stop working. Previous answers, private originals and downloaded files will remain.
              </p>
            ) : remove.operation === 'slurm-bootstrap' ? (
              <p>
                Delete the recovered summary and figure for everyone with project access? This
                cannot be undone.
              </p>
            ) : isWorkflow(remove) ? (
              <p>
                Delete “{remove.title}” and all {remove.version} saved workflow versions for
                everyone with access? This cannot be undone.
              </p>
            ) : isAnnData(remove) ? (
              <p>
                Delete the saved AnnData review “{remove.title}” and its aggregate results? This
                cannot be undone.
              </p>
            ) : (
              <p>
                Delete “{remove.title}”, its table and all {remove.version} saved{' '}
                {remove.version === 1 ? 'version' : 'versions'} for everyone with project access?
                This cannot be undone.
              </p>
            )}
            <button disabled={!!busy} className="danger" onClick={() => act(remove, true)}>
              Delete permanently
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
