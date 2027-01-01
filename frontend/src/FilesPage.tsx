import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  ChevronDown,
  ChevronRight,
  ChevronUp,
  Copy,
  Database,
  Dna,
  Download,
  Ellipsis,
  FileSpreadsheet,
  FileText,
  BookOpenText,
  Folder,
  FolderInput,
  FolderPlus,
  Image,
  MessageCircle,
  Pencil,
  Search,
  Table2,
  Trash2,
  Upload,
  UserRound,
  UsersRound,
  X,
} from 'lucide-react'
import { api, request, type Workspace } from './api'
import { Modal } from './Dialogs'
import {
  askProblem,
  filesIn,
  firstRows,
  foldersIn,
  kindOf,
  listed,
  sizeText,
  spaceLimit,
  subfolders,
  type Sort,
  usedBytes,
} from './fileSpaces'
import { isPicture } from './pictures'
import { isPdf, pagesText } from './paperFiles'
import { PdfPages } from './PdfPages'
import { alertLabels } from './publications'
import { CellsPreview, type CellsFile } from './CellsPreview'
import { FileOrigin } from './FileOrigin'
import { AddDataset, DatasetPanel, StudyCopies, refresh as refreshStudies } from './PublicDatasets'
import { collectionOf } from './geoStudies'
import { isCells, isKept, isSavedTable, keptProblem, MAX_BYTES } from './tableFiles'
import { isWorkbook } from './workbook'
import { libraryFile, MAX_READ, saveFile, type Entry, type Inventory, type Version } from './libraryInput'
import { uploadLibraryFiles } from './libraryUpload'
import { ownSpace, UploadList, uploads, useReceived } from './UploadList'
import './files-page.css'

type Gone = {
  id: string
  name: string
  project: string | null
  folder: string
  size: number
  until: string
  remove: boolean
}
type Dialog =
  | { kind: 'folder' }
  | { kind: 'renameFolder'; path: string }
  | { kind: 'rename' | 'describe' | 'copy'; file: Entry }
  | { kind: 'move'; files: Entry[] }
  | { kind: 'erase'; file: Gone }

const plural = (n: number, word: string) => n + ' ' + word + (n === 1 ? '' : 's')
const icons = { table: FileSpreadsheet, cells: Dna, figure: Image, paper: BookOpenText, other: FileText }

function Icon({ name }: { name: string }) {
  const Shape = icons[kindOf(name)]
  return (
    <span className="file-icon">
      <Shape size={18} aria-hidden="true" />
    </span>
  )
}

// A PDF without a description shows what Solvio read in it.
function about({ paper }: Entry) {
  if (!paper) return 'No description'
  if (paper.state === 'waiting') return 'Reading the PDF…'
  if (paper.problem) return 'Can’t be read. Open it to see why.'
  return [paper.citation?.title ?? paper.title, pagesText(paper.pages)].filter(Boolean).join(' · ')
}

function day(value: string) {
  const date = new Date(value)
  const now = new Date()
  if (date.toDateString() === now.toDateString()) return 'Today'
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    ...(date.getFullYear() === now.getFullYear() ? {} : { year: 'numeric' }),
  })
}

export function FilesPage({ ws, start, ask, compare, openChat, back }: {
  ws: Workspace
  // The file to show first.
  start?: string
  ask: (files: Entry[]) => void
  // Puts PDFs side by side in a table.
  compare?: (files: Entry[]) => void
  openChat: (chat: string, turn: string) => void
  back?: () => void
}) {
  const lab = ws.lab
  const [data, setData] = useState<Inventory>()
  const [error, setError] = useState('')
  const [project, setProject] = useState<string | null>(null)
  const [path, setPath] = useState('')
  const [gone, setGone] = useState<Gone[] | 'loading' | 'failed'>()
  const [query, setQuery] = useState('')
  const [kind, setKind] = useState('')
  const [sort, setSort] = useState<Sort>({ by: 'name', down: false })
  const [picked, setPicked] = useState<string[]>([])
  const [openId, setOpenId] = useState('')
  const [menu, setMenu] = useState('')
  const [dialog, setDialog] = useState<Dialog>()
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState<{ message: string; canStop: boolean }>()
  const [toast, setToast] = useState<{ text: string; undo?: () => void }>()
  const [dropping, setDropping] = useState(false)
  // A public study that is looked at before it is saved, and whether its number is being asked for.
  const [study, setStudy] = useState('')
  const [adding, setAdding] = useState(false)
  const stop = useRef(false)
  const live = useRef(true)
  const uploader = useRef<HTMLInputElement>(null)
  const replacer = useRef<HTMLInputElement>(null)

  const home = lab ? 'Lab files' : 'My files'
  const title = (id: string | null) =>
    id ? (ws.projects.find((p) => p.id === id)?.title ?? 'Project') : home
  const shown = data ? listed(data, { project, path, query, kind, sort }) : []
  const folders = data && !query.trim() && !kind ? subfolders(data, project, path) : []
  const opened = data?.files.find((f) => f.id === openId)
  const chosen = picked.flatMap((id) => data?.files.find((f) => f.id === id) ?? [])
  const problem = askProblem(chosen)
  // PDFs of one place can be compared in a table.
  const comparable =
    !!compare && !!ws.comparePapers && chosen.length > 1 && chosen.length <= ws.comparePapers.limit &&
    chosen.every((f) => isPdf(f.name)) &&
    new Set(chosen.map((f) => f.project).filter(Boolean)).size < 2
  const write = !!data?.write
  const trash = gone !== undefined
  // Counts the views, so that a slow answer doesn't replace a view that was opened later.
  const views = useRef(0)

  async function refresh() {
    try {
      const next = await api<Inventory>('files')
      if (live.current) setData(next)
      return next
    } catch (e) {
      if (live.current) setError((e as Error).message)
    }
  }
  // Show a file in its folder, with its details.
  function reveal(id: string, list = data) {
    const file = list?.files.find((f) => f.id === id)
    if (!file) return setError('That file is no longer here.')
    visit(file.project, file.folder)
    setOpenId(id)
  }
  useEffect(() => {
    live.current = true
    void refresh().then((next) => {
      if (start && next && live.current) reveal(start, next)
    })
    return () => {
      live.current = false
      stop.current = true
    }
  }, [])
  useEffect(() => {
    if (data?.uploads) uploads.adopt(data.uploads, ownSpace)
  }, [data])
  // A new PDF is read within seconds. Ask again until its pages and title are known.
  const reading = !!data?.files.some((f) => f.paper?.state === 'waiting')
  useEffect(() => {
    if (!reading || busy) return
    const timer = window.setTimeout(() => void refresh(), 2500)
    return () => window.clearTimeout(timer)
  }, [data, reading, busy])
  useReceived((next, name) => {
    setData(next)
    if (name) setToast({ text: name + ' is saved.' })
  })
  // A project can be deleted or closed to this person while the page is open.
  useEffect(() => {
    if (project && !ws.projects.some((p) => p.id === project)) visit(null)
  }, [ws.projects, project])
  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => setToast(undefined), 8000)
    return () => clearTimeout(timer)
  }, [toast])
  useEffect(() => {
    if (!menu) return
    const outside = (e: MouseEvent) => {
      if (!(e.target instanceof Element) || !e.target.closest('.file-actions')) setMenu('')
    }
    document.addEventListener('click', outside)
    return () => document.removeEventListener('click', outside)
  }, [menu])

  useEffect(() => {
    if (!study) return
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) setStudy('')
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [study])
  // Whether studies of the collection that a file came from can be looked up here.
  const offered = (f: Entry) => {
    const from = collectionOf(f.versions.find((v) => v.study)?.study ?? '')
    return !!from && !!ws.publicDatasets?.collections.includes(from)
  }

  const without = (id: string) =>
    setGone((list) => (Array.isArray(list) ? list.filter((f) => f.id !== id) : list))

  function visit(next: string | null, folder = '') {
    views.current++
    setProject(next)
    setPath(folder)
    setGone(undefined)
    setQuery('')
    setPicked([])
    setOpenId('')
    setStudy('')
    setMenu('')
    setError('')
    setToast(undefined)
  }

  // Each change returns the new list. A failure can mean that the list on screen is old.
  async function change(run: () => Promise<Inventory | void>, done?: { text: string; undo?: () => void }) {
    if (busy) return false
    setBusy(true)
    setError('')
    setMenu('')
    try {
      const next = await run()
      if (!live.current) return false
      if (next) setData(next)
      if (ws.publicDatasets) void refreshStudies()
      setToast(done)
      return true
    } catch (e) {
      if (live.current) {
        setError((e as Error).message)
        await refresh()
      }
      return false
    } finally {
      if (live.current) setBusy(false)
    }
  }

  const patch = (file: Entry, fields: object) =>
    api<Inventory>('files/' + file.id, 'PATCH', { previous: file.versions[0].id, ...fields })

  async function restore(files: { id: string }[]) {
    let next: Inventory | undefined
    for (const file of files) next = await api<Inventory>('files/deleted/' + file.id, 'POST')
    return next
  }

  function remove(files: Entry[]) {
    const removed: Entry[] = []
    const undo = () => void change(() => restore(removed), { text: 'Restored ' + label(removed) + '.' })
    void change(
      async () => {
        let next: Inventory | undefined
        for (const file of files) {
          next = await api<Inventory>('files/' + file.id, 'DELETE', { previous: file.versions[0].id })
          removed.push(file)
        }
        setPicked([])
        if (files.some((f) => f.id === openId)) setOpenId('')
        return next
      },
      {
        text:
          'Deleted ' + label(files) + '. You can restore ' + (files.length === 1 ? 'it' : 'them') +
          ' for ' + (data?.keepDeleted ?? 30) + ' days.',
        undo,
      },
    )
  }

  function removeFolder(folder: { path: string; name: string }) {
    const files = data ? filesIn(data, project, folder.path) : []
    const place = { project: project ?? (lab ? 'lab' : undefined), path: folder.path }
    void change(() => api<Inventory>('files/folders', 'DELETE', place), {
      text: 'Deleted ' + folder.name + (files.length ? ' and ' + plural(files.length, 'file') : '') + '.',
      undo: () =>
        void change(
          () => files.length ? restore(files) : api<Inventory>('files/folders', 'POST', place),
          { text: 'Restored ' + folder.name + '.' },
        ),
    })
  }

  async function upload(files: File[], previous?: Entry) {
    if (busy || !data || !files.length) return
    setBusy(true)
    setError('')
    setToast(undefined)
    stop.current = false
    try {
      const { saved, failures, remaining } = await uploadLibraryFiles({
        files,
        data,
        folder: previous ? previous.project : project,
        path: previous ? previous.folder : path,
        lab: !!lab,
        previous,
        stopped: () => stop.current,
        progress: (message, canStop) => live.current && setProgress({ message, canStop }),
        send: (form) => api<Inventory>('files', 'POST', form),
        saved: (next) => live.current && setData(next),
        background: uploads.add.bind(uploads),
      })
      if (!live.current) return
      if (failures.length) setError(failures.join('\n'))
      if (saved)
        setToast({
          text:
            (saved === 1 && files.length === 1
              ? files[0].name + (previous ? ' has a new version.' : ' is ready to use.')
              : saved + ' of ' + plural(files.length, 'file') + ' saved.') +
            (remaining ? ' ' + remaining + ' not started.' : ''),
        })
    } catch (e) {
      if (live.current) setError((e as Error).message)
    } finally {
      if (live.current) {
        setProgress(undefined)
        setBusy(false)
      }
    }
  }

  async function save(file: Entry, version: Version) {
    setMenu('')
    setError('')
    try {
      await saveFile(version, file.name)
    } catch (e) {
      if (live.current) setError((e as Error).message)
    }
  }

  async function showDeleted() {
    visit(project, path)
    const view = views.current
    setGone('loading')
    try {
      const { files } = await api<{ files: Gone[] }>('files/deleted')
      if (live.current && view === views.current) setGone(files)
    } catch (e) {
      if (!live.current || view !== views.current) return
      setGone('failed')
      setError((e as Error).message)
    }
  }

  const heading = (by: Sort['by'], text: string) => (
    <button
      type="button"
      aria-label={'Sort by ' + text.toLowerCase()}
      onClick={() => setSort({ by, down: sort.by === by && !sort.down })}
    >
      {text}
      {sort.by === by && (sort.down ? <ChevronDown size={13} /> : <ChevronUp size={13} />)}
    </button>
  )
  function actions(id: string, name: string, items: ReactNode) {
    return (
      <>
        <button
          type="button"
          className="icon"
          aria-label={'More for ' + name}
          aria-expanded={menu === id}
          onClick={() => setMenu(menu === id ? '' : id)}
        >
          <Ellipsis />
        </button>
        {menu === id && (
          <div
            className="file-menu"
            ref={(el) => {
              if (el && !el.contains(document.activeElement)) el.querySelector('button')?.focus()
            }}
            onKeyDown={(e) => {
              if (e.key !== 'Escape') return
              e.stopPropagation()
              const toggle = e.currentTarget.parentElement?.querySelector<HTMLElement>('[aria-expanded]')
              setMenu('')
              toggle?.focus()
            }}
          >
            {items}
          </div>
        )}
      </>
    )
  }
  const then = (next: Dialog) => {
    setMenu('')
    setDialog(next)
  }

  const main = ws.projects.slice(0, 4)
  const current = ws.projects.find((p) => p.id === project)
  const buttons = current && !main.includes(current) ? [...main.slice(0, 3), current] : main
  const others = ws.projects.filter((p) => !buttons.includes(p))
  const used = data ? usedBytes(data, project) : 0
  const most = data ? spaceLimit(data, project) : 1

  return (
    <div
      className="files-view"
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        e.stopPropagation()
        const allowed = write && !trash && !busy
        e.dataTransfer.dropEffect = allowed ? 'copy' : 'none'
        setDropping(allowed)
      }}
      onDragLeave={(e) => {
        if (!(e.relatedTarget instanceof Node) || !e.currentTarget.contains(e.relatedTarget)) setDropping(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        e.stopPropagation()
        setDropping(false)
        if (write && !trash) void upload([...e.dataTransfer.files])
      }}
    >
      <div className={'files-scroll' + (dropping ? ' dropping' : '')}>
        <div className="files-page">
          {back && (
            <button type="button" className="link" onClick={back}>
              Back to chat
            </button>
          )}
          <header>
            <div>
              <h1>Files</h1>
              <p>Keep your data here and use it in any chat by typing @.</p>
            </div>
            {write && !trash && (
              <>
                <button type="button" className="subtle" disabled={busy} onClick={() => setDialog({ kind: 'folder' })}>
                  <FolderPlus /> New folder
                </button>
                {ws.publicDatasets?.save && (
                  <button type="button" className="subtle" onClick={() => setAdding(true)}>
                    <Database /> Add public dataset
                  </button>
                )}
                <button type="button" className="primary" disabled={busy} onClick={() => uploader.current?.click()}>
                  <Upload /> Upload
                </button>
              </>
            )}
          </header>
          <input ref={uploader} type="file" multiple hidden aria-label="Upload files" onChange={(e) => {
            const files = [...(e.target.files ?? [])]
            e.target.value = ''
            void upload(files)
          }} />
          <input ref={replacer} type="file" hidden aria-label="Upload a new version" onChange={(e) => {
            const files = [...(e.target.files ?? [])]
            e.target.value = ''
            void upload(files, opened)
          }} />
          <div className="file-spaces" role="group" aria-label="Spaces">
            <button type="button" aria-pressed={!trash && !project} onClick={() => visit(null)}>
              {lab ? <UsersRound size={17} /> : <UserRound size={17} />} {home}
            </button>
            {buttons.map((p) => (
              <button type="button" key={p.id} aria-pressed={!trash && project === p.id} onClick={() => visit(p.id)}>
                <Folder size={17} /> <span>{p.title}</span>
              </button>
            ))}
            {!!others.length && (
              <select aria-label="More projects" value="" onChange={(e) => visit(e.target.value)}>
                <option value="" disabled>
                  More projects
                </option>
                {others.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.title}
                  </option>
                ))}
              </select>
            )}
            <button type="button" aria-pressed={trash} onClick={() => void showDeleted()}>
              <Trash2 size={17} /> Recently deleted
            </button>
          </div>
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
          {trash ? (
            <Deleted
              files={gone}
              keep={data?.keepDeleted ?? 30}
              title={title}
              write={write}
              busy={busy}
              restore={(file) =>
                void change(
                  async () => {
                    const next = await restore([file])
                    without(file.id)
                    return next
                  },
                  { text: file.name + ' is back in ' + title(file.project) + '.' },
                )
              }
              erase={(file) => setDialog({ kind: 'erase', file })}
            />
          ) : !data ? (
            !error && <p role="status">Loading files…</p>
          ) : (
            <>
              <div className="file-usage">
                <span>
                  {project
                    ? lab ? 'Lab members with access to this project can use these.' : 'Your private project.'
                    : lab ? 'Everyone in ' + lab.name + ' can use these.' : 'Only you can see these.'}
                  {!write && ' You can read and download.'}
                </span>
                <span className="file-bar" aria-hidden="true">
                  <i style={{ width: Math.min(100, Math.max(used ? 2 : 0, (used / most) * 100)) + '%' }} />
                </span>
                <span title="Earlier versions, recently deleted files and unfinished uploads count too.">
                  {sizeText(used)} of {sizeText(most)} used
                </span>
              </div>
              <div className="file-tools">
                <label>
                  <Search size={17} aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Search files"
                    placeholder="Search names, descriptions and columns"
                    value={query}
                    onChange={(e) => {
                      setQuery(e.target.value)
                      setPicked([])
                    }}
                  />
                </label>
                <select aria-label="Kind of file" value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="">All kinds</option>
                  <option value="table">Tables</option>
                  <option value="cells">Single-cell</option>
                  <option value="figure">Figures</option>
                  <option value="paper">PDFs</option>
                  <option value="other">Other</option>
                </select>
              </div>
              {progress && (
                <div className="file-progress" role="status">
                  <span>{progress.message}</span>
                  {progress.canStop && (
                    <button type="button" className="link" onClick={() => {
                      stop.current = true
                      setProgress({ message: 'Stopping after this file…', canStop: false })
                    }}>
                      Stop after this file
                    </button>
                  )}
                </div>
              )}
              <UploadList title={title} report={setError} />
              <StudyCopies ws={ws} changed={() => void refresh()} />
              {path && !query.trim() && (
                <div className="file-crumbs" role="navigation" aria-label="Folder">
                  <button type="button" className="link" onClick={() => visit(project)}>
                    {title(project)}
                  </button>
                  {path.split('/').map((name, i, all) => (
                    <span key={i}>
                      <ChevronRight size={15} aria-hidden="true" />
                      {i === all.length - 1 ? (
                        <b aria-current="location">{name}</b>
                      ) : (
                        <button type="button" className="link" onClick={() => visit(project, all.slice(0, i + 1).join('/'))}>
                          {name}
                        </button>
                      )}
                    </span>
                  ))}
                </div>
              )}
              {!shown.length && !folders.length ? (
                <div className="file-list file-empty">
                  <b>
                    {query.trim()
                      ? 'No files match “' + query.trim() + '”'
                      : kind ? 'No files of this kind here' : 'Nothing here yet'}
                  </b>
                  {query.trim()
                    ? 'Search looks at names, descriptions and column names in every space you can see.'
                    : write
                      ? 'Drop files here or choose Upload. Each file can have up to ' + sizeText(data.maxSize) + '.'
                      : 'Files that others add will appear here.'}
                </div>
              ) : (
                <div className="file-list">
                  <div className="file-row file-head">
                    <span />
                    {heading('name', 'Name')}
                    {heading('size', 'Size')}
                    {heading('changed', 'Changed')}
                    {heading('added', 'Added by')}
                    <span />
                  </div>
                  {folders.map((f) => (
                    <div className="file-row" key={f.path}>
                      <span />
                      <button type="button" className="file-name" onClick={() => visit(project, f.path)}>
                        <span className="file-icon">
                          <Folder size={18} aria-hidden="true" />
                        </span>
                        <span>
                          <b>{f.name}</b>
                          <small>{plural(f.count, 'file')}</small>
                        </span>
                      </button>
                      <span className="file-actions">
                        {write && actions('folder:' + f.path, f.name, <>
                          <button type="button" onClick={() => then({ kind: 'renameFolder', path: f.path })}>
                            <Pencil size={16} /> Rename
                          </button>
                          {filesIn(data, project, f.path).every((x) => x.remove) && (
                            <button type="button" className="danger-text" onClick={() => removeFolder(f)}>
                              <Trash2 size={16} /> Delete
                            </button>
                          )}
                        </>)}
                      </span>
                    </div>
                  ))}
                  {shown.map((f) => (
                    <div className={'file-row' + (picked.includes(f.id) ? ' picked' : '')} key={f.id}>
                      <input
                        type="checkbox"
                        aria-label={'Select ' + f.name}
                        checked={picked.includes(f.id)}
                        onChange={(e) =>
                          setPicked(e.target.checked ? [...picked, f.id] : picked.filter((id) => id !== f.id))
                        }
                      />
                      <button type="button" className="file-name" onClick={() => {
                        setStudy('')
                        setOpenId(f.id)
                      }}>
                        <Icon name={f.name} />
                        <span>
                          <b title={f.name}>{f.name}</b>
                          <small>
                            {query.trim() && [title(f.project), f.folder].filter(Boolean).join(' / ') + ' · '}
                            <span className="file-phone">{sizeText(f.versions[0].size)} · </span>
                            {f.description || about(f)}
                          </small>
                        </span>
                      </button>
                      <span className="file-cell">{sizeText(f.versions[0].size)}</span>
                      <span className="file-cell">{day(f.versions[0].created)}</span>
                      <span className="file-cell">{f.by === ws.name ? 'You' : (f.by ?? 'Former member')}</span>
                      <span className="file-actions">
                        <button
                          type="button"
                          className="icon"
                          aria-label={'Ask about ' + f.name}
                          title="Ask about this file"
                          onClick={() => ask([f])}
                        >
                          <MessageCircle />
                        </button>
                        {actions(f.id, f.name, <>
                          <button type="button" onClick={() => void save(f, f.versions[0])}>
                            <Download size={16} /> Download
                          </button>
                          {write && <>
                            <button type="button" onClick={() => then({ kind: 'rename', file: f })}>
                              <Pencil size={16} /> Rename
                            </button>
                            <button type="button" onClick={() => then({ kind: 'move', files: [f] })}>
                              <FolderInput size={16} /> Move
                            </button>
                          </>}
                          <button type="button" onClick={() => then({ kind: 'copy', file: f })}>
                            <Copy size={16} /> Copy to another space
                          </button>
                          {f.remove && (
                            <button type="button" className="danger-text" onClick={() => remove([f])}>
                              <Trash2 size={16} /> Delete
                            </button>
                          )}
                        </>)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
              {!!chosen.length && (
                <div className="file-picked" role="region" aria-label="Selected files">
                  <b>{chosen.length} selected</b>
                  <button type="button" className="primary" disabled={!!problem} onClick={() => ask(chosen)}>
                    <MessageCircle /> Ask about {chosen.length === 1 ? 'this file' : 'these files'}
                  </button>
                  {comparable && (
                    <button type="button" className="subtle" onClick={() => compare!(chosen)}>
                      <Table2 /> Compare {chosen.length} papers
                    </button>
                  )}
                  {write && new Set(chosen.map((f) => f.project)).size === 1 && (
                    <button type="button" className="subtle" disabled={busy} onClick={() => setDialog({ kind: 'move', files: chosen })}>
                      <FolderInput /> Move
                    </button>
                  )}
                  {chosen.every((f) => f.remove) && (
                    <button type="button" className="subtle" disabled={busy} onClick={() => remove(chosen)}>
                      <Trash2 /> Delete
                    </button>
                  )}
                  <button type="button" className="link" onClick={() => setPicked([])}>
                    Clear
                  </button>
                  {problem && !comparable && <small>{problem}</small>}
                </div>
              )}
            </>
          )}
        </div>
      </div>
      {study && (
        <DatasetPanel
          accession={study}
          ws={ws}
          project={project}
          write={write}
          ask={ask}
          openFile={(id) => {
            setStudy('')
            void refresh().then((next) => next && reveal(id, next))
          }}
          close={() => setStudy('')}
        />
      )}
      {adding && (
        <AddDataset
          from={ws.publicDatasets?.collections ?? []}
          close={() => setAdding(false)}
          look={(accession) => {
            setAdding(false)
            setOpenId('')
            setStudy(accession)
          }}
        />
      )}
      {opened && !study && (
        <Details
          key={opened.id}
          file={opened}
          place={[title(opened.project), opened.folder].filter(Boolean).join(' / ')}
          mine={opened.by === ws.name}
          worker={ws.generatedCode?.enabled ? ws.generatedCode : undefined}
          write={write}
          busy={busy}
          close={() => setOpenId('')}
          show={reveal}
          openChat={openChat}
          showStudy={offered(opened) ? setStudy : undefined}
          renew={write && ws.publicDatasets?.save && offered(opened) ? {
            project: opened.project ?? (lab ? 'lab' : null), folder: opened.folder ?? '',
          } : undefined}
          ask={() => ask([opened])}
          save={(version) => void save(opened, version)}
          describe={() => setDialog({ kind: 'describe', file: opened })}
          replace={() => replacer.current?.click()}
        />
      )}
      {toast && (
        <div className="file-toast" role="status">
          <span>{toast.text}</span>
          {toast.undo && (
            <button type="button" onClick={() => {
              setToast(undefined)
              toast.undo!()
            }}>
              Undo
            </button>
          )}
        </div>
      )}
      {dialog && data && (
        <Ask
          key={dialog.kind}
          dialog={dialog}
          data={data}
          ws={ws}
          project={project}
          path={path}
          title={title}
          busy={busy}
          error={error}
          close={() => {
            setDialog(undefined)
            setError('')
          }}
          submit={async (value, target) => {
            const here = { project: project ?? (lab ? 'lab' : undefined) }
            const up = (from: string) => from.split('/').slice(0, -1)
            const saved =
              dialog.kind === 'folder'
                ? await change(async () => {
                    const next = [path, value].filter(Boolean).join('/')
                    const list = await api<Inventory>('files/folders', 'POST', { ...here, path: next })
                    visit(project, next)
                    return list
                  })
                : dialog.kind === 'renameFolder'
                  ? await change(() => api<Inventory>('files/folders', 'PATCH', {
                      ...here, path: dialog.path, to: [...up(dialog.path), value].join('/'),
                    }))
                  : dialog.kind === 'rename'
                    ? value === dialog.file.name || (await change(() => patch(dialog.file, { name: value })))
                    : dialog.kind === 'describe'
                      ? await change(() => patch(dialog.file, {
                          description: value, previousDescription: dialog.file.description ?? '',
                        }))
                      : dialog.kind === 'move'
                        ? await change(async () => {
                            let next: Inventory | undefined
                            for (const f of dialog.files)
                              if ((f.folder ?? '') !== value) next = await patch(f, { folder: value })
                            setPicked([])
                            return next
                          }, { text: 'Moved to ' + (value || title(dialog.files[0].project)) + '.' })
                        : dialog.kind === 'copy'
                          ? await change(async () => {
                              await api('files/versions/' + dialog.file.versions[0].id + '/copy', 'POST', target)
                              return api<Inventory>('files')
                            }, { text: 'Copied to ' + target!.label + '.' })
                          : await change(async () => {
                              await api('files/deleted/' + dialog.file.id, 'DELETE')
                              without(dialog.file.id)
                            }, { text: dialog.file.name + ' was deleted forever.' })
            if (saved) setDialog(undefined)
          }}
        />
      )}
    </div>
  )
}

function label(files: { name: string }[]) {
  return files.length === 1 ? files[0].name : plural(files.length, 'file')
}

function Deleted({ files, keep, title, write, busy, restore, erase }: {
  files: Gone[] | 'loading' | 'failed'
  keep: number
  title: (project: string | null) => string
  write: boolean
  busy: boolean
  restore: (file: Gone) => void
  erase: (file: Gone) => void
}) {
  return (
    <>
      <p className="file-intro">
        Deleted files stay here for {keep} days. Saved answers keep their results, but can’t be run again without the
        file.
      </p>
      {files === 'loading' ? (
        <p role="status">Loading…</p>
      ) : files === 'failed' ? null : files.length ? (
        <div className="file-list">
          {files.map((f) => {
            const days = Math.max(1, Math.ceil((Date.parse(f.until) - Date.now()) / 86_400_000))
            return (
              <div className="file-row file-gone" key={f.id}>
                <span className="file-name">
                  <Icon name={f.name} />
                  <span>
                    <b>{f.name}</b>
                    <small>
                      {[title(f.project), f.folder].filter(Boolean).join(' / ')} · {sizeText(f.size)} ·{' '}
                      {plural(days, 'day')} left
                    </small>
                  </span>
                </span>
                {write && f.remove && (
                  <span className="file-actions">
                    <button type="button" className="link" disabled={busy} onClick={() => restore(f)}>
                      Restore
                    </button>
                    <button type="button" className="link danger-text" disabled={busy} onClick={() => erase(f)}>
                      Delete forever
                    </button>
                  </span>
                )}
              </div>
            )
          })}
        </div>
      ) : (
        <div className="file-list file-empty">
          <b>Nothing deleted</b>
          Files that are deleted can be restored from here.
        </div>
      )}
    </>
  )
}

// Who can read a file that is not simply sent along with a question.
function reading({ name, paper }: Entry, size: number, worker?: { space: number; cells: number }) {
  if (isPicture(name))
    return size > 50 * MiB
      ? 'Models get pictures up to 50 MiB. Save a smaller copy to ask about this one.'
      : 'When you ask about this picture, the model that you choose gets a copy. It must be a model that can see pictures.'
  if (isPdf(name))
    return paper && paper.state !== 'failed'
      ? 'When you ask about this PDF, the model that you choose gets its text. You can name up to five PDFs in one question.'
      : undefined
  if (isSavedTable(name) && !isWorkbook(name) && isKept({ name, size }) && worker)
    return (
      keptProblem([{ name, size }], worker) ??
      'Ask about this file in chat, and a program reads it on a worker. The worker keeps a copy until the file is deleted here or goes unused for 14 days.'
    )
  if (isCells(name))
    return 'You can keep this file here, share it and download it. Questions about it need a worker that can run programs.'
  if (size > MAX_READ) return 'This file is too large to analyze in Solvio. You can keep it here, share it and download it.'
  if (size > MAX_BYTES)
    return 'Programs written by a model can’t read this file, because it is larger than 50 MB. Some built-in analyses can.'
}

function Details({ file, place, mine, worker, write, busy, close, show, openChat, showStudy, renew, ask, save, describe, replace }: {
  file: Entry
  place: string
  mine: boolean
  // The bytes of files that a worker can keep, if programs can run here.
  worker?: { space: number; cells: number }
  write: boolean
  busy: boolean
  close: () => void
  show: (file: string) => void
  openChat: (chat: string, turn: string) => void
  showStudy?: (accession: string) => void
  // Where a newer version of a public study goes.
  renew?: { project: string | null; folder: string }
  ask: () => void
  save: (version: Version) => void
  describe: () => void
  replace: () => void
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const before = document.activeElement
    heading.current?.focus()
    return () => {
      if (before instanceof HTMLElement && before.isConnected) before.focus()
    }
  }, [])
  // After a dialog closes, the focus can be outside this panel.
  const leave = useRef(close)
  leave.current = close
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !e.defaultPrevented && !document.querySelector('dialog[open]')) leave.current()
    }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [])
  const latest = file.versions[0]
  // The newest version from a chat or a public study. A later one can be an upload.
  const [traced, trace] = useState('')
  const origin = file.versions.find((v) => v.id === traced) ?? file.versions.find((v) => v.made || v.study)
  const note = reading(file, latest.size, worker)
  return (
    <aside className="file-detail" role="dialog" aria-label={file.name}>
      <header>
        <Icon name={file.name} />
        <div>
          <h2 ref={heading} tabIndex={-1}>
            {file.name}
          </h2>
          <small>
            {place} · {sizeText(latest.size)}
          </small>
        </div>
        <button type="button" className="icon" aria-label="Close" onClick={close}>
          <X />
        </button>
      </header>
      <div className="file-go">
        <button type="button" className="primary" onClick={ask}>
          <MessageCircle /> Ask about this file
        </button>
        <button type="button" className="subtle" onClick={() => save(latest)}>
          <Download /> Download
        </button>
      </div>
      {note && <p className="muted file-note">{note}</p>}
      <section>
        <h3>Description</h3>
        <p>
          {file.description || <span className="muted">None yet.</span>}{' '}
          {write && (
            <button type="button" className="link" onClick={describe}>
              Edit
            </button>
          )}
        </p>
      </section>
      {isPdf(file.name) ? (
        <>
          <PaperFacts file={file} />
          <section>
            <h3>Pages</h3>
            <div className="file-pages">
              <PdfPages key={latest.id} version={latest.id} />
            </div>
          </section>
        </>
      ) : (
        <Preview key={latest.id} file={file} />
      )}
      {origin && (
        <FileOrigin
          // The next version of a study keeps the message that it was found.
          key={'from' + (origin.study ? 'study' : origin.id)}
          version={origin}
          current={origin === latest}
          show={show}
          openChat={openChat}
          showStudy={showStudy}
          place={renew}
        />
      )}
      {!!file.columns?.length && (
        <section>
          <h3>Columns</h3>
          <div className="file-tags">
            {file.columns.map((c) => (
              <span key={c}>{c}</span>
            ))}
          </div>
        </section>
      )}
      <section>
        <h3>In chat</h3>
        <code>{file.mention}</code>
      </section>
      <section>
        <h3>Versions</h3>
        {file.versions.map((v, i) => (
          <div className="file-version" key={v.id}>
            <span>
              Version {v.number}
              {i === 0 && ' · current'}
              {v.release && ' · ' + v.release}
              <small>
                {day(v.created)} · {sizeText(v.size)}
                {i === 0 && file.by && ' · ' + (mine ? 'You' : file.by)}
              </small>
            </span>
            {(v.made || v.study) && v !== origin && (
              <button
                type="button"
                className="link"
                aria-label={'Where version ' + v.number + ' came from'}
                onClick={() => trace(v.id)}
              >
                Where it came from
              </button>
            )}
            <button type="button" className="link" aria-label={'Download version ' + v.number} onClick={() => save(v)}>
              Download
            </button>
          </div>
        ))}
        {write && (
          <button type="button" className="link" disabled={busy} onClick={replace}>
            Upload a new version
          </button>
        )}
      </section>
    </aside>
  )
}

// What Solvio read in a PDF, with the citation and notices from PubMed.
function PaperFacts({ file }: { file: Entry }) {
  const paper = file.paper
  if (!paper) return null
  const cited = paper.citation
  return (
    <section>
      <h3>Paper</h3>
      {paper.state === 'waiting' ? (
        <p role="status">Reading the PDF…</p>
      ) : paper.problem ? (
        <p className="notice">{paper.problem}</p>
      ) : (
        <>
          <p>
            <b>{cited?.title ?? paper.title}</b>
          </p>
          <p className="muted">
            {[cited?.authors, cited?.detail, pagesText(paper.pages)].filter(Boolean).join(' · ')}
          </p>
          {cited?.publicationAlerts?.map((alert) => (
            <p className="notice" key={alert.kind}>
              {alertLabels[alert.kind]}
            </p>
          ))}
          {cited?.url ? (
            <a className="link" target="_blank" rel="noreferrer" href={cited.url}>
              Open in PubMed
            </a>
          ) : (
            paper.doi && (
              <a className="link" target="_blank" rel="noreferrer" href={'https://doi.org/' + encodeURI(paper.doi)}>
                DOI {paper.doi}
              </a>
            )
          )}
        </>
      )}
    </section>
  )
}

type Shown =
  | { kind: 'table'; columns: string[]; rows: string[][]; more: boolean }
  | { kind: 'text'; text: string; more: boolean }
  | { kind: 'image'; image: ImageBitmap }
  | { kind: 'sheets'; sheets: { name: string; rows: number; table: string[][] }[] }
  | ({ kind: 'cells' } & CellsFile)
  // A worker opens this file, or will once it is asked to.
  | { kind: 'reading'; stage: string }
  | { kind: 'unread' }
  | { kind: null; why?: string; again?: boolean }
const MiB = 1024 ** 2

async function look(file: Entry): Promise<Shown> {
  const version = file.versions[0]
  if (isPicture(file.name)) {
    // The copy that a model would get. A browser can't open every format.
    const copy = await request('files/versions/' + version.id + '/picture')
    return { kind: 'image', image: await createImageBitmap(await copy.blob()) }
  }
  if (/\.xls[xm]$/i.test(file.name)) {
    if (version.size > 10 * MiB) return { kind: null, why: 'This workbook is too large to show here.' }
    const { readWorkbook } = await import('./workbook')
    const { sheets } = await readWorkbook(await libraryFile(version, file.name))
    return {
      kind: 'sheets',
      sheets: await Promise.all(sheets.slice(0, 12).map(async (s) => ({
        name: s.sheet,
        rows: s.rows,
        table: firstRows(await s.file.slice(0, 128 * 1024).text(), 21, s.file.name.endsWith('.tsv') ? '\t' : ','),
      }))),
    }
  }
  return api<Shown>('files/versions/' + version.id + '/preview')
}

function Preview({ file }: { file: Entry }) {
  const [shown, setShown] = useState<Shown>()
  const [sheet, setSheet] = useState(0)
  const [tries, setTries] = useState(0)
  useEffect(() => {
    let live = true
    let timer = 0
    const ask = () => api<Shown>('files/versions/' + file.versions[0].id + '/preview', 'POST')
    async function next(first: boolean) {
      let found: Shown
      try {
        found = first && tries ? await ask() : await look(file)
        if (found.kind === 'unread') found = await ask()
      } catch (e) {
        found = { kind: null, why: (e as Error).message }
      }
      if (!live) return
      setShown(found)
      if (found.kind === 'reading') timer = window.setTimeout(() => void next(false), 2500)
    }
    void next(true)
    return () => {
      live = false
      window.clearTimeout(timer)
    }
  }, [tries])
  const open = shown?.kind === 'sheets' ? shown.sheets[sheet] : undefined
  const table =
    shown?.kind === 'table'
      ? { columns: shown.columns, rows: shown.rows }
      : open && { columns: open.table[0] ?? [], rows: open.table.slice(1) }
  return (
    <section>
      <h3>
        {!table
          ? shown?.kind === 'cells' ? 'Cells' : 'Preview'
          : open
            ? open.rows > table.rows.length ? 'First rows of ' + open.rows.toLocaleString() : 'All rows'
            : shown?.kind === 'table' && shown.more ? 'First rows' : 'All rows'}
      </h3>
      {!shown && <p role="status">Opening the preview…</p>}
      {shown?.kind === 'reading' && (
        <p role="status">{shown.stage}… You can leave this page. The result is kept with the file.</p>
      )}
      {shown?.kind === 'cells' && <CellsPreview file={shown} />}
      {shown?.kind === 'sheets' && shown.sheets.length > 1 && (
        <select aria-label="Sheet" value={sheet} onChange={(e) => setSheet(+e.target.value)}>
          {shown.sheets.map((s, i) => (
            <option key={i} value={i}>
              {s.name}
            </option>
          ))}
        </select>
      )}
      {table && (
        <div className="file-table" tabIndex={0} role="region" aria-label="Table preview">
          <table>
            <thead>
              <tr>
                {table.columns.map((c, i) => (
                  <th key={i}>{c}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((cell, j) => (
                    <td key={j} className={/^-?[\d.,]+(?:e-?\d+)?%?$/i.test(cell) ? 'number' : undefined}>
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {shown?.kind === 'text' && (
        <pre tabIndex={0}>
          {shown.text}
          {shown.more && '\n…'}
        </pre>
      )}
      {shown?.kind === 'image' && (
        // The page's security policy allows no local image addresses, so draw the picture.
        <canvas
          role="img"
          aria-label={file.description || file.name}
          width={shown.image.width}
          height={shown.image.height}
          ref={(el) => el?.getContext('2d')?.drawImage(shown.image, 0, 0)}
        />
      )}
      {shown?.kind === null && (
        <p className="muted">
          {shown.why ??
            (isSavedTable(file.name)
              ? 'There is no preview for this kind of table.'
              : 'There is no preview for this kind of file. You can store, share and download it.')}{' '}
          {shown.again && (
            <button type="button" className="link" onClick={() => setTries(tries + 1)}>
              Try again
            </button>
          )}
        </p>
      )}
    </section>
  )
}

type Target = { lab?: string; project?: string; folder: string; label: string }

function targets(file: Entry, data: Inventory, ws: Workspace, title: (project: string | null) => string) {
  const found: Target[] = []
  const lab = ws.lab?.id
  if (data.write)
    for (const id of [null, ...ws.projects.map((p) => p.id)])
      if (id !== file.project)
        for (const folder of ['', ...foldersIn(data, id)])
          found.push({
            lab, project: id ?? (lab ? 'lab' : undefined), folder,
            label: [title(id), folder].filter(Boolean).join(' / '),
          })
  if (lab) found.push({ folder: '', label: 'My files' })
  for (const other of ws.labs)
    if (other.id !== lab) found.push({ lab: other.id, project: 'lab', folder: '', label: other.name + ' lab files' })
  return found
}

function Ask({ dialog, data, ws, project, path, title, busy, error, close, submit }: {
  dialog: Dialog
  data: Inventory
  ws: Workspace
  project: string | null
  path: string
  title: (project: string | null) => string
  busy: boolean
  error: string
  close: () => void
  submit: (value: string, target?: Target) => Promise<void>
}) {
  const places = dialog.kind === 'copy' ? targets(dialog.file, data, ws, title) : []
  const [value, setValue] = useState(
    dialog.kind === 'rename' ? dialog.file.name
      : dialog.kind === 'describe' ? (dialog.file.description ?? '')
        : dialog.kind === 'renameFolder' ? dialog.path.split('/').at(-1)!
          : dialog.kind === 'move' ? (dialog.files[0].folder ?? '')
            : dialog.kind === 'copy' ? '0' : '',
  )
  const wording = {
    folder: ['New folder', 'Create'],
    renameFolder: ['Rename folder', 'Rename'],
    rename: ['Rename', 'Rename'],
    describe: ['Description', 'Save'],
    move: ['Move ' + (dialog.kind === 'move' ? label(dialog.files) : ''), 'Move'],
    copy: ['Copy ' + (dialog.kind === 'copy' ? dialog.file.name : ''), 'Copy'],
    erase: ['Delete ' + (dialog.kind === 'erase' ? dialog.file.name : '') + ' forever?', 'Delete forever'],
  }[dialog.kind]
  const send = (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    void submit(value.trim(), places[+value])
  }
  return (
    <Modal title={wording[0]} close={close}>
      <form className="file-ask" onSubmit={send}>
        {dialog.kind === 'folder' && path && <p>Inside {title(project)} / {path.split('/').join(' / ')}.</p>}
        {dialog.kind === 'rename' && <p>Saved answers stay as they are. In new questions, use the new name.</p>}
        {dialog.kind === 'renameFolder' && <p>In new questions, use the new folder name after @.</p>}
        {dialog.kind === 'describe' && <p>It helps you and Solvio find the file.</p>}
        {dialog.kind === 'erase' && <p>This removes every version from storage. It can’t be undone.</p>}
        {dialog.kind === 'copy' && <p>People who can use the other space will see the copy.</p>}
        {(dialog.kind === 'folder' || dialog.kind === 'renameFolder' || dialog.kind === 'rename') && (
          <label>
            Name
            <input required maxLength={dialog.kind === 'rename' ? 120 : 60} value={value} onChange={(e) => setValue(e.target.value)} />
          </label>
        )}
        {dialog.kind === 'describe' && (
          <label>
            Description
            <input maxLength={400} value={value} onChange={(e) => setValue(e.target.value)} />
          </label>
        )}
        {dialog.kind === 'move' && (
          <label>
            Folder
            <select value={value} onChange={(e) => setValue(e.target.value)}>
              {['', ...foldersIn(data, dialog.files[0].project)].map((p) => (
                <option key={p} value={p}>
                  {[title(dialog.files[0].project), ...p.split('/')].filter(Boolean).join(' / ')}
                </option>
              ))}
            </select>
          </label>
        )}
        {dialog.kind === 'copy' &&
          (places.length ? (
            <label>
              Copy to
              <select value={value} onChange={(e) => setValue(e.target.value)}>
                {places.map((p, i) => (
                  <option key={i} value={i}>
                    {p.label}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p>Create a project or join a lab to have another space.</p>
          ))}
        {error && <p role="alert" className="notice">{error}</p>}
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className={dialog.kind === 'erase' ? 'primary erase' : 'primary'} disabled={busy || (dialog.kind === 'copy' && !places.length)}>
            {busy ? 'Working…' : wording[1]}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
