import { useEffect, useState } from 'react'
import { MessagesSquare, Share2 } from 'lucide-react'
import { api, type Accepted, type Turn } from './api'
import { Modal } from './Dialogs'
import { providerNames } from './ResearchOptions'
import type { SearchRoute } from './LibrarySearch'
import './shared-chats.css'

type Citation = {
  key: string
  title: string
  url: string
  kind: string
  excerpt: string
  flagged: boolean
}
type Entry = {
  question: string
  answer: string
  notice: string
  sources: Citation[]
  warning: boolean
}
type Preview = {
  name: string
  title: string
  entries: Entry[]
  truncated: boolean
  published: number
  version: string | null
  digest: string
}
type Item = { id: string; name: string; created: string; title: string; canRemove: boolean }
type Publication = Item & { entries: Entry[] }
type PickContext = { entry: number; source?: number; text: string }
type Start = (run: Accepted) => void
const endpoint = (project: string) => 'projects/' + project + '/shared'
const removed = 'This version is unavailable. It may have been replaced, unshared or restricted.'
const copies = 'Private follow-ups and copies already made will remain.'
const timestamp = (item: Item) => item.name + ' · ' + new Date(item.created).toLocaleString()

function Transcript({ entries, pick }: { entries: Entry[]; pick?: (choice: PickContext) => void }) {
  return (
    <>
      {entries.map(({ question, answer, notice, sources }, entry) => (
        <article key={entry} className="shared-turn">
          <h3>
            {entry + 1} · {question}
          </h3>
          <p>{answer}</p>
          {notice && <p className="notice">{notice}</p>}
          {pick && (
            <button
              className="subtle"
              onClick={() =>
                pick({ entry, text: [question, answer, notice].filter(Boolean).join('\n\n') })
              }
            >
              Follow up on answer
            </button>
          )}
          {sources.map((s, i) => (
            <details key={i}>
              <summary>
                [{i + 1}] {s.kind} · {s.title}
              </summary>
              <a className="link" href={s.url} rel="noreferrer" target="_blank">
                {s.key}
              </a>
              {s.flagged && <p className="notice">Publication alert. Check the source record.</p>}
              <p>{s.excerpt}</p>
              {pick && (
                <button
                  className="subtle"
                  onClick={() =>
                    pick({
                      entry,
                      source: i,
                      text: [
                        s.key,
                        s.title,
                        s.excerpt,
                        s.flagged ? 'Publication alert. Check the source record.' : '',
                      ]
                        .filter(Boolean)
                        .join('\n\n'),
                    })
                  }
                >
                  Follow up on source
                </button>
              )}
            </details>
          ))}
        </article>
      ))}
    </>
  )
}

export function ShareChat({
  thread,
  project,
  title,
  disabled,
}: {
  thread: string
  project: string
  title: string
  disabled: boolean
}) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Preview>()
  const [count, setCount] = useState(1)
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const path = endpoint(project)
  const rows = draft?.entries.slice(0, count) || []
  async function act(action: 'preview' | 'publish' | 'remove') {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      if (action === 'preview') {
        setOpen(true)
        setDraft(undefined)
        setCount(1)
        setChecked(false)
        const preview = await api<Preview>(path, 'POST', { thread })
        setCount(Math.min(preview.published || 1, preview.entries.length))
        setDraft(preview)
      } else if (action === 'remove') {
        await api(path + '/' + draft!.version, 'DELETE')
        setMessage('Unshared. The original conversation stays private. ' + copies)
      } else {
        await api(path, 'POST', { thread, count, digest: draft!.digest })
        setMessage(
          'Shared with ' + title + '. Find this version in Shared chats. New replies stay private.',
        )
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <button
        className="icon"
        title="Share chat with project"
        disabled={disabled || busy}
        onClick={() => act('preview')}
      >
        <Share2 />
      </button>
      {open && (
        <Modal title="Share chat with project" close={() => setOpen(false)}>
          <div className="shared-panel">
            {error && (
              <p className="notice" role="alert">
                {error}
              </p>
            )}
            {message ? (
              <p role="status">{message}</p>
            ) : !draft ? (
              busy && <p>Preparing preview…</p>
            ) : (
              <>
                <p>
                  Everyone with access to <strong>{title}</strong> can read and reuse the text and
                  source excerpts below under your name, <strong>{draft.name}</strong>. New replies
                  stay private.
                </p>
                {draft.version && (
                  <details>
                    <summary>
                      Manage existing version · {draft.published} shared{' '}
                      {draft.published === 1 ? 'turn' : 'turns'}
                    </summary>
                    <p>Updating replaces the current version. {copies}</p>
                    <button disabled={busy} className="subtle" onClick={() => act('remove')}>
                      Unshare from project
                    </button>
                  </details>
                )}
                {draft.truncated && (
                  <p className="notice">
                    Preview stops before incomplete turns, files, charts, project context,
                    screenings, unsupported sources or the sharing limit. Later turns stay private.
                  </p>
                )}
                {!rows.length ? (
                  <p>
                    No eligible opening turn. Start with a completed text or public research
                    question in this project.
                  </p>
                ) : (
                  <>
                    <label>
                      Share through
                      <select
                        value={count}
                        disabled={busy}
                        onChange={(e) => {
                          setCount(Number(e.target.value))
                          setChecked(false)
                        }}
                      >
                        {draft.entries.map((row, i) => (
                          <option key={i} value={i + 1}>
                            {i + 1} · {row.question.slice(0, 72)}
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="publication-preview" tabIndex={0}>
                      <Transcript entries={rows} />
                    </div>
                    {rows.some((r) => r.warning) && (
                      <p className="notice">
                        Possible identifying or sensitive information detected. Check the selected
                        text and sources before sharing.
                      </p>
                    )}
                    <label>
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={busy}
                        onChange={(e) => setChecked(e.target.checked)}
                      />{' '}
                      I reviewed the text and sources for sensitive information and have permission
                      to share them.
                    </label>
                    <button
                      className="primary"
                      disabled={!checked || busy}
                      onClick={() => act('publish')}
                    >
                      {draft.version ? 'Replace shared version' : 'Share with project'}
                    </button>
                  </>
                )}
              </>
            )}
          </div>
        </Modal>
      )}
    </>
  )
}

function FollowUp({
  item,
  choice,
  route,
  start,
  close,
}: {
  item: Publication
  choice: PickContext
  route: SearchRoute
  start: Start
  close: () => void
}) {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { model, project, reasoning } = route
  async function send() {
    setBusy(true)
    setError('')
    try {
      const run = await api<Accepted>('chat', 'POST', {
        question,
        project,
        route: model.id,
        reasoning,
        mode: 'chat',
        sharedRef: {
          id: item.id,
          entry: choice.entry,
          source: choice.source,
          version: model.version,
        },
      })
      start(run)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <Modal
      title="Private follow-up"
      close={() => {
        if (!busy) close()
      }}
    >
      <div className="shared-panel">
        <strong>
          {timestamp(item)} · Turn {choice.entry + 1}
          {choice.source !== undefined ? ' · Source ' + (choice.source + 1) : ''}
        </strong>
        <p className="publication-preview" tabIndex={0}>
          {choice.text}
        </p>
        <label>
          Question
          <textarea
            rows={3}
            value={question}
            maxLength={6000}
            onChange={(e) => setQuestion(e.target.value)}
            disabled={busy}
          />
        </label>
        <p>
          Send this excerpt and question once to{' '}
          <strong>
            {providerNames[model.provider] || model.provider} / {model.model}
          </strong>{' '}
          · {model.cloud ? 'Cloud' : 'Local'} · {reasoning} reasoning. No public search. Your
          private project chat keeps this copy even if sharing ends.
        </p>
        {choice.text.length > 20000 && (
          <p role="alert">This answer is too long. Select a source instead.</p>
        )}
        {error && (
          <p role="alert" className="notice">
            {error}
          </p>
        )}
        <button
          className="primary"
          disabled={busy || !question.trim() || choice.text.length > 20000}
          onClick={send}
        >
          Start private chat
        </button>
      </div>
    </Modal>
  )
}

export function SharedChats({
  project,
  route,
  start,
}: {
  project: string
  route?: SearchRoute
  start: Start
}) {
  const [items, setItems] = useState<Item[]>([])
  const [item, setItem] = useState<Publication>()
  const [choice, setChoice] = useState<PickContext>()
  const [busy, setBusy] = useState(false)
  const [query, setQuery] = useState('')
  const [error, setError] = useState('')
  const path = endpoint(project)
  const [request, search] = useState({ q: '' })
  useEffect(() => {
    let live = true
    setBusy(true)
    setItems([])
    setError('')
    api<{ items: Item[] }>(path + '?q=' + encodeURIComponent(request.q))
      .then((data) => {
        if (live) setItems(data.items)
      })
      .catch((e) => {
        if (live) setError(e.message)
      })
      .finally(() => {
        if (live) setBusy(false)
      })
    return () => {
      live = false
    }
  }, [path, request])
  function back() {
    setItem(undefined)
    setChoice(undefined)
    search({ q: query })
  }
  async function view(id: string, remove = false) {
    setBusy(true)
    setError('')
    try {
      if (remove) {
        await api(path + '/' + id, 'DELETE')
        back()
      } else setItem(await api<Publication>(path + '/' + id))
    } catch {
      setError(removed)
      setItems([])
      setItem(undefined)
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="shared-panel" aria-label="Shared chats">
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {item ? (
        <>
          <div className="inventory-action">
            <button disabled={busy} className="subtle" onClick={back}>
              Back to shared chats
            </button>
            <span>{timestamp(item)} · Read only</span>
          </div>
          {item.canRemove && (
            <details>
              <summary>Manage sharing</summary>
              <p>Remove this version from the project? {copies}</p>
              <button className="subtle" disabled={busy} onClick={() => view(item.id, true)}>
                Unshare from project
              </button>
            </details>
          )}
          <Transcript entries={item.entries} pick={route ? setChoice : undefined} />
          {choice && route && (
            <FollowUp
              item={item}
              choice={choice}
              route={route}
              start={start}
              close={() => setChoice(undefined)}
            />
          )}
        </>
      ) : (
        <>
          <p className="project-hint">
            Read versions shared by project members. Original chats and later replies stay private.
            Owners and editors can share from the chat toolbar.
          </p>
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault()
              search({ q: query.trim() })
            }}
          >
            <input
              type="search"
              maxLength={120}
              aria-label="Search shared chats"
              placeholder="Search by author, question, answer or source"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button className="subtle" disabled={busy}>
              Search
            </button>
          </form>
          {!busy && !items.length && !error && (
            <p>{request.q ? 'No matching shared chats.' : 'No chats shared yet.'}</p>
          )}
          {items.map((i) => (
            <button className="project-chat" key={i.id} disabled={busy} onClick={() => view(i.id)}>
              <MessagesSquare size={17} />
              <span>{i.title}</span>
              <small>{timestamp(i)}</small>
            </button>
          ))}
        </>
      )}
    </section>
  )
}

export function SharedOrigin({ origin }: { origin: NonNullable<Turn['plan']['sharedContext']> }) {
  const [item, setItem] = useState<Publication>()
  const [error, setError] = useState(false)
  async function open() {
    setError(false)
    try {
      setItem(await api<Publication>(endpoint(origin.project) + '/' + origin.id))
    } catch {
      setError(true)
    }
  }
  return (
    <div className="reviewer-detail">
      <button className="link" onClick={open}>
        Shared by {origin.name} · {new Date(origin.created).toLocaleString()} · Turn{' '}
        {origin.entry + 1}
        {origin.source !== null ? ' · Source ' + (origin.source + 1) : ''}
      </button>
      {error && <p role="alert">{removed}</p>}
      {item && (
        <Modal title="Shared version" close={() => setItem(undefined)}>
          <Transcript entries={item.entries} />
        </Modal>
      )}
    </div>
  )
}
