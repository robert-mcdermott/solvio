import { useEffect, useRef, useState } from 'react'
import { Database, Download, ShieldCheck } from 'lucide-react'
import { api, download } from './api'
import { checkSnapshot, matches, type PublicTable, type Snapshot } from './publicTables'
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
  open,
}: {
  items: PublicTable[]
  open: (file: File, snapshot: Snapshot) => void
}) {
  const [id, choose] = useState(items[0]?.id)
  const [permit, setPermit] = useState<Permit>()
  const [snapshot, setSnapshot] = useState<{ data: Snapshot; file: File }>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const live = useRef(false)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])
  const item = items.find((source) => source.id === id)
  if (!item) return null
  const { version, mode } = item
  const reviewed = permit && matches(permit.source, item)
  const ready = snapshot && matches(snapshot.data.source, item)
  function reset(next: string) {
    choose(next)
    setPermit(undefined)
    setSnapshot(undefined)
    setError('')
  }
  async function proceed() {
    if (!item || busy) return
    if (ready) {
      open(snapshot.file, snapshot.data)
      return
    }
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
    <details className="public-tables">
      <summary>
        <Database size={16} />
        Import a public dataset
      </summary>
      <label>
        Approved source
        <select disabled={busy} value={id} onChange={(e) => reset(e.target.value)}>
          {items.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title} · {s.rows} rows
            </option>
          ))}
        </select>
      </label>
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
              The server will request this file once. No chat text, table values or account details
              go to the source.
            </p>
            <code>GET {item.url}</code>
            {reviewed && (
              <p role="status">
                Review required · This approval covers only the file above and expires in 10
                minutes. Analysis jobs stay offline.
              </p>
            )}
          </>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="public-actions">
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
        {!busy && (reviewed || ready) && (
          <button className="link" onClick={() => reset(id)}>
            {ready ? 'Discard' : 'Cancel review'}
          </button>
        )}
      </div>
    </details>
  )
}

export function Provenance({ data }: { data: Snapshot }) {
  const { csv, source, ...meta } = data
  return (
    <details className="public-tables">
      <summary>
        <ShieldCheck size={16} />
        Verified source · {source.title}
      </summary>
      <Citation item={source} />
      <div>
        Retrieved {new Date(meta.retrieved).toLocaleString()} · {source.rows} rows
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
