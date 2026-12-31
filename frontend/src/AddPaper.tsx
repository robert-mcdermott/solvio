import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowUpRight, RefreshCw } from 'lucide-react'
import { api, type Source, type Turn, type Workspace } from './api'
import { addPdf } from './paperUpload'
import { Modal } from './Dialogs'
import type { Inventory } from './libraryInput'
import { numbered, pagesText, type ReadPdf } from './paperFiles'
import { uploads } from './UploadList'
import './files-page.css'

export type AddPapers = {
  // The model that will read the PDF and write the answer again.
  model: string
  update: (turn: string, papers: { source: number; version: string }[]) => Promise<void>
  // Reads the next papers of the same search.
  more: (turn: string) => Promise<void>
}
type Copy = {
  source: number
  state: 'uploading' | 'reading' | 'ready' | 'other' | 'failed'
  version?: string
  name: string
  pages?: number | null
  // The title in the PDF, where it seems to be another paper.
  title?: string
  message?: string
  // It was in Files before.
  found?: boolean
}

const seconds = (n: number) => new Promise((done) => setTimeout(done, n * 1000))

/** The researcher's own PDFs for papers of which an answer used only the abstract. */
export function useCopies(turn: Turn, add?: AddPapers) {
  const [copies, setCopies] = useState<Copy[]>([])
  const [supported, support] = useState(false)
  const live = useRef(true)
  const change = (source: number, next?: Partial<Copy>) => {
    if (live.current)
      setCopies((list) =>
        list.flatMap((c) => (c.source !== source ? [c] : next ? [{ ...c, ...next }] : [])),
      )
  }
  const open = !!add
  const missing = !!turn.plan.reading?.papers.some((p) => p.state === 'abstract')
  useEffect(() => {
    live.current = true
    if (open && missing)
      api<{ copies: (Omit<Copy, 'state'> & { version: string })[]; supported: boolean }>(
        'papers/copies/' + turn.id,
      )
        .then((found) => {
          if (!live.current) return
          support(found.supported)
          setCopies((list) => [
            ...list,
            ...found.copies
              .filter((c) => !list.some((known) => known.source === c.source))
              .map((c) => ({ ...c, state: 'ready' as const, found: true })),
          ])
        })
        // Without an answer there is nothing to offer.
        .catch(() => {})
    return () => {
      live.current = false
    }
  }, [turn.id, open, missing])

  async function put(source: number, file: File, project: string | null, lab: boolean) {
    setCopies((list) => [
      ...list.filter((c) => c.source !== source),
      { source, state: 'uploading', name: file.name },
    ])
    try {
      const version = await addPdf({
        file, project, lab,
        files: () => api<Inventory>('files'),
        send: (form) => api<Inventory>('files', 'POST', form),
        background: (f, place) => uploads.add(f, place),
        received: uploads.received,
        unfinished: uploads.snapshot,
        subscribe: uploads.subscribe,
      })
      change(source, { state: 'reading', version })
      const path = 'papers/files/' + version + '?turn=' + turn.id + '&source=' + source
      for (;;) {
        if (!live.current) return
        const { paper } = await api<{ paper: ReadPdf }>(path)
        if (paper.state === 'failed') throw Error(paper.problem)
        if (paper.state === 'ready')
          return change(source, {
            state: paper.same === false ? 'other' : 'ready',
            pages: paper.pages,
            title: paper.title,
          })
        await seconds(1.5)
      }
    } catch (e) {
      change(source, { state: 'failed', message: (e as Error).message })
    }
  }
  return { copies, supported: open && supported, put, change }
}

/** What happens with a PDF that was just added, in the row of its paper. */
export function CopyState({ copy, change }: {
  copy: Copy
  change: (source: number, next?: Partial<Copy>) => void
}) {
  if (copy.state === 'uploading') return <small role="status">Uploading {copy.name}…</small>
  if (copy.state === 'reading') return <small role="status">Reading {copy.name}…</small>
  if (copy.state === 'failed')
    return (
      <small role="alert" className="paper-trouble">
        {copy.name}: {copy.message}
      </small>
    )
  if (copy.state === 'other')
    return (
      <small role="alert" className="paper-trouble">
        {copy.name} seems to be another paper{copy.title ? ': “' + copy.title + '”' : ''}.{' '}
        <button type="button" onClick={() => change(copy.source, { state: 'ready' })}>
          Use it anyway
        </button>{' '}
        <button type="button" onClick={() => change(copy.source)}>
          Leave it out
        </button>
      </small>
    )
  return (
    <small>
      {[copy.found ? 'In Files: ' + copy.name : copy.name + ' is read', pagesText(copy.pages)]
        .filter(Boolean)
        .join(' · ')}
    </small>
  )
}

/** Offers to write the answer again with the PDFs that are ready. */
export function UpdateCard({ turn, copies, add }: { turn: Turn; copies: Copy[]; add: AddPapers }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const ready = copies.filter((c) => c.state === 'ready').slice(0, 5)
  if (!ready.length) return null
  const one = ready.length === 1
  async function update() {
    setBusy(true)
    setError('')
    try {
      await add.update(turn.id, ready.map((c) => ({ source: c.source, version: c.version! })))
    } catch (e) {
      setError((e as Error).message)
    }
    setBusy(false)
  }
  return (
    <div className="paper-update">
      <p>
        <b>
          Your {one ? 'PDF' : 'PDFs'} of {numbered(ready.map((c) => c.source))} {one ? 'is' : 'are'} ready.
        </b>{' '}
        {add.model} reads {one ? 'it' : 'them'} whole and writes the answer again. This answer stays in the chat.
      </p>
      <button type="button" className="primary" disabled={busy} onClick={() => void update()}>
        <RefreshCw size={16} aria-hidden="true" />
        {busy ? 'Starting…' : 'Update the answer'}
      </button>
      {error && (
        <p role="alert" className="notice">
          {error}
        </p>
      )}
    </div>
  )
}

export function AddDialog({ source, number, ws, project, model, close, add }: {
  source: Source
  number: number
  ws: Workspace
  // The project of the chat.
  project: string | null
  model: string
  close: () => void
  add: (file: File, project: string | null) => void
}) {
  const [file, setFile] = useState<File>()
  const [place, setPlace] = useState('')
  const title = ws.projects.find((p) => p.id === project)?.title
  function send(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    add(file, place || null)
    close()
  }
  return (
    <Modal title="Add your PDF" close={close}>
      <form className="file-ask" onSubmit={send}>
        <p>
          Paper {number}: {source.title}
          {source.doi && (
            <>
              {' '}
              <a className="link" target="_blank" rel="noreferrer" href={'https://doi.org/' + encodeURI(source.doi)}>
                Open at the publisher
                <ArrowUpRight size={14} aria-hidden="true" />
              </a>
            </>
          )}
        </p>
        <label>
          PDF
          <input
            required
            type="file"
            accept=".pdf,application/pdf"
            onChange={(e) => setFile(e.target.files?.[0])}
          />
        </label>
        {project && title && (
          <label>
            Keep in
            <select value={place} onChange={(e) => setPlace(e.target.value)}>
              <option value="">{ws.lab ? 'Lab files' : 'My files'} / Papers</option>
              <option value={project}>{title} / Papers</option>
            </select>
          </label>
        )}
        <p>
          <small>
            Solvio keeps the PDF in Files{!project && (ws.lab ? ', in Lab files / Papers' : ', in My files / Papers')} and
            reads it. When you update the answer, its text goes to {model}.
            {ws.lab && !place && ' Everyone in the lab can open it.'}
          </small>
        </p>
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={!file}>
            Add and read
          </button>
        </footer>
      </form>
    </Modal>
  )
}
