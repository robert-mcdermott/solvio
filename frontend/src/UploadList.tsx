import { useEffect, useRef, useSyncExternalStore } from 'react'
import { Pause, Play, X } from 'lucide-react'
import { api, labId, request, sendPart } from './api'
import { timeLeft, unsent, Uploads, type Stored, type Upload } from './backgroundUploads'
import type { Inventory } from './libraryInput'
import { sizeText } from './fileSpaces'

// One queue for the whole page, so uploads continue while the person works in a chat.
export const uploads = new Uploads({
  start: (details) => api<Stored>('files/uploads', 'POST', details),
  state: (id) => api<Stored>('files/uploads/' + id),
  send: (id, number, part, sent, signal) =>
    sendPart('files/uploads/' + id + '/' + number, part, sent, signal),
  finish: (id, details) => api<Inventory | Stored>('files/uploads/' + id, 'POST', details),
  cancel: (id) => api<Inventory>('files/uploads/' + id, 'DELETE'),
  list: async () => (await request('files')).json(),
})
export const ownSpace = labId === null ? undefined : 'lab'

// Tests render parts of the page without a browser.
if (typeof window !== 'undefined') {
  window.addEventListener('online', uploads.online)
  window.addEventListener('beforeunload', (e) => {
    if (unsent(uploads.snapshot())) e.preventDefault()
  })
}

export const useUploads = () => useSyncExternalStore(uploads.subscribe, uploads.snapshot)

// The share that arrived, next to Files in the sidebar.
export function UploadBadge() {
  const active = useUploads().filter((u) => unsent([u]) || u.state === 'checking')
  if (!active.length) return null
  const size = active.reduce((n, u) => n + u.size, 0)
  const sent = active.reduce((n, u) => n + (u.state === 'checking' ? u.size : u.sent), 0)
  const share = Math.floor((sent / size) * 100) + '%'
  return (
    <small className="run-count" aria-label={'Uploading, ' + share}>
      {share}
    </small>
  )
}

function status(u: Upload) {
  const amount = sizeText(u.sent) + ' of ' + sizeText(u.size)
  switch (u.state) {
    case 'waiting':
      return u.sent ? 'Waiting at ' + amount : 'Waiting · ' + sizeText(u.size)
    case 'sending':
      return amount + (u.left === undefined ? '' : ' · ' + timeLeft(u.left))
    case 'offline':
      return amount + ' · ' + u.message
    case 'checking':
      return 'All of it arrived. Checking the file… ' + Math.floor((u.sent / u.size) * 100) + '%'
    case 'paused':
      if (u.file) return 'Paused at ' + amount
      return (
        amount + ' arrived. To continue, choose the same file' +
        (u.until
          ? ' by ' + new Date(u.until).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
          : '') + '.'
      )
    default:
      return u.message
  }
}

export function UploadList({ title, report }: {
  title: (project: string | null) => string
  report: (problem: string) => void
}) {
  const list = useUploads()
  const picker = useRef<HTMLInputElement>(null)
  const target = useRef(0)
  if (!list.length) return null
  return (
    <section className="file-uploads" aria-label="Uploads">
      <input
        ref={picker}
        type="file"
        hidden
        aria-label="Choose the same file to continue"
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) report(uploads.choose(target.current, file) ?? '')
        }}
      />
      {list.map((u) => {
        const share = Math.min(100, (u.sent / u.size) * 100)
        const place = [title(u.space && u.space !== 'lab' ? u.space : null), u.folder]
        const halted = u.state === 'failed' || u.state === 'changed' || u.state === 'labeled'
        return (
          <div className={'file-upload' + (halted ? ' halted' : '')} key={u.key}>
            <div>
              <b>{u.name}</b> <small>to {place.filter(Boolean).join(' / ')}</small>
              <span
                className="file-bar"
                role="progressbar"
                aria-label={u.name}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.floor(share)}
              >
                <i style={{ width: share + '%' }} />
              </span>
              <small>{status(u)}</small>
            </div>
            {unsent([u]) && (
              <button type="button" className="subtle" aria-label={'Pause ' + u.name} onClick={() => uploads.pause(u.key)}>
                <Pause /> Pause
              </button>
            )}
            {u.state === 'changed' && (
              <button type="button" className="subtle" onClick={() => void uploads.replace(u.key)}>
                Save as newer version
              </button>
            )}
            {u.state === 'labeled' && (
              <button type="button" className="subtle" onClick={() => void uploads.unlabel(u.key)}>
                Save without the label
              </button>
            )}
            {(u.state === 'failed' || (u.state === 'paused' && u.file)) && (
              <button
                type="button"
                className="subtle"
                aria-label={(halted ? 'Try again ' : 'Resume ') + u.name}
                onClick={() => uploads.resume(u.key)}
              >
                <Play /> {halted ? 'Try again' : 'Resume'}
              </button>
            )}
            {u.state === 'paused' && !u.file && (
              <button
                type="button"
                className="subtle"
                onClick={() => {
                  target.current = u.key
                  picker.current?.click()
                }}
              >
                Choose the file
              </button>
            )}
            <button type="button" className="icon" aria-label={'Cancel ' + u.name} title="Cancel this upload" onClick={() => void uploads.cancel(u.key)}>
              <X />
            </button>
          </div>
        )
      })}
    </section>
  )
}

// Keep a list of files current while uploads finish in the background.
export function useReceived(receive: (next: Inventory, name: string) => void) {
  const latest = useRef(receive)
  latest.current = receive
  useEffect(() => uploads.received((next, name) => latest.current(next, name)), [])
}
