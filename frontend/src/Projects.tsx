import { RecoveredChoices, type LinkRecovered } from './RecoveredResult'
import { SharedChats } from './SharedChats'
import type { Accepted } from './api'
import { IndependentScreening } from './IndependentScreening'
import { LiteratureWatches } from './LiteratureWatches'
import { ProjectArtifacts, type OpenArtifact } from './ProjectArtifacts'
import type { RepeatRequest } from './projectStudy'
import { StudyRecord, type AskAgain } from './StudyRecord'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import {
  ArrowUpRight,
  Radar,
  ChevronRight,
  Download,
  FilePenLine,
  Folder,
  FolderOpen,
  History,
  Library,
  ClipboardCheck,
  Layers,
  LockKeyhole,
  MessageSquare,
  MessagesSquare,
  NotebookPen,
  Plus,
  Settings2,
  Trash2,
  X,
} from 'lucide-react'
import { api, download } from './api'
import { referenceLine } from './publications'
import { references, type Reference } from './references'
import type { Project, ProjectDetail, Paper, ProjectNotes, Selection, Turn, Workspace } from './api'
import type { SearchRoute } from './LibrarySearch'
import { Modal } from './Dialogs'
import { exceedsContext, PaperList, ProjectLibrary } from './ProjectLibrary'

export function CreateProject({
  created,
  guest,
  lab,
}: {
  lab: Workspace['lab']
  created: (p: Project) => void
  guest: boolean
}) {
  const [restricted, setRestricted] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  return (
    <form
      className="stack"
      onSubmit={async (e) => {
        e.preventDefault()
        const title = new FormData(e.currentTarget).get('title')
        setPending(true)
        try {
          created(await api<Project>('projects', 'POST', { title, restricted }))
        } catch (e) {
          setError((e as Error).message)
          setPending(false)
        }
      }}
    >
      <label>
        Project name
        <input name="title" placeholder="e.g. Immunotherapy review" required maxLength={100} />
      </label>
      {lab?.role === 'owner' && (
        <label className="lock-project">
          <input
            type="checkbox"
            checked={restricted}
            onChange={(e) => setRestricted(e.target.checked)}
          />
          Start with owner access only
        </label>
      )}
      <div className="project-description">
        <LockKeyhole size={16} />
        <span>
          {restricted
            ? 'Add members later under Workspaces → Projects. '
            : lab
              ? 'Shared with all members of ' + lab.name + '. '
              : 'Private to your workspace. '}
          {guest
            ? 'Create an account to keep guest projects across devices.'
            : lab
              ? 'Chats are private by default.'
              : 'Group related chats, papers and notes here.'}
        </span>
      </div>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
      <button className="primary" disabled={pending}>
        <Folder />
        Create project
      </button>
    </form>
  )
}

export function useProject(id: string, withLibrary = true, sync = 0) {
  const [project, setProject] = useState<ProjectDetail>()
  const [error, setError] = useState('')
  async function refresh() {
    const data = await api<ProjectDetail>('projects/' + id + (withLibrary ? '' : '?library=0'))
    setProject(data)
    setError('')
  }
  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [id, withLibrary, sync])
  return { project, setProject, refresh, error }
}

function ContextPicker({
  linkRecovered,
  id,
  selection,
  apply,
  close,
}: {
  id: string
  linkRecovered?: LinkRecovered
  selection?: Selection
  apply: (s?: Selection) => void
  close: () => void
}) {
  const { project, error } = useProject(id)
  const [selected, choose] = useState<Paper[]>(selection?.papers || [])
  const [context, setContext] = useState<Partial<ProjectNotes>>(selection?.context || {})
  const current = selected.filter((p) => project?.papers.some((paper) => paper.id === p.id))
  const changed = selection && selection.revision !== project?.revision
  const valid = changed
    ? Object.fromEntries(
        Object.entries(context).filter(([key, v]) => v === project?.[key as keyof ProjectNotes]),
      )
    : context
  const count = current.length + Object.keys(valid).length
  const over = exceedsContext(current)
  return (
    <Modal title="Project context" close={close}>
      {!project ? (
        <p>{error || 'Loading project…'}</p>
      ) : (
        <>
          {linkRecovered && !count && <RecoveredChoices project={id} link={linkRecovered} />}
          <p>
            Selected notes, instructions and papers are copied into this chat for your next
            question. Solvio skips public searches.
          </p>
          {(['instructions', 'notes'] as const).map(
            (key) =>
              project[key] && (
                <div className="context-choice" key={key}>
                  <input
                    type="checkbox"
                    aria-label={'Include ' + key}
                    checked={!!valid[key]}
                    onChange={(e) => {
                      const next = { ...valid }
                      if (e.target.checked) next[key] = project[key]
                      else delete next[key]
                      setContext(next)
                    }}
                  />
                  <details>
                    <summary>{key === 'notes' ? 'Research notes' : 'Project instructions'}</summary>
                    <p>{project[key]}</p>
                  </details>
                </div>
              ),
          )}
          <h3 className="context-heading">Library · Choose up to 5</h3>
          <PaperList papers={project.papers} selected={current} choose={choose} />
          <div className="context-submit">
            {over && (
              <p className="notice">Select fewer documents to stay under 60,000 characters.</p>
            )}
            <button
              className="primary"
              disabled={over || (!selection && !count)}
              onClick={() =>
                apply(
                  count
                    ? { project: id, revision: project.revision, papers: current, context: valid }
                    : undefined,
                )
              }
            >
              {count
                ? 'Use selected context (' + count + ')'
                : selection
                  ? 'Clear context'
                  : 'Select context'}
            </button>
          </div>
        </>
      )}
    </Modal>
  )
}

export function ContextBar({
  linkRecovered,
  project,
  selection,
  apply,
  open,
  show,
  setShow,
  busy,
}: {
  project: Project
  linkRecovered?: LinkRecovered
  selection?: Selection
  apply: (s?: Selection) => void
  open?: () => void
  show: boolean
  setShow: (value: boolean) => void
  busy: boolean
}) {
  const count = selection?.papers.length || 0
  const label = [
    count ? count + ' record' + (count === 1 ? '' : 's') : '',
    selection?.context.instructions && 'Instructions',
    selection?.context.notes && 'Notes',
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="context-bar">
      {open && (
        <button onClick={open} title={'Open ' + project.title}>
          <FolderOpen size={16} />
          <span>{project.title}</span>
          <ChevronRight size={13} />
        </button>
      )}
      <button
        className={selection ? 'with-context' : ''}
        disabled={busy}
        onClick={() => setShow(true)}
      >
        <Plus size={15} />
        {label || 'Add project context'}
      </button>
      {selection && (
        <button title="Clear project context" disabled={busy} onClick={() => apply()}>
          <X size={16} />
        </button>
      )}
      {show && (
        <ContextPicker
          linkRecovered={linkRecovered}
          id={project.id}
          selection={selection}
          apply={(s) => {
            apply(s)
            setShow(false)
          }}
          close={() => setShow(false)}
        />
      )}
    </div>
  )
}

type Edit = 'settings' | 'delete' | 'notes'
function ProjectEditor({
  project,
  edit,
  close,
  updated,
  deleted,
}: {
  project: ProjectDetail
  edit: Edit
  close: () => void
  updated: (p: ProjectDetail) => void
  deleted?: () => void
}) {
  const [action, setAction] = useState(edit)
  const [error, setError] = useState('')
  const [dirty, setDirty] = useState(false)
  const [working, setWorking] = useState(false)
  const isDelete = action === 'delete'
  const notes = action === 'notes'
  const endpoint = 'projects/' + project.id
  function dismiss() {
    if (!working && (!dirty || window.confirm('Discard your unsaved changes?'))) close()
  }
  return (
    <Modal
      title={isDelete ? 'Delete project?' : notes ? 'Edit research notes' : 'Project settings'}
      close={dismiss}
    >
      <form
        className="stack"
        onChange={() => setDirty(true)}
        onSubmit={async (e) => {
          e.preventDefault()
          const changes = Object.fromEntries(new FormData(e.currentTarget))
          setWorking(true)
          try {
            if (isDelete) {
              await api(endpoint, 'DELETE')
              deleted?.()
            } else {
              const saved = await api<Project & { revision: number }>(endpoint, 'PATCH', {
                revision: project.revision,
                ...changes,
              })
              updated({ ...project, ...changes, ...saved })
            }
            close()
          } catch (e) {
            setError((e as Error).message)
            setWorking(false)
          }
        }}
      >
        {isDelete ? (
          <p>
            Delete “{project.title}”, its saved analyses, tables, library, instructions and notes
            permanently? Existing chat copies and saved sources will remain. Access restrictions on
            those chats will stay in effect.
          </p>
        ) : notes ? (
          <label>
            Notes · {project.title}
            <textarea
              name="notes"
              defaultValue={project.notes}
              rows={12}
              maxLength={20000}
              placeholder="Capture findings, citations and questions for follow-up…"
            />
          </label>
        ) : (
          <>
            <label>
              Project name
              <input name="title" required defaultValue={project.title} maxLength={100} />
            </label>
            <label>
              Project instructions
              <textarea
                name="instructions"
                defaultValue={project.instructions}
                rows={5}
                maxLength={2000}
                placeholder="e.g. Separate study design, population and limitations."
              />
            </label>
          </>
        )}
        {notes && project.notes.length > 20000 && (
          <small className="notice">
            The draft exceeds 20,000 characters. Shorten it before saving.
          </small>
        )}
        {!isDelete && (
          <small className="project-hint">
            {new URLSearchParams(location.search).has('lab')
              ? 'Everyone with project access can read these changes.'
              : 'Saved privately.'}{' '}
            Use Add project context to include {notes ? 'notes' : 'instructions'} in a question.
          </small>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <button disabled={working} className={isDelete ? 'danger' : 'primary'}>
          {isDelete ? 'Delete permanently' : notes ? 'Save notes' : 'Save settings'}
        </button>
        {action === 'settings' && deleted && (
          <button
            className="danger"
            disabled={working}
            type="button"
            onClick={() => setAction('delete')}
          >
            <Trash2 size={16} />
            Delete project
          </button>
        )}
      </form>
    </Modal>
  )
}

export function AnswerNote({
  id,
  turn,
  close,
  updated,
}: {
  id: string
  turn: Turn
  close: () => void
  updated: (p: Project) => void
}) {
  const { project, error } = useProject(id, false)
  if (!project)
    return (
      <Modal title="Add answer to project notes" close={close}>
        <p>{error || 'Loading notes…'}</p>
      </Modal>
    )
  const citations = turn.sources.map(referenceLine)
  const notes = [
    project.notes,
    '## ' + turn.question,
    'Solvio · ' + turn.model + ' · ' + turn.created,
    turn.answer,
    turn.notice,
    citations.join('\n'),
  ]
    .filter(Boolean)
    .join('\n\n')
  return (
    <ProjectEditor
      project={{ ...project, notes }}
      edit="notes"
      close={close}
      updated={(p) => updated({ id: p.id, title: p.title })}
    />
  )
}

export function ProjectPage({
  watchTarget,
  watchSync,
  onWatchChange,
  openArtifact,
  linkRecovered,
  showArtifacts,
  id,
  searchRoute,
  startShared,
  ws,
  composer,
  open,
  update,
  deleted,
  usePapers,
  askQuestion,
  repeatFinding,
}: {
  id: string
  ws: Workspace
  // Ask a question again with an earlier answer's files, or write it in the composer.
  askQuestion: (question: string, from?: AskAgain) => void
  repeatFinding: (request: RepeatRequest) => void
  openArtifact: OpenArtifact
  linkRecovered?: LinkRecovered
  watchTarget?: string
  watchSync: number
  onWatchChange: () => void
  showArtifacts: boolean
  startShared: (run: Accepted) => void
  searchRoute?: SearchRoute
  composer: ReactNode
  open: (id: string, run?: string) => void
  update: (p: Project) => void
  deleted: () => void
  usePapers: (s: Selection) => void
}) {
  const { project, setProject, refresh, error } = useProject(id, true, watchSync)
  const [tab, setTab] = useState(showArtifacts ? 'Artifacts' : watchTarget ? 'Watches' : 'Chats')
  const [edit, setEdit] = useState<Edit>()
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState('')
  async function exportData(format: 'ris' | 'markdown') {
    if (!project || exporting) return
    setExporting(true)
    setExportError('')
    const endpoint = 'projects/' + project.id + '/export'
    try {
      if (format === 'markdown') {
        const content = ws.lab
          ? (
              await api<{ markdown: string }>(endpoint, 'POST', {
                format,
                revision: project.revision,
              })
            ).markdown
          : '# ' + project.title + '\n\n' + project.notes
        download('solvio-notes.md', content)
      } else {
        const sources = ws.lab
          ? (
              await api<{ references: Reference[] }>(endpoint, 'POST', {
                format,
                papers: project.papers.map((p) => p.id),
              })
            ).references
          : project.papers.map((p) => p.source)
        references(sources, 'ris')
      }
    } catch (e) {
      setExportError((e as Error).message)
    } finally {
      setExporting(false)
    }
  }
  const editable = ws.lab?.role !== 'reader'
  const threads = ws.threads.filter((t) => t.project_id === id)
  if (!project)
    return (
      <div className="project-empty" role="status">
        {error || 'Opening project…'}
      </div>
    )
  const tabs = [
    { label: 'Chats', icon: MessageSquare, count: threads.length },
    ...(ws.lab ? [{ label: 'Shared chats', icon: MessagesSquare }] : []),
    ...(ws.generatedCode ? [{ label: 'Study record', icon: History }] : []),
    { label: 'Library', icon: Library, count: project.papers.length },
    { label: 'Notes', icon: NotebookPen },
    ...(ws.lab && editable ? [{ label: 'Screening', icon: ClipboardCheck }] : []),
    ...(ws.name
      ? [
          { label: 'Artifacts', icon: Layers },
          { label: 'Watches', icon: Radar, count: project.watchUnread || undefined },
        ]
      : []),
  ]
  return (
    <div className="project-page">
      <div className="project-inner">
        <div className="project-hero">
          <span className="folder-art">
            <FolderOpen size={27} />
          </span>
          <div>
            <small>
              <LockKeyhole size={12} />
              {ws.lab
                ? ws.lab.name +
                  (ws.projects.find((p) => p.id === id)?.restricted
                    ? ' · Restricted project'
                    : ' · Shared with the lab')
                : 'Private project'}
            </small>
            <h1>{project.title}</h1>
          </div>
          {editable && (
            <button className="icon" title="Project settings" onClick={() => setEdit('settings')}>
              <Settings2 size={20} />
            </button>
          )}
        </div>
        <div className="project-tabs">
          {tabs.map((t) => (
            <button key={t.label} aria-pressed={tab === t.label} onClick={() => setTab(t.label)}>
              <t.icon size={16} />
              {t.label}
              {t.count !== undefined && <small>{t.count}</small>}
            </button>
          ))}
        </div>
        {exportError && (
          <p className="notice" role="alert">
            {exportError}
          </p>
        )}
        {tab === 'Chats' ? (
          <>
            {composer}
            <h3 className="project-section">
              {ws.lab ? 'My private chats in this project' : 'Project chats'}
            </h3>
            {threads.map((t) => (
              <button key={t.id} className="project-chat" onClick={() => open(t.id)}>
                <MessageSquare size={17} />
                <span>{t.title}</span>
                <small>
                  {new Date(t.updated).toLocaleDateString(undefined, {
                    month: 'short',
                    day: 'numeric',
                  })}
                </small>
                <ArrowUpRight size={16} />
              </button>
            ))}
            {!threads.length && (
              <p className="project-hint">
                Ask a question above or move a chat here from its Manage chat menu.
              </p>
            )}
          </>
        ) : tab === 'Shared chats' && ws.lab ? (
          <SharedChats key={id} project={id} route={searchRoute} start={startShared} />
        ) : tab === 'Screening' && ws.lab && editable ? (
          <IndependentScreening
            key={id}
            project={id}
            owner={ws.lab.role === 'owner'}
            route={searchRoute}
            start={startShared}
            policy={
              ws.tools.some((t) => t.name === 'PubMed' && t.service === 'NCBI')
                ? ws.searchPolicy
                : undefined
            }
          />
        ) : tab === 'Study record' ? (
          <StudyRecord
            key={id}
            project={project}
            shared={!!ws.lab}
            editInstructions={editable ? () => setEdit('settings') : undefined}
            open={open}
            ask={
              editable
                ? (question, from) => {
                    askQuestion(question, from)
                    if (!from) setTab('Chats')
                  }
                : undefined
            }
            find={!!ws.publicDatasets && ws.tools.some((t) => t.name === 'GEO')}
            repeat={
              editable
                ? (request) => {
                    // The form takes the place of the message box, which is on that tab.
                    repeatFinding(request)
                    setTab('Chats')
                  }
                : undefined
            }
          />
        ) : tab === 'Watches' ? (
          <LiteratureWatches
            key={id}
            target={watchTarget}
            sync={watchSync}
            changed={onWatchChange}
            project={project}
            editable={editable}
            owner={!ws.lab || ws.lab.role === 'owner'}
            shared={!!ws.lab}
            refresh={refresh}
            count={(total) =>
              setProject((p) =>
                p?.id === id && p.watchUnread !== total ? { ...p, watchUnread: total } : p,
              )
            }
          />
        ) : tab === 'Artifacts' ? (
          <ProjectArtifacts
            key={id}
            id={id}
            canDelete={!ws.lab || ws.lab.role === 'owner'}
            open={openArtifact}
            linkRecovered={linkRecovered}
          />
        ) : tab === 'Library' ? (
          <ProjectLibrary
            editable={editable}
            route={searchRoute}
            project={project}
            saved={ws.bookmarks}
            refresh={refresh}
            exportLibrary={exporting ? undefined : () => exportData('ris')}
            ask={(papers) => {
              usePapers({ project: id, revision: project.revision, context: {}, papers })
              setTab('Chats')
            }}
          />
        ) : (
          <>
            <div className="row">
              <h3>{ws.lab ? 'Shared notes' : 'Research notes'}</h3>
              <div className="project-actions">
                {project.notes && (
                  <button
                    className="icon"
                    title="Download notes"
                    disabled={exporting}
                    onClick={() => exportData('markdown')}
                  >
                    <Download size={17} />
                  </button>
                )}
                {editable && (
                  <button className="subtle" onClick={() => setEdit('notes')}>
                    <FilePenLine />
                    {project.notes ? 'Edit notes' : 'Add notes'}
                  </button>
                )}
              </div>
            </div>
            {project.notes ? (
              <div className="project-notes">{project.notes}</div>
            ) : (
              <div className="project-empty">
                <NotebookPen size={25} />
                <b>Keep a research notebook</b>
                <p>
                  {ws.lab
                    ? 'Everyone with project access can read these notes.'
                    : 'Save findings and open questions here. You choose when to share them with the model.'}
                </p>
              </div>
            )}
          </>
        )}
        {edit && editable && (
          <ProjectEditor
            project={project}
            edit={edit}
            close={() => setEdit(undefined)}
            updated={(p) => {
              setProject(p)
              update({ id: p.id, title: p.title })
            }}
            deleted={!ws.lab || ws.lab.role === 'owner' ? deleted : undefined}
          />
        )}
      </div>
    </div>
  )
}
