import { useCallback, useEffect, useRef, useState } from 'react'
import { Check, Copy, ExternalLink, Plus, Server } from 'lucide-react'
import { api } from './api'
import {
  advice,
  limitsFrom,
  limitsLabel,
  loopback,
  machineLabel,
  runsLabel,
  settingUp,
  stateLabel,
  type Fleet,
  type Limits,
  type Worker,
} from './workerFleet'
import './workers.css'

const GUIDE = 'https://robert-mcdermott.github.io/solvio/workers.html'
const standard: Limits = { cpus: 4, memoryMB: 8192, seconds: 600, filesGB: 50 }

function Command({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="worker-command">
      <code>{text}</code>
      <button
        type="button"
        className="subtle"
        onClick={() =>
          void navigator.clipboard.writeText(text).then(() => {
            setCopied(true)
            window.setTimeout(() => setCopied(false), 2000)
          })
        }
      >
        {copied ? <Check size={15} /> : <Copy size={15} />}
        {copied ? 'Copied' : 'Copy'}
      </button>
    </div>
  )
}

function Programs({ code, builtin, choose }: {
  code: boolean
  builtin: boolean
  choose: (code: boolean, builtin: boolean) => void
}) {
  return (
    <fieldset>
      <legend>What it runs</legend>
      <label className="worker-choice">
        <input type="checkbox" checked={code} onChange={(e) => choose(e.target.checked, builtin)} />
        <span>
          Generated programs
          <small>Python and R that a model writes for a question. Every signed-in person can use this in chat.</small>
        </span>
      </label>
      <label className="worker-choice">
        <input type="checkbox" checked={builtin} onChange={(e) => choose(code, e.target.checked)} />
        <span>
          Built-in lab analyses
          <small>
            Solvio’s own methods, checked in both R and Python, for the shared projects of one lab.
            You can add this later.
          </small>
        </span>
      </label>
    </fieldset>
  )
}

function LimitFields({ limits }: { limits: Limits }) {
  return (
    <div className="worker-limits">
      <label>
        CPUs
        <input name="cpus" type="number" min={1} max={64} required defaultValue={limits.cpus} />
      </label>
      <label>
        Memory (GB)
        <input name="memory" type="number" min={0.5} max={256} step={0.5} required
          defaultValue={limits.memoryMB / 1024} />
      </label>
      <label>
        Longest run (minutes)
        <input name="minutes" type="number" min={1} max={60} required
          defaultValue={limits.seconds / 60} />
      </label>
      <label>
        Space for files (GB)
        <input name="files" type="number" min={0} max={100000} required defaultValue={limits.filesGB} />
      </label>
      <small>
        A worker keeps copies of library files over 50 MB and of Parquet files, so that it fetches them only once. It
        always leaves part of its disk free. Enter 0 to keep none.
      </small>
    </div>
  )
}

function AddWorker({ fleet, add, cancel }: {
  fleet: Fleet
  add: (data: unknown) => Promise<boolean>
  cancel: () => void
}) {
  const here = loopback(window.location.hostname)
  const [ssh, setSsh] = useState(fleet.ssh && here)
  const [runs, setRuns] = useState({ code: true, builtin: false })
  const [working, setWorking] = useState(false)
  return (
    <form
      className="stack worker-form"
      onSubmit={(e) => {
        e.preventDefault()
        const form = new FormData(e.currentTarget)
        const text = (name: string) => String(form.get(name) ?? '').trim()
        setWorking(true)
        void add({
          name: text('name'),
          ...runs,
          limits: limitsFrom(form),
          connection: ssh ? 'ssh' : 'network',
          server: ssh ? '' : text('server'),
          host: ssh ? text('host') : '',
          lab: runs.builtin ? text('lab') : '',
        }).then((ok) => { if (!ok) setWorking(false) })
      }}
    >
      <label>
        Name
        <input name="name" required maxLength={48} pattern="[a-zA-Z0-9][a-zA-Z0-9_\-]*"
          title="Letters, digits, - and _" placeholder="lab-server" autoComplete="off" />
      </label>
      {fleet.ssh && (
        <fieldset>
          <legend>How it reaches this Solvio</legend>
          <label className="worker-choice">
            <input type="radio" name="way" checked={ssh} onChange={() => setSsh(true)} />
            <span>
              Over SSH from this computer
              <small>For a Solvio that runs on your own computer. Needs SSH key sign-in to the worker.</small>
            </span>
          </label>
          <label className="worker-choice">
            <input type="radio" name="way" checked={!ssh} onChange={() => setSsh(false)} />
            <span>
              Directly, at Solvio’s web address
              <small>For a Solvio that other machines can open with https://</small>
            </span>
          </label>
        </fieldset>
      )}
      {ssh ? (
        <label>
          SSH login of the worker
          <input name="host" required maxLength={200} placeholder="name@server" autoComplete="off" />
        </label>
      ) : (
        <label>
          Address of this Solvio, as the worker sees it
          <input name="server" required maxLength={300} placeholder="https://solvio.example.org"
            defaultValue={here ? '' : window.location.origin} />
        </label>
      )}
      <Programs {...runs} choose={(code, builtin) => setRuns({ code, builtin })} />
      {runs.builtin && !fleet.fixed && !!fleet.labs.length && (
        <label>
          Lab whose projects use the built-in analyses
          <select name="lab" defaultValue={fleet.lab ?? fleet.labs[0].id}>
            {fleet.labs.map((lab) => <option key={lab.id} value={lab.id}>{lab.name}</option>)}
          </select>
          <small>All workers serve the same lab.</small>
        </label>
      )}
      {/* The fields stay in the form while hidden, so their standard values are sent. */}
      <details hidden={!runs.code}>
        <summary>Limits for each generated program</summary>
        <LimitFields limits={standard} />
      </details>
      <div className="row worker-buttons">
        <button type="button" className="subtle" onClick={cancel}>Cancel</button>
        <button className="primary" disabled={working || !(runs.code || runs.builtin)}>
          Get the setup command
        </button>
      </div>
    </form>
  )
}

function Setup({ worker, command, done }: {
  worker: Worker
  command: string
  done: () => void
}) {
  const ssh = worker.connection === 'ssh'
  const connected = ['ready', 'busy', 'paused'].includes(worker.state)
  return (
    <section className="worker-setup" aria-label={`Set up ${worker.name}`}>
      <h3>Set up {worker.name}</h3>
      <ol>
        <li>
          {ssh ? (
            <>Open a terminal <strong>on the computer that runs Solvio</strong>, in the Solvio folder.</>
          ) : (
            <>
              Sign in <strong>on the worker</strong>, a Linux server with Docker or Podman and
              Python 3. Use an ordinary account.
            </>
          )}
        </li>
        <li>
          Paste this command. It works once, within 24 hours.
          <Command text={command} />
        </li>
        <li>
          Wait for <strong>Ready</strong> below. The first time takes about 10 to 20 minutes.
          {ssh && ' Keep the command running while you use Solvio.'}
        </li>
      </ol>
      <p className="worker-now" data-state={worker.state} role="status">
        <strong>{stateLabel(worker)}</strong>
        {worker.step && <span>{worker.step}</span>}
      </p>
      {worker.state === 'failed' && <p>{'Fix this, then run the same command again.'}</p>}
      <button className={connected ? 'primary' : 'subtle'} onClick={done}>
        {connected ? 'Done' : 'Back to the list'}
      </button>
    </section>
  )
}

function Row({ worker, fleet, act }: {
  worker: Worker
  fleet: Fleet
  act: (worker: Worker, data: Record<string, unknown>) => Promise<boolean>
}) {
  const [mode, setMode] = useState<'settings' | 'remove' | 'move' | undefined>()
  const [runs, setRuns] = useState({ code: worker.code, builtin: worker.builtin })
  const [working, setWorking] = useState(false)
  const run = async (data: Record<string, unknown>) => {
    setWorking(true)
    if (await act(worker, data)) setMode(undefined)
    setWorking(false)
  }
  const next = advice(worker, window.location.port)
  const enrolled = worker.managed && !['waiting', 'expired'].includes(worker.state)
  const repeat = ['stopped', 'failed'].includes(worker.state) || !!worker.update
  const installed = !['waiting', 'expired', 'setup', 'stopped', 'failed'].includes(worker.state)
  return (
    <li className="worker-row" data-state={worker.state}>
      <div className="row">
        <strong>{worker.name}</strong>
        <span className="worker-state">{stateLabel(worker)}</span>
      </div>
      {worker.step && (
        <p className={worker.failed ? 'notice' : 'worker-step'}>
          {worker.failed && installed && 'The last update failed: '}
          {worker.step}
        </p>
      )}
      <small>{runsLabel(worker)}</small>
      {worker.machine && <small>{machineLabel(worker)}</small>}
      {worker.code && worker.limits && <small>{limitsLabel(worker.limits)}</small>}
      {!worker.managed && (
        <small>Registered by hand. Its settings are in its own file on the worker.</small>
      )}
      {next && !settingUp(worker) && <p>{next}</p>}
      {repeat && worker.command && !settingUp(worker) && <Command text={worker.command} />}
      <div className="worker-actions">
        {installed && (
          <button className="link" disabled={working}
            onClick={() => void run({ action: worker.state === 'paused' ? 'resume' : 'pause' })}>
            {worker.state === 'paused' ? 'Resume' : 'Pause'}
          </button>
        )}
        {worker.managed && (
          <button className="link" disabled={working} aria-expanded={mode === 'settings'}
            onClick={() => setMode(mode === 'settings' ? undefined : 'settings')}>Settings</button>
        )}
        {worker.managed && !enrolled && (
          <button className="link" disabled={working} onClick={() => void run({ action: 'code' })}>
            Get a new setup command
          </button>
        )}
        {enrolled && installed && (
          <button className="link" disabled={working} aria-expanded={mode === 'move'}
            onClick={() => setMode(mode === 'move' ? undefined : 'move')}>Set up again</button>
        )}
        <button className="link" disabled={working} aria-expanded={mode === 'remove'}
          onClick={() => setMode(mode === 'remove' ? undefined : 'remove')}>Remove</button>
      </div>
      {mode === 'settings' && worker.limits && (
        <form className="stack worker-form" onSubmit={(e) => {
          e.preventDefault()
          void run({ action: 'settings', ...runs, limits: limitsFrom(new FormData(e.currentTarget)) })
        }}>
          <Programs {...runs} choose={(code, builtin) => setRuns({ code, builtin })} />
          {runs.builtin && !worker.builtin && fleet.lab && (
            <small>
              Used by projects in {fleet.labs.find((l) => l.id === fleet.lab)?.name ?? 'the lab of your workers'}.
            </small>
          )}
          <div hidden={!runs.code}><LimitFields limits={worker.limits} /></div>
          <button className="primary" disabled={working || !(runs.code || runs.builtin)}>Save</button>
        </form>
      )}
      {mode === 'move' && (
        <div className="notice stack">
          <span>
            This gives you a new one-time command, for a replacement machine or a fresh start. The
            worker that is there now is disconnected when the command runs.
          </span>
          <button className="primary" disabled={working} onClick={() => void run({ action: 'code' })}>
            Get the setup command
          </button>
        </div>
      )}
      {mode === 'remove' && (
        <div className="notice stack">
          <span>
            Solvio refuses {worker.name} from now on.
            {worker.busy && ' The job it is running is lost.'}
            {enrolled && ' To delete its files as well, run this on the worker afterwards:'}
          </span>
          {enrolled && <Command text="python3 ~/.solvio-worker/setup.py --remove" />}
          <button className="primary" disabled={working} onClick={() => void run({ action: 'remove' })}>
            Remove {worker.name}
          </button>
        </div>
      )}
    </li>
  )
}

/** Administrators add, watch and change the servers that run analyses. */
export function Workers({ changed }: { changed: () => void }) {
  const [fleet, setFleet] = useState<Fleet>()
  const [adding, setAdding] = useState(false)
  const [setup, setSetup] = useState<{ id: number; command: string }>()
  const [error, setError] = useState('')
  const [lost, setLost] = useState(false)
  const latest = useRef(0)
  const told = useRef(changed)
  told.current = changed
  const load = useCallback(async () => {
    const serial = ++latest.current
    try {
      const now = await api<Fleet>('workers')
      if (serial !== latest.current) return
      setFleet(now)
      setLost(false)
    } catch (e) {
      if (serial !== latest.current) return
      setLost(true)
      setError((old) => old || (e as Error).message)
    }
  }, [])
  // The chat offers generated programs as soon as a worker is ready for them.
  const states = fleet?.workers.map((w) => w.id + w.state).join()
  useEffect(() => told.current(), [states])
  const soon = !!setup || !!fleet?.workers.some(settingUp)
  useEffect(() => {
    void load()
    const timer = window.setInterval(() => void load(), soon ? 3000 : 10_000)
    return () => window.clearInterval(timer)
  }, [load, soon])
  async function send(path: string, data: unknown) {
    setError('')
    latest.current++
    try {
      const now = await api<Fleet>(path, 'POST', data)
      latest.current++
      setFleet(now)
      setSetup(now.added && now.setupCommand ? { id: now.added, command: now.setupCommand } : undefined)
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    }
  }
  if (!fleet) return error ? <p role="alert">{error}</p> : <p>Checking the workers.</p>
  const current = setup && fleet.workers.find((w) => w.id === setup.id)
  return (
    <div className="worker-panel stack">
      {!current && (
        <p>
          A worker is a Linux server that runs analyses for this Solvio. Researchers never pick one.
          Each job goes to a worker that is free.{' '}
          <a href={GUIDE} target="_blank" rel="noreferrer">Guide <ExternalLink size={13} /></a>
        </p>
      )}
      {lost && <p className="notice" role="status">Couldn’t check the workers. Trying again.</p>}
      {error && !lost && <p className="notice" role="alert">{error}</p>}
      {current && setup ? (
        <Setup worker={current} command={setup.command} done={() => setSetup(undefined)} />
      ) : adding ? (
        <AddWorker
          fleet={fleet}
          cancel={() => { setAdding(false); setError('') }}
          add={async (data) => {
            const ok = await send('workers', data)
            if (ok) setAdding(false)
            return ok
          }}
        />
      ) : (
        <>
          {fleet.workers.length ? (
            <ul className="worker-list">
              {fleet.workers.map((w) => (
                <Row key={w.id} worker={w} fleet={fleet}
                  act={(worker, data) => send('workers/' + worker.id, data)} />
              ))}
            </ul>
          ) : (
            <div className="worker-empty">
              <Server size={22} aria-hidden="true" />
              <strong>No workers yet</strong>
              <span>Add one so that Solvio can write and run code for questions in chat.</span>
            </div>
          )}
          <button className="primary" onClick={() => { setAdding(true); setError('') }}>
            <Plus /> Add a worker
          </button>
        </>
      )}
    </div>
  )
}
