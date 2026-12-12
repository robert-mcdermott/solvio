import { useState } from 'react'
import { api, type Lab } from './api'

type Batch = {
  chats: number
  turns: number
  attachments: number
  cutoff: string
  more: boolean
  preview?: string
}

export function Retention({
  lab,
  working,
  save,
  setBusy,
  refresh,
}: {
  lab: Lab
  working: boolean
  save: (data: unknown) => Promise<boolean>
  setBusy: (busy: boolean) => void
  refresh: () => Promise<void>
}) {
  const saved = String(lab.retentionDays ?? '')
  const [days, setDays] = useState(saved)
  const [batch, setBatch] = useState<Batch>()
  const [confirm, setConfirm] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const changed = saved !== days
  function reset() {
    setBatch(undefined)
    setConfirm('')
    setMessage('')
    setError('')
  }
  async function run(action: 'preview' | 'delete') {
    if (working || changed || (action === 'delete' && (!batch?.preview || confirm !== 'DELETE')))
      return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const data = await api<Batch>('lab/retention', 'POST', {
        action,
        revision: lab.revision,
        ...(action === 'delete' && { preview: batch?.preview, confirm }),
      })
      reset()
      if (action === 'preview') setBatch(data)
      else {
        setMessage(
          'Deleted ' +
            data.chats +
            (data.chats === 1 ? ' chat.' : ' chats.') +
            (data.more ? ' Preview the next batch to continue.' : ''),
        )
        await refresh().catch(() => setError('Reload the workspace to update your chat list.'))
      }
    } catch (e) {
      reset()
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="stack lab-limits">
      <small>
        Choose when the owner can manually delete inactive chats across this lab, including private
        chats of current and former members. Saving never deletes chats.
      </small>
      <form
        className="retention-days"
        onSubmit={(e) => {
          e.preventDefault()
          if (!working && changed)
            save({ action: 'retention', days: days === '' ? null : Number(days) })
        }}
      >
        <label>
          Keep for at least (days)
          <input
            type="number"
            value={days}
            min="1"
            max="36500"
            step="1"
            disabled={working}
            placeholder="Off"
            onChange={(e) => {
              reset()
              setDays(e.target.value)
            }}
          />
        </label>
        <button className="subtle" disabled={working || !changed}>
          {!days && saved ? 'Disable cleanup' : 'Save policy'}
        </button>
      </form>
      {saved && !changed && (
        <>
          <small>
            Only chats last changed before the cutoff qualify. Asking a question, moving or renaming
            a chat resets its age. Active runs are skipped. Clear the field and save to turn cleanup
            off.
          </small>
          {!batch?.preview && (
            <button className="subtle" disabled={working} onClick={() => run('preview')}>
              Preview cleanup
            </button>
          )}
        </>
      )}
      {message && (
        <div className="lab-ok" role="status">
          {message}
        </div>
      )}
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {batch && (
        <section className="stack retention-preview">
          <div role="status">
            <strong>{batch.chats ? 'Deletion preview' : 'No eligible chats'}</strong>
            <small>Before {batch.cutoff.slice(0, 10)} at 00:00 UTC</small>
          </div>
          {batch.preview && (
            <>
              <div className="retention-counts">
                <div>
                  <strong>{batch.chats}</strong>
                  <small>Chats</small>
                </div>
                <div>
                  <strong>{batch.turns}</strong>
                  <small>Turns</small>
                </div>
                <div>
                  <strong>{batch.attachments}</strong>
                  <small>Attachments</small>
                </div>
              </div>
              {batch.more && (
                <small>
                  Only the oldest 100 eligible chats are in this batch. Review further batches
                  separately.
                </small>
              )}
              <small>
                Deletes entire chats, including stored excerpts and context. Projects, bookmarks,
                usage totals, activity, backups and downloaded copies remain.
              </small>
              <label>
                Type DELETE to permanently remove this batch from {lab.name}
                <input
                  autoComplete="off"
                  disabled={working}
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                />
              </label>
              <small>Preview expires after 10 minutes. This cannot be undone.</small>
              <div className="retention-buttons">
                <button className="subtle" disabled={working} onClick={reset}>
                  Cancel
                </button>
                <button
                  className="danger"
                  disabled={working || confirm !== 'DELETE'}
                  onClick={() => run('delete')}
                >
                  Delete {batch.chats} {batch.chats === 1 ? 'chat' : 'chats'}
                </button>
              </div>
            </>
          )}
        </section>
      )}
    </div>
  )
}
