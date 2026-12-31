import { createContext, useContext, useEffect, useState, type FormEvent } from 'react'
import { Check, FolderInput } from 'lucide-react'
import { api, type Workspace } from './api'
import { Modal } from './Dialogs'
import type { Entry, Inventory } from './libraryInput'
import { fileAt, fileName, freeName, placesFor, savedAs, type Place } from './savedResult'
import './files-page.css'

// Present where the person can keep files, with the project of the chat.
export const KeepFiles = createContext<{
  ws: Workspace
  project: string | null
  // Show a file on the Files page.
  open: (id: string) => void
} | null>(null)

type Choice = { file: string; label?: string }

// One result, or a report in several formats.
export function SaveToFiles({ turn, files, name, look = 'link' }: {
  turn: string
  files: Choice[]
  // The suggested name without an ending. Otherwise the file keeps its own.
  name?: string
  look?: 'link' | 'subtle'
}) {
  const keep = useContext(KeepFiles)
  const [asking, ask] = useState(false)
  const [saved, setSaved] = useState<{ file: string; where: string }>()
  if (!keep) return null
  return (
    <span className="save-result">
      <button
        type="button"
        className={look}
        aria-label={files.length === 1 ? 'Save ' + files[0].file + ' to Files' : undefined}
        onClick={() => ask(true)}
      >
        <FolderInput size={look === 'link' ? 14 : 15} /> Save to Files
      </button>
      {saved && (
        <span role="status">
          <Check size={14} /> Saved in {saved.where}.{' '}
          <button type="button" className="link" onClick={() => keep.open(saved.file)}>
            Open in Files
          </button>
        </span>
      )}
      {asking && (
        <SaveDialog
          turn={turn}
          files={files}
          name={name}
          ws={keep.ws}
          project={keep.project}
          open={keep.open}
          close={() => ask(false)}
          done={(file, where) => {
            setSaved({ file, where })
            ask(false)
          }}
        />
      )}
    </span>
  )
}

function SaveDialog({ turn, files, name, ws, project, open, close, done }: {
  turn: string
  files: Choice[]
  name?: string
  ws: Workspace
  project: string | null
  open: (id: string) => void
  close: () => void
  done: (file: string, where: string) => void
}) {
  const [data, setData] = useState<Inventory>()
  const [places, setPlaces] = useState<Place[]>([])
  const [at, setAt] = useState(0)
  const [format, setFormat] = useState(files[0].file)
  // Empty until the person types a name.
  const [typed, setTyped] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const home = ws.lab ? 'Lab files' : 'My files'
  async function load() {
    const next = await api<Inventory>('files')
    setData(next)
    setPlaces((list) =>
      list.length
        ? list
        : placesFor(
            next,
            [{ project: null, title: home }, ...ws.projects.map((p) => ({ project: p.id, title: p.title }))],
            project,
          ),
    )
  }
  useEffect(() => {
    load().catch((e: Error) => setError(e.message))
  }, [])
  const end = format.slice(format.lastIndexOf('.'))
  const wanted = fileName(name ?? format, end)
  const place = places[at]
  const free = data && place ? freeName(data, place, wanted) : wanted
  const value = typed ?? free
  const final = value.trim().toLowerCase().endsWith(end.toLowerCase()) ? value.trim() : value.trim() + end
  const there = data && place && fileAt(data, place, final)
  const before: Entry[] = data ? savedAs(data, { turn, file: format }) : []
  const shared = !!ws.lab
  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy || !place || !value.trim()) return
    setBusy(true)
    setError('')
    try {
      const saved = await api<{ file: string }>('files/results', 'POST', {
        turn,
        file: format,
        name: final,
        folder: place.folder,
        project: place.project ?? (ws.lab ? 'lab' : null),
        previous: there?.versions[0].id ?? null,
        tz: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
      })
      done(saved.file, place.label)
    } catch (problem) {
      setError((problem as Error).message)
      // The list can be old, for example when someone else just used this name.
      await load().catch(() => undefined)
      setBusy(false)
    }
  }
  return (
    <Modal title="Save to Files" close={close}>
      <form className="file-ask" onSubmit={(e) => void save(e)}>
        <p>
          Solvio keeps the question, the program, the model that wrote it and the input versions with the file.
          {shared && ' Everyone who can open the file sees them.'}
        </p>
        {!!before.length && (
          <p className="notice">
            You already saved this as{' '}
            <button type="button" className="link" onClick={() => open(before[0].id)}>
              {[before[0].folder, before[0].name].filter(Boolean).join('/')}
            </button>
          </p>
        )}
        {files.length > 1 && (
          <label>
            Format
            <select value={format} onChange={(e) => setFormat(e.target.value)}>
              {files.map((f) => (
                <option key={f.file} value={f.file}>
                  {f.label ?? f.file}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Name
          <input required maxLength={120} value={value} onChange={(e) => setTyped(e.target.value)} />
        </label>
        <label>
          Folder
          <select value={at} disabled={!places.length} onChange={(e) => setAt(+e.target.value)}>
            {places.map((p, i) => (
              <option key={i} value={i}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        {there ? (
          <p>
            <small>
              {final} is already there. This adds version {there.versions[0].number + 1} and keeps the earlier
              ones.
            </small>
          </p>
        ) : (
          typed === undefined &&
          free !== wanted && (
            <p>
              <small>{wanted} is already there. Use that name to add a new version of it.</small>
            </p>
          )
        )}
        {data && !data.write && <p className="notice">You can read files here, but not add any.</p>}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={busy || !data?.write || !value.trim()}>
            {busy ? 'Saving…' : there ? 'Save as version ' + (there.versions[0].number + 1) : 'Save'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
