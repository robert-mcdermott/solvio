import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowUpRight,
  Bookmark,
  BookOpenText,
  ChevronDown,
  ChevronsUpDown,
  CircleHelp,
  Cloud,
  Monitor,
  Download,
  Ellipsis,
  History,
  Menu,
  MessageSquare,
  PanelLeft,
  PencilLine,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Trash2,
  UserRound,
  X,
} from 'lucide-react'
import { api, exportChat } from './api'
import type { Accepted, Snapshot, Mode, Workspace, Thread, Turn, Attachment, Source } from './api'
import { prompts } from './prompts'
import { Mark, Helix } from './Art'
import { Account, Catalog, Info, Modal } from './Dialogs'
import type { Panel } from './Dialogs'
import { ModelPicker, SourcePicker, effortName } from './ResearchOptions'
import { Composer } from './Composer'
import { Exchange, Records } from './Reading'
import '@fontsource-variable/dm-sans'
import '@fontsource-variable/source-serif-4'
import './style.css'

const labels: Record<Panel, string> = {
  account: 'Researcher account',
  model: 'Model and reasoning',
  sources: 'Research sources',
  privacy: 'Data privacy',
  help: 'Using Solvio',
  prompts: 'Prompt library',
  library: 'Saved sources',
  search: 'Search chats',
  edit: 'Manage chat',
  delete: 'Delete chat?',
}
const empty: Workspace = {
  name: '',
  signups: false,
  guests: true,
  guest: false,
  model: '',
  provider: '',
  cloud: false,
  threads: [],
  models: [],
  tools: [],
  bookmarks: [],
}

function App() {
  const [ws, setWs] = useState(empty)
  const [panel, setPanel] = useState<Panel | null>(null)
  const [collapsed, setCollapsed] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [text, setText] = useState('')
  const [mode, setMode] = useState<Mode>('research')
  const [route, setRoute] = useState('default')
  const [reasoning, setReasoning] = useState('default')
  const [sources, setSources] = useState<string[]>([])
  const target = ws.models.find((m) => m.id === route)
  const tools = mode === 'research' || mode === 'deep' ? sources : []
  const [file, setFile] = useState<Attachment | null>(null)
  const [group, setGroup] = useState(0)
  const [thread, setThread] = useState('')
  const [editing, setEditing] = useState<Thread>()
  const [turns, setTurns] = useState<Turn[]>([])
  const [progress, setProgress] = useState('')
  const active = turns.find((t) => t.status === 'running')
  const busy = !!active
  const [error, setError] = useState('')
  const [reading, setReading] = useState<{ turn: string; index: number } | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)
  const generation = useRef(0)
  const current = ws.threads.find((t) => t.id === thread)
  const selected = turns.find((t) => t.id === reading?.turn)
  const report = (e: unknown) => setError(e instanceof Error ? e.message : String(e))
  const close = () => setPanel(null)
  const show = (p: Panel) => {
    setMobile(false)
    setPanel(p)
  }
  const focus = () => requestAnimationFrame(() => input.current?.focus())

  useEffect(() => {
    api<Workspace>('workspace')
      .then((data) => {
        setWs(data)
        if (!data.guests && !data.name) show('account')
        const id = location.hash.slice(1)
        if (data.threads.some((t) => t.id === id)) loadChat(id)
      })
      .catch(report)
  }, [])
  useEffect(() => {
    async function refresh() {
      if (document.hidden || !ws.model) return
      const serial = generation.current
      try {
        const latest = await api<Workspace>('workspace')
        if (serial !== generation.current) return
        if (ws.name !== latest.name || (ws.guest && !latest.guest)) {
          window.location.replace('/')
          return
        }
        setWs(latest)
        if (!thread || busy) return
        if (!latest.threads.some((t) => t.id === thread)) {
          newChat()
          return
        }
        const updated = await api<{ turns: Turn[] }>('conversations/' + thread)
        if (serial === generation.current) setTurns(updated.turns)
      } catch (e) {
        report(e)
      }
    }
    document.addEventListener('visibilitychange', refresh)
    return () => document.removeEventListener('visibilitychange', refresh)
  }, [thread, ws.name, ws.guest, ws.model, busy])
  useEffect(() => {
    if (error) {
      const timer = setTimeout(() => setError(''), 6500)
      return () => clearTimeout(timer)
    }
  }, [error])
  useEffect(() => {
    function keys(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setMobile(false)
        setReading(null)
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        show('search')
      }
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'o') {
        e.preventDefault()
        newChat()
      }
    }
    document.addEventListener('keydown', keys)
    return () => document.removeEventListener('keydown', keys)
  })
  useEffect(() => {
    const el = scroll.current
    if (el && atEnd.current) el.scrollTop = el.scrollHeight
  }, [turns, progress])
  useEffect(() => {
    if (!active?.id) return
    const runID = active.id
    const connection = new EventSource('/api/runs/' + runID + '/events')
    connection.onmessage = (event) => {
      const data: Snapshot = JSON.parse(event.data)
      if (data.revoked) {
        connection.close()
        window.location.replace('/')
        return
      }
      setProgress(data.stage)
      setTurns((list) =>
        list.map((t) =>
          t.id !== runID
            ? t
            : {
                ...t,
                ...data,
                answer: data.answer ?? t.answer + (data.delta || ''),
              },
        ),
      )
      if (data.status !== 'running') connection.close()
    }
    connection.onerror = () => {
      if (connection.readyState === EventSource.CLOSED) {
        setError('Access to this run ended. Reload to check the chat.')
        setTurns((list) => list.map((t) => (t.id !== runID ? t : { ...t, status: 'stopped' })))
      } else setProgress('Reconnecting…')
    }
    return () => connection.close()
  }, [active?.id])

  async function stop() {
    if (!active?.id) return
    try {
      await api('runs/' + active.id + '/stop', 'POST')
    } catch (e) {
      report(e)
    }
  }

  function navigate(id: string) {
    generation.current++
    setProgress('')
    setFile(null)
    setText('')
    setMode('research')
    setSources([])
    setReading(null)
    setMobile(false)
    close()
    setThread(id)
    setTurns([])
    atEnd.current = true
    history.replaceState(null, '', id ? '#' + id : location.pathname)
  }
  function newChat() {
    navigate('')
    focus()
  }
  async function loadChat(id: string) {
    navigate(id)
    const serial = generation.current
    try {
      const data = await api<{ turns: Turn[] }>('conversations/' + id)
      if (serial === generation.current) {
        setTurns(data.turns)
        const last = data.turns.at(-1)
        setMode(last?.mode || 'research')
        if (last) {
          setSources(last.tools)
          setRoute(last.route)
          setReasoning(last.reasoning)
        }
      }
    } catch (e) {
      if (serial === generation.current) {
        newChat()
        report(e)
      }
    }
  }
  function pick(p: (typeof prompts)[number]) {
    close()
    setText(p.question)
    setMode(p.mode)
    focus()
  }
  async function manage(title?: string) {
    if (!editing) return
    try {
      await api('conversations/' + editing.id, title ? 'PATCH' : 'DELETE', { title })
      setWs((w) => ({
        ...w,
        threads: title
          ? w.threads.map((t) => (t.id === editing.id ? { ...t, title } : t))
          : w.threads.filter((t) => t.id !== editing.id),
      }))
      if (thread === editing.id && !title) newChat()
      close()
    } catch (e) {
      report(e)
    }
  }
  async function toggle(source: Source) {
    const remove = ws.bookmarks.some((s) => s.key === source.key)
    try {
      await api('bookmarks', 'POST', { turn: selected?.id, key: source.key, remove })
      setWs((w) => ({
        ...w,
        bookmarks: remove
          ? w.bookmarks.filter((s) => s.key !== source.key)
          : [source, ...w.bookmarks],
      }))
    } catch (e) {
      report(e)
    }
  }
  async function send() {
    if (!ws.model) return report('Workspace unavailable. Refresh and try again.')
    if (!target || (reasoning !== 'default' && !target.levels.includes(reasoning)))
      return show('model')
    if (!ws.name && !ws.guests) return show('account')
    const question = text.trim()
    if (!question || busy) return
    const serial = ++generation.current
    const blank: Turn = {
      id: '',
      created: '',
      provider: target.provider,
      model: target.model,
      route,
      reasoning,
      tools,
      plan: {},
      review: [],
      question,
      answer: '',
      status: 'running',
      attachment: file,
      mode,
      searches: [],
      sources: [],
      notice: '',
    }
    setReading(null)
    setProgress('Starting')
    setError('')
    setText('')
    setFile(null)
    atEnd.current = true
    setTurns([...turns, blank])
    try {
      const accepted = await api<Accepted>('chat', 'POST', {
        question,
        attachment: file,
        thread: thread || null,
        route,
        reasoning,
        tools,
        mode,
      })
      const target = { id: accepted.thread, title: accepted.title, updated: accepted.created }
      setWs((w) => ({
        ...w,
        guest: !w.name,
        threads: [target, ...w.threads.filter((t) => t.id !== target.id)],
      }))
      if (serial !== generation.current) return
      setThread(target.id)
      history.replaceState(null, '', '#' + target.id)
      setTurns([...turns, { ...blank, ...accepted }])
    } catch (e) {
      if (serial !== generation.current) return
      setTurns(turns)
      setText(question)
      setFile(file)
      report(e)
    }
  }

  const composer = (
    <Composer
      {...{ input, text, setText, mode, setMode, file, setFile, busy, send, report }}
      stop={stop}
      sourceCount={tools.length}
      chooseSources={() => show('sources')}
    />
  )
  const home = !thread && !turns.length
  return (
    <div className={'app' + (collapsed ? ' collapsed' : '') + (mobile ? ' mobile-open' : '')}>
      {mobile && (
        <button
          className="scrim"
          aria-label="Dismiss navigation"
          onClick={() => setMobile(false)}
        />
      )}
      <aside className="sidebar" aria-label="Workspace navigation">
        <div className="brand-row">
          <button className="brand" onClick={newChat}>
            <Mark size={35} />
            Solvio
          </button>
          <button
            className="icon desktop"
            title="Collapse sidebar"
            onClick={() => setCollapsed(true)}
          >
            <PanelLeft />
          </button>
          <button className="icon mobile" title="Close sidebar" onClick={() => setMobile(false)}>
            <X />
          </button>
        </div>
        <button className="new" onClick={newChat}>
          <Plus size={20} />
          New chat<kbd>⇧ ⌘ O</kbd>
        </button>
        <nav>
          <button onClick={() => show('search')}>
            <Search />
            Search chats<kbd>⌘ K</kbd>
          </button>
          <button onClick={() => show('library')}>
            <Bookmark />
            Saved sources{ws.bookmarks.length > 0 && <small>{ws.bookmarks.length}</small>}
          </button>
          <button onClick={() => show('prompts')}>
            <BookOpenText />
            Prompt library
          </button>
        </nav>
        <div className="history">
          <h3>Recent chats</h3>
          {!ws.threads.length && (
            <div className="empty">
              <History size={17} />
              <span>Your chats will appear here</span>
            </div>
          )}
          {ws.threads.map((t) => (
            <div className={'thread ' + (t.id === thread ? 'current' : '')} key={t.id}>
              <button title={t.title} onClick={() => loadChat(t.id)}>
                <MessageSquare size={15} />
                <span>{t.title}</span>
              </button>
              <button
                className="icon"
                title="Manage chat"
                onClick={() => {
                  setEditing(t)
                  show('edit')
                }}
              >
                <Ellipsis />
              </button>
            </div>
          ))}
        </div>
        <button className="account" onClick={() => show('account')}>
          <span className="avatar">
            {ws.name ? ws.name.slice(0, 2).toUpperCase() : <UserRound size={19} />}
          </span>
          <span>
            <strong>{ws.name || 'Guest researcher'}</strong>
            <small>
              {ws.name
                ? 'Personal workspace'
                : ws.signups
                  ? 'Sign in or create account'
                  : 'Sign in'}
            </small>
          </span>
          <ChevronsUpDown size={16} />
        </button>
      </aside>
      <main>
        <header className="toolbar">
          <button className="icon mobile" title="Open navigation" onClick={() => setMobile(true)}>
            <Menu />
          </button>
          <button className="mobile mobile-logo" title="Solvio · New chat" onClick={newChat}>
            <Mark size={24} />
            Solvio
          </button>
          {collapsed && (
            <button
              className="icon desktop"
              title="Expand sidebar"
              onClick={() => setCollapsed(false)}
            >
              <PanelLeft />
            </button>
          )}
          <button className="model" title="Model and reasoning" onClick={() => show('model')}>
            {target?.cloud ? <Cloud size={18} /> : <Monitor size={18} />}
            <span>{target?.model || (ws.model ? 'Select model' : 'Connecting…')}</span>
            {reasoning !== 'default' && <small>{effortName(reasoning)}</small>}
            <ChevronDown size={15} />
          </button>
          <div className="spacer" />
          {current && (
            <button
              title="Export chat"
              className="icon"
              disabled={busy}
              onClick={() => exportChat(current.title, turns)}
            >
              <Download />
            </button>
          )}
          <button className="privacy" title="Data privacy" onClick={() => show('privacy')}>
            <ShieldCheck size={17} />
            <span>Data privacy</span>
          </button>
          <button className="icon" title="Help" onClick={() => show('help')}>
            <CircleHelp />
          </button>
        </header>
        {home ? (
          <div className="home">
            <div className="welcome">
              <Helix />
              <h1>What are you researching?</h1>
              {composer}
              <div className="suggestion-title row">
                <span>Suggested prompts</span>
                <button
                  title="Show other suggestions"
                  onClick={() => setGroup((group + 3) % prompts.length)}
                >
                  <RefreshCw size={14} />
                  Shuffle
                </button>
              </div>
              <div className="suggestions">
                {prompts.slice(group, group + 3).map((p) => (
                  <button key={p.label} onClick={() => pick(p)}>
                    <span className="card-heading">
                      <span className={'tile ' + p.topic}>
                        <p.icon size={18} />
                      </span>
                      {p.label}
                      <ArrowUpRight size={16} />
                    </span>
                    <span>{p.question}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>
        ) : (
          <>
            <div
              className="transcript"
              ref={scroll}
              onScroll={(e) => {
                const el = e.currentTarget
                atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 85
              }}
            >
              <div className="line-length">
                {turns.map((t) => (
                  <Exchange
                    key={t.id}
                    turn={t}
                    progress={progress}
                    busy={busy}
                    inspect={(index) => setReading({ turn: t.id, index })}
                    retry={() => {
                      setText(t.question)
                      setFile(t.attachment)
                      setRoute(t.route)
                      setReasoning(t.reasoning)
                      setSources(t.tools)
                      setMode(t.mode)
                      focus()
                    }}
                  />
                ))}
              </div>
            </div>
            <div className="dock line-length">{composer}</div>
          </>
        )}
        <footer>
          {ws.cloudOnly ? 'Cloud only · ' : target?.cloud ? 'Remote inference · ' : ''}Research
          only. Verify findings and exclude sensitive data.
        </footer>
      </main>
      {selected && reading && (
        <Records
          list={selected.sources}
          active={reading.index}
          setActive={(index) => setReading({ ...reading, index })}
          bookmarks={ws.bookmarks}
          toggle={toggle}
          close={() => setReading(null)}
          busy={busy}
        />
      )}
      {panel && (
        <Modal title={labels[panel]} close={close}>
          {panel === 'model' && ws.models.length ? (
            <ModelPicker
              models={ws.models}
              current={target || ws.models[0]}
              reasoning={target?.levels.includes(reasoning) ? reasoning : 'default'}
              apply={(id, level) => {
                setRoute(id)
                setReasoning(level)
                close()
              }}
            />
          ) : panel === 'sources' ? (
            <SourcePicker
              tools={ws.tools}
              selected={sources}
              apply={(items) => {
                setSources(items)
                close()
              }}
            />
          ) : panel === 'account' ? (
            <Account ws={ws} />
          ) : panel === 'edit' ? (
            <form
              className="stack"
              onSubmit={(e) => {
                e.preventDefault()
                const name = String(new FormData(e.currentTarget).get('title')).trim()
                if (name) manage(name)
              }}
            >
              <label>
                Chat title
                <input name="title" maxLength={120} defaultValue={editing?.title} required />
              </label>
              <button className="primary">
                <PencilLine />
                Rename chat
              </button>
              <button className="danger" type="button" onClick={() => show('delete')}>
                <Trash2 />
                Delete chat
              </button>
            </form>
          ) : panel === 'delete' ? (
            <>
              <p>
                “{editing?.title}” and its attachments will be removed permanently. Saved sources
                will remain.
              </p>
              <button className="danger" onClick={() => manage()}>
                Delete permanently
              </button>
            </>
          ) : ['prompts', 'search', 'library'].includes(panel) ? (
            <Catalog {...{ ws, panel, pick, toggle }} open={loadChat} />
          ) : (
            <Info panel={panel} ws={target ? { ...ws, ...target } : ws} />
          )}
          {error && <p className="notice">{error}</p>}
        </Modal>
      )}
      {error && !panel && (
        <div className="toast" role="alert">
          {error}
          <button onClick={() => setError('')}>
            <X size={16} />
          </button>
        </div>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
