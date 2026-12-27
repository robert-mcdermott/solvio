import { ChevronDown } from 'lucide-react'
import { useEffect, useState } from 'react'
import { api } from './api'
import { languageName, type LabMethod, type MethodDetail } from './methodMatch'

type Decide = (method: LabMethod, action: string, extra?: object) => Promise<LabMethod | null>

function Decisions({
  method,
  decide,
  use,
}: {
  method: LabMethod
  decide: Decide
  use: (method: LabMethod) => void
}) {
  const [asking, ask] = useState<'return' | 'retire' | 'delete' | 'edit'>()
  const [note, setNote] = useState('')
  const [name, setName] = useState(method.name)
  const [about, setAbout] = useState(method.about)
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  async function act(action: string, extra?: object) {
    wait(true)
    fail('')
    try {
      await decide(method, action, extra)
      ask(undefined)
      setNote('')
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const can = (name: LabMethod['can'][number]) => method.can.includes(name)
  if (asking === 'edit')
    return (
      <form
        className="method-edit"
        onSubmit={(e) => {
          e.preventDefault()
          void act('edit', { name, about })
        }}
      >
        <label className="method-field">
          Name
          <input
            required
            minLength={3}
            maxLength={80}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label className="method-field">
          When to use it
          <textarea
            required
            rows={4}
            minLength={10}
            maxLength={600}
            value={about}
            onChange={(e) => setAbout(e.target.value)}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <div className="task-actions">
          <button className="primary" disabled={busy}>
            Save
          </button>
          <button className="link" type="button" onClick={() => ask(undefined)}>
            Cancel
          </button>
        </div>
      </form>
    )
  if (asking) {
    const text = {
      return: ['Send back', 'What should change?'],
      retire: ['Retire method', 'Why is it retired? Optional'],
      delete: ['Delete method', ''],
    }[asking]
    return (
      <form
        className="method-edit"
        onSubmit={(e) => {
          e.preventDefault()
          void act(asking, asking === 'delete' ? {} : { note })
        }}
      >
        {asking === 'delete' ? (
          <p>Delete “{method.name}”? Results it already gave stay in their chats.</p>
        ) : (
          <label className="method-field">
            {text[1]}
            <textarea
              autoFocus
              rows={2}
              maxLength={500}
              required={asking === 'return'}
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </label>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="task-actions">
          <button className={asking === 'delete' ? 'danger' : 'primary'} disabled={busy}>
            {text[0]}
          </button>
          <button className="link" type="button" onClick={() => ask(undefined)}>
            Cancel
          </button>
        </div>
      </form>
    )
  }
  return (
    <>
      {error && <p role="alert">{error}</p>}
      <div className="task-actions">
        {can('review') && (
          <button className="primary" disabled={busy} onClick={() => void act('approve')}>
            Approve for the lab
          </button>
        )}
        {can('review') && (
          <button className="subtle" disabled={busy} onClick={() => ask('return')}>
            Send back
          </button>
        )}
        {can('share') && (
          <button className="primary" disabled={busy} onClick={() => void act('share')}>
            Share for review
          </button>
        )}
        {can('run') && (
          <button className="subtle" disabled={busy} onClick={() => use(method)}>
            Use on a file
          </button>
        )}
        {can('edit') && (
          <button className="link" disabled={busy} onClick={() => ask('edit')}>
            Edit description
          </button>
        )}
        {can('retire') && (
          <button className="link" disabled={busy} onClick={() => ask('retire')}>
            Retire
          </button>
        )}
        {can('delete') && (
          <button className="link" disabled={busy} onClick={() => ask('delete')}>
            Delete
          </button>
        )}
      </div>
    </>
  )
}

function MethodView({
  id,
  decide,
  use,
  back,
}: {
  id: string
  decide: Decide
  use: (method: LabMethod) => void
  back?: () => void
}) {
  const [method, load] = useState<MethodDetail>()
  const [error, fail] = useState('')
  useEffect(() => {
    let current = true
    api<{ method: MethodDetail }>('code/methods/' + id).then(
      (found) => current && load(found.method),
      (e) => current && fail((e as Error).message),
    )
    return () => {
      current = false
    }
  }, [id])
  if (error) return <p role="alert">{error}</p>
  if (!method) return <p role="status">Loading…</p>
  const act: Decide = async (m, action, extra) => {
    const next = await decide(m, action, extra)
    if (next) load({ ...method, ...next })
    else back?.()
    return next
  }
  return (
    <section className="method-view" aria-label={method.name}>
      {back && (
        <button className="link" onClick={back}>
          All methods
        </button>
      )}
      <h3>{method.name}</h3>
      <p>
        {method.label} · version {method.version} · by {method.author}
      </p>
      <p>{method.about}</p>
      {method.note && (
        <p className="notice">
          {method.state === 'own' && method.reviewer && method.reviewer + ' sent it back. '}
          {method.note}
        </p>
      )}
      {method.can.includes('review') && (
        <p>
          <strong>Before you approve</strong> · Read the program, check that the description says
          when not to use it, and look at the test below. You can also run it on a file first. Your
          name will appear on every result.
        </p>
      )}
      <Decisions key={method.state} method={method} decide={act} use={use} />
      <h4>Test on made-up data</h4>
      <div className="table-wrap generated">
        <table>
          <thead>
            <tr>
              <th>Estimate</th>
              <th>Planted</th>
              <th>Found</th>
            </tr>
          </thead>
          <tbody>
            {method.example.found.map((r) => (
              <tr key={r.name}>
                <td>{r.name}</td>
                <td>{r.planted}</td>
                <td>{r.found}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <h4>What it reads</h4>
      {method.inputs.map((input) => (
        <div key={input.name}>
          <p>
            {input.name}
            {input.about && ' · ' + input.about}
          </p>
          <ul>
            {input.columns.map((c) => (
              <li key={c.name}>
                <code>{c.name}</code> · {c.type}
                {c.about && ' · ' + c.about}
                {c.values && ' · expects ' + c.values.join(', ')}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <details className="trace code-attempts" open={method.can.includes('review')}>
        <summary>
          <ChevronDown size={15} /> {languageName[method.language]} program
          {method.origin.model && ' · written by ' + method.origin.model}
        </summary>
        <button
          className="link"
          onClick={() => void navigator.clipboard.writeText(method.program)}
        >
          Copy code
        </button>
        <pre tabIndex={0} aria-label="Program">
          <code>{method.program}</code>
        </pre>
      </details>
      {method.example.files.map((f) => (
        <details key={f.name} className="trace code-attempts">
          <summary>
            <ChevronDown size={15} /> Example data · {f.name}
          </summary>
          <pre tabIndex={0}>{f.data.split('\n').slice(0, 40).join('\n')}</pre>
        </details>
      ))}
      {!!method.origin.checks?.length && (
        <details className="trace">
          <summary>
            <ChevronDown size={15} /> Checks of the original analysis
          </summary>
          <ul>
            {method.origin.checks.map((c) => (
              <li key={c.name}>
                {{ passed: 'Passed', failed: 'Failed', skipped: 'Not tested' }[c.state]} · {c.name}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

export function LabMethods({
  methods,
  lab,
  initial,
  decide,
  use,
}: {
  methods: LabMethod[]
  lab: boolean
  initial?: string
  decide: Decide
  use: (method: LabMethod) => void
}) {
  const [open, setOpen] = useState(initial)
  if (open)
    return (
      <MethodView id={open} decide={decide} use={use} back={() => setOpen(undefined)} />
    )
  const groups = [
    { title: 'Waiting for your review', items: methods.filter((m) => m.can.includes('review')) },
    { title: 'Reviewed', items: methods.filter((m) => m.state === 'approved') },
    {
      title: 'Shared, not reviewed yet',
      items: methods.filter((m) => m.state === 'proposed' && !m.can.includes('review')),
    },
    {
      title: lab ? 'Only visible to you' : '',
      items: methods.filter((m) => m.state === 'own'),
    },
  ].filter((g) => g.items.length)
  return (
    <div className="method-list">
      <p>
        A saved method runs the same program on new files without a model.{' '}
        {lab && 'A second person reviews it before it counts as a lab method.'}
      </p>
      {!groups.length && (
        <p>
          Nothing saved yet. Ask a question about a file, let Solvio write code for it, then choose
          Save as a method under the result.
        </p>
      )}
      {groups.map((g) => (
        <section key={g.title}>
          {g.title && <h4>{g.title}</h4>}
          <ul>
            {g.items.map((m) => (
              <li key={m.id}>
                <button className="link" onClick={() => setOpen(m.id)}>
                  {m.name}
                </button>
                <small>
                  {m.state === 'approved'
                    ? 'Reviewed by ' + m.reviewer
                    : m.mine
                      ? m.note
                        ? 'Sent back by ' + m.reviewer
                        : ''
                      : 'By ' + m.author}
                  {m.version > 1 && ' · version ' + m.version}
                </small>
                <span>{m.question}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

export { MethodView }
