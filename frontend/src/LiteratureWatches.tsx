import { useEffect, useRef, useState } from 'react'
import { BookPlus, Pause, Plus, Radar, RefreshCw, Trash2 } from 'lucide-react'
import { api, type ProjectDetail, type Source } from './api'
import { PublicationAlerts } from './PublicationAlerts'
import './watches.css'

type Watch = {
  id: string
  version: number
  terms: string[]
  days: number
  next: string | null
  running: boolean
  unread: number
  last: {
    time?: string
    query?: string
    count?: number
    kept?: number
    requests?: number
    error?: string
    initial?: boolean
    added?: number
    excludedPublications?: number
  }
  success: string | null
  digest: { source: Source; found: string }[]
}
type Catalog = {
  items: Watch[]
  policy: string | null
  route: { destination: string; requestLimit: number; limit: number }
}
const date = (s: string) =>
  new Date(s).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
const due = (w: Watch) => !!w.next && Date.parse(w.next) <= Date.now()
const cadence = (days: number) => (days === 1 ? 'Daily' : 'Weekly')

function Schedule({
  catalog,
  shared,
  watch,
  busy,
  cancel,
  save,
}: {
  catalog: Catalog
  shared: boolean
  watch?: Watch
  busy: boolean
  cancel: () => void
  save: (data: object) => void
}) {
  const [text, write] = useState(watch?.terms.join(', ') ?? '')
  const [days, choose] = useState(watch?.days ?? 7)
  const [approved, approve] = useState(false)
  const terms = text.split(',').map((s) => s.trim())
  const valid =
    terms.length <= 4 &&
    terms.every((s) => /^[\p{L}\p{N}_ +\-]{1,55}$/u.test(s) && !!s) &&
    new Set(terms.map((t) => t.toLowerCase())).size === terms.length
  return (
    <form
      className="watch-form"
      onSubmit={(event) => {
        event.preventDefault()
        if (valid && approved && !busy && catalog.policy)
          save({
            approved,
            policy: catalog.policy,
            ...(watch
              ? { action: 'resume', id: watch.id, version: watch.version }
              : { action: 'create', terms, days }),
          })
      }}
    >
      <h3>{watch ? 'Resume PubMed watch' : 'New PubMed watch'}</h3>
      <div className="watch-inputs">
        <label>
          Search terms
          <input
            disabled={!!watch || busy}
            value={text}
            maxLength={226}
            placeholder="cancer survivorship, fatigue, quality of life"
            onChange={(e) => {
              write(e.target.value)
              approve(false)
            }}
          />
        </label>
        <label>
          Check frequency
          <select
            value={days}
            disabled={busy || !!watch}
            onChange={(e) => {
              choose(Number(e.target.value))
              approve(false)
            }}
          >
            <option value={7}>Weekly</option>
            <option value={1}>Daily</option>
          </select>
        </label>
      </div>
      <p className="fine">
        Separate up to four public terms with commas. Use letters, numbers, spaces, + and - only.
        Each term can have up to 55 characters.
      </p>
      {text && !valid && <p role="alert">Use distinct, nonempty terms in the format above.</p>}
      {valid && (
        <div className="watch-query">
          <b>Search preview</b>
          <code>({terms.join(' AND ')}) AND hasabstract AND start:end[crdt]</code>
        </div>
      )}
      <p>
        Solvio sends these terms and a rolling record creation date range to{' '}
        <strong>{catalog.route.destination}</strong> now and {days === 1 ? 'daily' : 'weekly'} until
        paused or removed. Each check retrieves up to {catalog.route.limit} PubMed IDs and sends
        them back to NCBI for abstracts. Up to {catalog.route.requestLimit} requests including a
        retry. No model call.
      </p>
      <p>
        {shared ? 'Everyone with project access can see the search and digest. ' : ''}Keep private
        and patient information out of search terms.
      </p>
      <label className="watch-consent">
        <input
          type="checkbox"
          disabled={!valid || busy}
          checked={approved}
          onChange={(e) => approve(e.target.checked)}
        />
        I approve these recurring PubMed searches.
      </label>
      <div className="watch-row">
        <button className="primary" disabled={!valid || !approved || busy}>
          {watch ? 'Resume watch' : 'Start watch'}
        </button>
        <button type="button" className="subtle" disabled={busy} onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}

export function LiteratureWatches({
  project,
  editable,
  owner,
  shared,
  refresh,
  count,
}: {
  project: ProjectDetail
  editable: boolean
  owner: boolean
  shared: boolean
  refresh: () => Promise<void>
  count: (n: number) => void
}) {
  const path = 'projects/' + project.id + '/watches'
  const [catalog, setCatalog] = useState<Catalog>()
  const [edit, setEdit] = useState<Watch | 'new'>()
  const [removing, confirm] = useState<string>()
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  const [notice, say] = useState('')
  const request = useRef(0)
  async function load() {
    const id = ++request.current
    try {
      const data = await api<Catalog>(path)
      if (id !== request.current) return
      setCatalog(data)
      count(data.items.reduce((n, item) => n + item.unread, 0))
    } catch (e) {
      if (id === request.current) {
        setCatalog(undefined)
        fail((e as Error).message)
      }
    }
  }
  useEffect(() => {
    void load()
    return () => {
      request.current++
    }
  }, [path])
  useEffect(() => {
    if (!catalog || busy || edit || removing || !catalog.items.some((w) => w.next)) return
    const timer = setInterval(
      () => {
        if (!document.hidden) void load()
      },
      catalog.items.some(due) ? 5000 : 60000,
    )
    return () => clearInterval(timer)
  }, [catalog, busy, edit, removing])
  async function change(payload: object, library = false) {
    setBusy(true)
    fail('')
    say('')
    request.current++
    try {
      const data = await api<{ message: string }>(path, 'POST', payload)
      setEdit(undefined)
      confirm(undefined)
      say(data.message)
      if (library) await refresh()
    } catch (e) {
      fail((e as Error).message)
    } finally {
      await load()
      setBusy(false)
    }
  }
  function open(w: Watch | 'new') {
    setEdit(w)
    confirm(undefined)
    fail('')
    say('')
  }
  return (
    <div className="watches">
      <div className="watch-row">
        <h2>
          <Radar /> PubMed watches
        </h2>
        {!edit && (
          <button
            className="icon"
            title="Refresh watches"
            disabled={busy}
            onClick={() => {
              fail('')
              say('')
              void load()
            }}
          >
            <RefreshCw size={16} />
          </button>
        )}
        {editable && catalog?.policy && !edit && (
          <button
            className="primary"
            disabled={busy || catalog.items.length >= 8}
            onClick={() => open('new')}
          >
            <Plus />
            New watch
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!catalog && !error && <p role="status">Opening watches…</p>}
      {catalog && !catalog.policy && (
        <p className="notice">
          Scheduled checks require direct PubMed access through NCBI. Check the source settings for
          this workspace.
        </p>
      )}
      {catalog && edit && catalog.policy ? (
        <Schedule
          catalog={catalog}
          shared={shared}
          watch={edit === 'new' ? undefined : edit}
          busy={busy}
          cancel={() => {
            setEdit(undefined)
            fail('')
          }}
          save={(data) => void change(data)}
        />
      ) : (
        catalog && (
          <>
            {!catalog.items.length && (
              <div className="project-empty">
                <Radar />
                <b>Follow new research in this project</b>
                <p>
                  {editable
                    ? 'Set up a daily or weekly search. Review new abstracts here and add relevant papers to your library.'
                    : 'No watches have been scheduled for this project.'}
                </p>
              </div>
            )}
            {!!catalog.items.length && (
              <p className="fine">
                New means first seen by a watch. The digest keeps its 30 most recent matches.{' '}
                {shared && 'Seen status is shared with the project.'}
              </p>
            )}
            {catalog.items.map((w) => {
              const update = (action: string, key?: string) =>
                change({ id: w.id, version: w.version, action, key }, action === 'save')
              const last = w.last
              return (
                <section className="watch-card" key={w.id}>
                  <div className="watch-row">
                    <div className="watch-title">
                      <small>
                        {cadence(w.days)} ·{' '}
                        {w.next
                          ? w.running
                            ? 'Checking…'
                            : due(w)
                              ? 'Queued'
                              : 'Next ' + date(w.next)
                          : 'Paused'}
                      </small>
                      <h3>{w.terms.join(' AND ')}</h3>
                    </div>
                    {!!w.unread && <strong className="watch-badge">{w.unread} new</strong>}
                    {editable && w.unread > 0 && (
                      <button disabled={busy} className="subtle" onClick={() => update('read')}>
                        Mark seen
                      </button>
                    )}
                    {editable &&
                      (w.next ? (
                        <button className="subtle" disabled={busy} onClick={() => update('pause')}>
                          <Pause />
                          Pause
                        </button>
                      ) : (
                        catalog.policy && (
                          <button className="subtle" disabled={busy} onClick={() => open(w)}>
                            Resume
                          </button>
                        )
                      ))}
                    {owner && (
                      <button
                        className="icon"
                        disabled={busy}
                        title="Remove watch"
                        onClick={() => confirm(w.id)}
                      >
                        <Trash2 size={16} />
                      </button>
                    )}
                  </div>
                  {removing === w.id && (
                    <div className="watch-row">
                      <span>Remove this watch and digest? Saved library papers will remain.</span>
                      <button className="subtle" disabled={busy} onClick={() => confirm(undefined)}>
                        Cancel
                      </button>
                      <button className="primary" disabled={busy} onClick={() => update('remove')}>
                        Remove watch
                      </button>
                    </div>
                  )}
                  {last.time && (
                    <div className="watch-summary">
                      {last.error ? (
                        <>
                          <strong>{last.error}</strong> · {date(last.time)}
                          {w.success && <div>Showing results from {date(w.success)}.</div>}
                        </>
                      ) : (
                        <>
                          <strong>{last.initial ? 'First check' : 'Last check'}</strong> ·{' '}
                          {date(last.time)} · {last.count} matches · {last.kept} retained ·{' '}
                          {last.added} added
                          {!!last.excludedPublications && (
                            <div>
                              {last.excludedPublications} excluded by publication screening.
                            </div>
                          )}
                          {(last.count ?? 0) > catalog.route.limit && (
                            <div>
                              Partial coverage. Only the first {catalog.route.limit} matches were
                              checked. Narrow the terms or review the complete search.
                            </div>
                          )}
                        </>
                      )}
                      {last.query && (
                        <details>
                          <summary>Search details · {last.requests} requests</summary>
                          <code>{last.query}</code>
                          <a
                            href={
                              'https://pubmed.ncbi.nlm.nih.gov/?term=' +
                              encodeURIComponent(last.query)
                            }
                            target="_blank"
                            rel="noreferrer"
                          >
                            Open search on PubMed ↗
                          </a>
                        </details>
                      )}
                    </div>
                  )}
                  {w.digest.map(({ source: s, found }, i) => (
                    <article key={s.key}>
                      <small>
                        {i < w.unread && <b>New · </b>}
                        {s.key} · {s.detail} · Found {date(found)}
                      </small>
                      <h4>
                        {s.url ? (
                          <a href={s.url} target="_blank" rel="noreferrer">
                            {s.title} ↗
                          </a>
                        ) : (
                          s.title
                        )}
                      </h4>
                      <PublicationAlerts source={s} />
                      <details>
                        <summary>Read abstract</summary>
                        <p>{s.authors}</p>
                        <p>{s.excerpt}</p>
                      </details>
                      {project.papers.some(
                        (p) =>
                          p.source.key === s.key ||
                          (s.doi && p.source.doi?.toLowerCase() === s.doi.toLowerCase()),
                      ) ? (
                        <small>In library</small>
                      ) : (
                        editable && (
                          <button
                            className="subtle"
                            disabled={busy}
                            onClick={() => update('save', s.key)}
                          >
                            <BookPlus />
                            Add to library
                          </button>
                        )
                      )}
                    </article>
                  ))}
                </section>
              )
            })}
          </>
        )
      )}
    </div>
  )
}
