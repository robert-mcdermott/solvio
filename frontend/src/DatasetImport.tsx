import { useEffect, useRef, useState } from 'react'
import { Database, Download, ShieldCheck } from 'lucide-react'
import { callLabel, type CallUsage } from './usage'
import { operations, index, type Plan } from './dataPlans'
import { api, download, request, type ResearchModel } from './api'
import {
  checkSnapshot,
  matches,
  type PublicTable,
  type Snapshot,
  localSuggestion,
  proposedTable,
  replayPublic,
  type PublicSession,
} from './publicTables'
import './public-tables.css'

type Permit = { approval: string; source: PublicTable }
function Citation({ item }: { item: PublicTable }) {
  return (
    <>
      <a href={item.reference} target="_blank" rel="noreferrer">
        {item.attribution}
      </a>{' '}
      · {item.license}
      {item.header && <div>Solvio adds column names and removes trailing blank lines.</div>}
    </>
  )
}

export function PublicTables({
  items,
  question,
  intent,
  model,
  reasoning,
  open,
}: {
  items: PublicTable[]
  question: string
  intent?: { id: string }
  model?: ResearchModel
  reasoning: string
  open: (file: File, session: PublicSession) => void
}) {
  const [id, choose] = useState(intent?.id ?? items[0]?.id)
  const [proposal, setProposal] = useState<{ plan?: Plan; source: string }>()
  const [ask, setAsk] = useState(question)
  const [expanded, setExpanded] = useState(!!intent)
  const controller = useRef<AbortController | null>(null)
  const [permit, setPermit] = useState<Permit>()
  const [snapshot, setSnapshot] = useState<{ data: Snapshot; file: File }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const live = useRef(false)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
      controller.current?.abort()
    }
  }, [])
  const item = items.find((source) => source.id === id)
  const mode = item?.mode
  const reviewed = item && permit && matches(permit.source, item)
  const ready = item && snapshot && matches(snapshot.data.source, item)
  function reset(next: string) {
    choose(next)
    setProposal(undefined)
    setPermit(undefined)
    setSnapshot(undefined)
    setError('')
  }
  async function suggest() {
    if (!model || busy || !ask.trim()) return
    reset('')
    setBusy(true)
    controller.current = new AbortController()
    try {
      const response = await request(
        'analysis/plan',
        'POST',
        {
          question: ask.trim(),
          target: 'dataset',
          route: model.id,
          provider: model.provider,
          model: model.model,
          reasoning,
          sources: items.map(({ id, version, title, fields }) => ({ id, version, title, fields })),
        },
        controller.current.signal,
      )
      const result: { plan: unknown; usage: CallUsage[] } = await response.json()
      const { item, plan } = proposedTable(result.plan, items)
      if (live.current) {
        choose(item.id)
        setProposal({
          plan,
          source: [model.model + ' suggestion', ...result.usage.map(callLabel)].join(' · '),
        })
      }
    } catch (e) {
      if (live.current) setError((e as Error).message)
    } finally {
      if (live.current) setBusy(false)
    }
  }
  async function replay(file: File) {
    setBusy(true)
    setError('')
    try {
      const restored = await replayPublic(file, items)
      if (live.current) open(restored.file, restored.session)
    } catch (e) {
      if (live.current) setError((e as Error).message)
    } finally {
      if (live.current) setBusy(false)
    }
  }
  async function proceed() {
    if (!item || busy) return
    if (ready) {
      const suggestion = proposal
        ? proposal.plan && { question: ask.trim(), source: proposal.source, plan: proposal.plan }
        : localSuggestion(ask.trim(), item)
      open(snapshot.file, { snapshot: snapshot.data, question: ask.trim(), suggestion })
      return
    }
    const version = item.version
    setError('')
    setBusy(true)
    try {
      if (mode === 'review' && !reviewed) {
        const data = await api<Permit>('analysis/datasets/review', 'POST', { id, version })
        if (!matches(data.source, item))
          throw Error('This source changed. Refresh to see the new version.')
        if (live.current) setPermit(data)
      } else {
        const data = await api<Snapshot>('analysis/datasets/import', 'POST', {
          id,
          version,
          ...(reviewed ? { approval: permit.approval } : {}),
        })
        const file = await checkSnapshot(data, item)
        if (live.current) setSnapshot({ file, data })
      }
    } catch (e) {
      if (live.current) {
        setPermit(undefined)
        setError((e as Error).message)
      }
    } finally {
      if (live.current) setBusy(false)
    }
  }
  return (
    <details
      className="public-tables"
      open={expanded}
      onToggle={(e) => setExpanded(e.currentTarget.open)}
    >
      <summary>
        <Database size={16} />
        Import a public dataset
      </summary>
      {!ready && !reviewed && model && (
        <details open={!!intent && !intent.id}>
          <summary>Match a table with {model.model}</summary>
          <label>
            Dataset question
            <textarea
              rows={3}
              maxLength={2000}
              disabled={busy}
              value={ask}
              onChange={(e) => {
                setAsk(e.target.value)
                reset('')
              }}
              placeholder="Find a public dataset and compare petal length by species."
            />
          </label>
          <p>
            One request to {model.provider} · {model.model} · {reasoning} reasoning. Only this
            question and the catalog below go to the model. No rows, URLs or chat history. Fetching
            a file is a separate step.
          </p>
          {items.map((s) => (
            <p key={s.id}>
              <strong>
                {s.title} ({s.id})
              </strong>{' '}
              · {s.fields.map((f) => f.id + ' ' + f.label + ' (' + f.kind + ')').join(', ')}
            </p>
          ))}
          <button
            className="subtle"
            disabled={busy || !ask.trim() || ask.length > 2000}
            onClick={suggest}
          >
            Suggest dataset and analysis
          </button>
        </details>
      )}
      {proposal && (
        <div role="status" className="catalog-suggestion">
          <strong>{proposal.source}</strong>
          {item && proposal.plan && (
            <p>
              {operations[proposal.plan.operation]} · {item.fields[index(proposal.plan.x)].label}
              {proposal.plan.y && ' / ' + item.fields[index(proposal.plan.y)].label}
            </p>
          )}
        </div>
      )}
      <label>
        Approved source
        <select disabled={busy} value={id} onChange={(e) => reset(e.target.value)}>
          <option value="">Choose a table</option>
          {items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title} · {s.rows} rows
            </option>
          ))}
        </select>
      </label>
      {item && (
        <div className="public-summary">
          <strong>
            {item.rows} rows · {item.columns} columns · {item.size.toLocaleString()} bytes
          </strong>
          <div>
            <Citation item={item} />
          </div>
          {ready ? (
            <strong role="status">
              <ShieldCheck size={16} />
              Verified · Ready for Data Chat
            </strong>
          ) : (
            <>
              <p>
                The server will request this file once. No chat text, table values or account
                details go to the source.
              </p>
              <code>GET {item.url}</code>
              <code>Version · {item.version.slice(0, 16)}…</code>
              {reviewed && (
                <p role="status">
                  Review required · This approval covers only the file above and expires in 10
                  minutes. Analysis jobs stay offline.
                </p>
              )}
            </>
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}
      <div className="public-actions">
        {item && (
          <button className="primary" disabled={busy} onClick={proceed}>
            {busy
              ? 'Working…'
              : ready
                ? 'Open in Data Chat'
                : reviewed
                  ? 'Approve & fetch'
                  : mode === 'review'
                    ? 'Review request'
                    : 'Fetch dataset'}
          </button>
        )}
        {!busy && (reviewed || ready) && (
          <button className="link" onClick={() => reset(id)}>
            {ready ? 'Discard' : 'Cancel review'}
          </button>
        )}
      </div>
      {!reviewed && !ready && (
        <label>
          Replay a public analysis from JSON
          <input
            type="file"
            disabled={busy}
            accept=".json"
            onChange={(event) => {
              const file = event.currentTarget.files?.[0]
              if (file) replay(file)
              event.currentTarget.value = ''
            }}
          />
          <small>
            Recheck the saved CSV and recalculate in this browser without fetching a table or
            calling a model.
          </small>
        </label>
      )}
    </details>
  )
}

export function Provenance({ data, replayed }: { data: Snapshot; replayed?: boolean }) {
  const { csv, source, ...meta } = data
  return (
    <details className="public-tables">
      <summary>
        <ShieldCheck size={16} />
        Verified source · {source.title}
      </summary>
      <Citation item={source} />
      <div>
        {replayed ? 'Saved retrieval time' : 'Retrieved'}{' '}
        {new Date(meta.retrieved).toLocaleString()} · {source.rows} rows
      </div>
      <code>Source SHA-256 · {source.sha256}</code>
      {meta.sha256 !== source.sha256 && <code>CSV SHA-256 · {meta.sha256}</code>}
      <div className="public-actions">
        <button className="subtle" onClick={() => download(source.id + '.csv', csv, 'text/csv')}>
          <Download size={15} />
          Table CSV
        </button>
        <button
          className="subtle"
          onClick={() =>
            download(
              source.id + '-source.json',
              JSON.stringify({ source, ...meta }, null, 2),
              'application/json',
            )
          }
        >
          Source JSON
        </button>
      </div>
    </details>
  )
}

export function DatasetPolicy({
  available,
  enabled,
  working,
  save,
}: {
  available: PublicTable[]
  enabled: PublicTable[]
  working: boolean
  save: (data: unknown) => Promise<boolean>
}) {
  const [rules, setRules] = useState<Record<string, PublicTable['mode'] | 'offline'>>(() =>
    Object.fromEntries(enabled.map((s) => [s.id, s.mode])),
  )
  if (!available.length) return null
  return (
    <details className="public-tables">
      <summary>
        <Database size={16} />
        Public dataset access
      </summary>
      <p>
        Choose what members can import into Data Chat. New sources start offline. Review requires a
        separate approval for each download. Analysis containers remain offline.
      </p>
      {available.map((s) => (
        <label key={s.id}>
          {s.title} · {new URL(s.url).hostname}
          <select
            disabled={working}
            value={rules[s.id] ?? 'offline'}
            onChange={(e) =>
              setRules({ ...rules, [s.id]: e.target.value as (typeof rules)[string] })
            }
          >
            <option value="offline">Offline</option>
            <option value="review">Review required</option>
            {s.mode === 'restricted' && <option value="restricted">Allow this file</option>}
          </select>
        </label>
      ))}
      <button
        className="primary"
        disabled={working}
        onClick={() =>
          save({
            action: 'datasets',
            datasets: Object.fromEntries(
              available
                .filter((s) => rules[s.id] && rules[s.id] !== 'offline')
                .map((s) => [s.id, { version: s.version, mode: rules[s.id] }]),
            ),
          })
        }
      >
        Save dataset access
      </button>
    </details>
  )
}
