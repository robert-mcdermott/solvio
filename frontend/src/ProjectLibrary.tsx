import { useMemo, useState } from 'react'
import {
  ArrowUpRight,
  Bookmark,
  BookOpen,
  Download,
  FilePlus2,
  Library,
  Search,
  Trash2,
  Upload,
} from 'lucide-react'
import { api } from './api'
import type { Paper, ProjectDetail, Source } from './api'
import { fileTypes, readDocument } from './documents'
import { references } from './references'
import { Modal } from './Dialogs'
import { parseCsl } from './csl'
import { indexPapers } from './search'

export function exceedsContext(items: Paper[]) {
  return items.reduce((n, p) => n + p.source.excerpt.length, 0) > 60000
}

export function PaperList({
  papers,
  selected,
  choose,
  remove,
}: {
  papers: Paper[]
  selected: Paper[]
  choose: (p: Paper[]) => void
  remove?: (p: Paper) => void
}) {
  const [query, setQuery] = useState('')
  const search = useMemo(() => indexPapers(papers), [papers])
  const matches = search(query)
  if (!papers.length)
    return (
      <div className="project-empty">
        <Library size={25} />
        <b>Your project library is empty</b>
        <p>
          {remove
            ? 'Import a Zotero collection, add a public file or choose a saved source.'
            : 'Add papers from the Library tab in your project.'}
        </p>
      </div>
    )
  return (
    <>
      <div className="search paper-search">
        <Search size={16} />
        <input
          type="search"
          aria-label="Search project library"
          placeholder="Search titles, authors, DOIs and text"
          value={query}
          maxLength={120}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>
      {matches.length === 0 && <p className="project-hint">No matching papers. Try fewer terms.</p>}
      {matches.map((p) => {
        const s = p.source
        const checked = selected.some((item) => item.id === p.id)
        return (
          <div className={'paper-row' + (checked ? ' checked' : '')} key={p.id}>
            <input
              type="checkbox"
              aria-label={'Select ' + s.title}
              checked={checked}
              disabled={!checked && selected.length >= 5}
              onChange={() =>
                choose(checked ? selected.filter((item) => item.id !== p.id) : [...selected, p])
              }
            />
            <div>
              <small>
                {s.kind} {s.detail && ' · ' + s.detail}
              </small>
              <details>
                <summary>{s.title}</summary>
                <p>{s.excerpt || 'Metadata only. No abstract supplied.'}</p>
                {s.url && (
                  <a href={s.url} target="_blank" rel="noreferrer">
                    {s.doi || 'Open source'} <ArrowUpRight size={14} />
                  </a>
                )}
              </details>
              {s.authors && <span>{s.authors}</span>}
              {!s.excerpt && <span>Metadata only</span>}
            </div>
            {remove && (
              <button className="icon" title="Remove from project" onClick={() => remove(p)}>
                <Trash2 size={16} />
              </button>
            )}
          </div>
        )
      })}
    </>
  )
}

type ImportMethod = 'Zotero' | 'File' | 'Saved sources'
const methods = [
  { label: 'Zotero', icon: Upload },
  { label: 'File', icon: FilePlus2 },
  { label: 'Saved sources', icon: Bookmark },
] as const

export function ProjectLibrary({
  project,
  saved,
  refresh,
  ask,
}: {
  project: ProjectDetail
  saved: Source[]
  refresh: () => Promise<void>
  ask: (p: Paper[]) => void
}) {
  const [method, setMethod] = useState<ImportMethod>()
  const [deleting, setDeleting] = useState<Paper>()
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [selected, choose] = useState<Paper[]>([])
  const over = exceedsContext(selected)
  const endpoint = 'projects/' + project.id + '/papers'
  function close() {
    setMethod(undefined)
    setDeleting(undefined)
    setError('')
  }
  async function change(request: () => Promise<string>) {
    setPending(true)
    setMessage('')
    setError('')
    try {
      const result = await request()
      await refresh()
      setMessage(result)
      close()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setPending(false)
    }
  }
  async function add(payload: unknown) {
    const { added, duplicates } = await api<{ added: number; duplicates: number }>(
      endpoint,
      'POST',
      payload,
    )
    return (
      added + ' added to the library' + (duplicates ? ' · ' + duplicates + ' already present' : '')
    )
  }
  async function upload(file: File) {
    if (method === 'File') return add({ document: await readDocument(file) })
    if (file.size > 200 * 1024) throw Error('Use a smaller export of up to 200 KB.')
    return add({ items: parseCsl(await file.text()) })
  }
  return (
    <>
      <div className="project-actions">
        {methods.map((m) => (
          <button className="subtle" key={m.label} onClick={() => setMethod(m.label)}>
            <m.icon />
            {m.label}
          </button>
        ))}
        {project.papers.length > 0 && (
          <button
            className="subtle"
            title="Export library as RIS"
            onClick={() =>
              references(
                project.papers.map((p) => p.source),
                'ris',
              )
            }
          >
            <Download />
            RIS
          </button>
        )}
      </div>
      {message && (
        <p className="library-result" role="status">
          {message}
        </p>
      )}
      {!!project.papers.length && (
        <div className="row paper-choose">
          <span>
            {over
              ? 'Select fewer records to stay under 60,000 characters.'
              : selected.length
                ? selected.length + ' of 5 selected'
                : 'Choose up to 5 records to discuss'}
          </span>
          {selected.length > 0 && (
            <button className="primary" disabled={over} onClick={() => ask(selected)}>
              <BookOpen />
              Ask Solvio
            </button>
          )}
        </div>
      )}
      <PaperList papers={project.papers} selected={selected} choose={choose} remove={setDeleting} />
      {(method || deleting) && (
        <Modal
          title={
            deleting
              ? 'Remove from library?'
              : method === 'Zotero'
                ? 'Import from Zotero'
                : method === 'File'
                  ? 'Add a public document'
                  : 'Add a saved source'
          }
          close={() => {
            if (!pending) close()
          }}
        >
          {deleting ? (
            <>
              <p>
                Remove “{deleting.source.title}” from this project? Chats and saved copies keep
                their excerpts.
              </p>
              <button
                className="danger"
                disabled={pending}
                onClick={() =>
                  change(async () => {
                    await api(endpoint + '/' + deleting.id, 'DELETE')
                    choose(selected.filter((p) => p.id !== deleting.id))
                    return 'Removed from the library'
                  })
                }
              >
                Remove record
              </button>
            </>
          ) : method === 'Saved sources' ? (
            <>
              {!saved.length && <p>Use the bookmark on a citation in a chat to save it here.</p>}
              {saved.map((s) => (
                <button
                  className="saved-choice"
                  key={s.key}
                  disabled={pending}
                  onClick={() => change(() => add({ bookmark: s.key }))}
                >
                  <Bookmark size={16} />
                  {s.title}
                </button>
              ))}
            </>
          ) : (
            <>
              <p>
                {method === 'Zotero'
                  ? 'In Zotero, export selected items as CSL JSON. Choose up to 100 items and 200 KB per file. Solvio keeps citation details and abstract excerpts. Attachments and links are ignored.'
                  : 'Choose a text-based PDF up to 12 MB, or a TXT, Markdown, CSV or TSV file. Solvio stores up to 40,000 characters of extracted text.'}
              </p>
              <p>Use public research only. Adding records does not send them to a model.</p>
              <input
                aria-label="Choose library file"
                className="library-input"
                type="file"
                disabled={pending}
                accept={method === 'Zotero' ? '.json' : fileTypes}
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  if (file) change(() => upload(file))
                  e.target.value = ''
                }}
              />
            </>
          )}
          {pending && <p role="status">Updating the library…</p>}
          {error && (
            <p role="alert" className="notice">
              {error}
            </p>
          )}
        </Modal>
      )}
    </>
  )
}
