import { useState } from 'react'
import { ShieldCheck, CalendarClock } from 'lucide-react'
import { api, type Lab } from './api'

type Batch = {
  chats: number
  turns: number
  attachments: number
  cutoff: string
  more: boolean
  preview?: string
  schedulePreview?: string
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
  const [daily, setDaily] = useState(false)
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
  async function run(action: 'preview' | 'delete' | 'schedule') {
    if (working || changed || (action === 'delete' && (!batch?.preview || confirm !== 'DELETE')))
      return
    setDaily(action === 'schedule')
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const data = await api<Batch>('lab/retention', 'POST', {
        action: action === 'schedule' ? 'preview' : action,
        revision: lab.revision,
        ...(action === 'delete' && { preview: batch?.preview, confirm }),
      })
      reset()
      if (action !== 'delete') setBatch(data)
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
  if (lab.chatHold)
    return (
      <div className="stack lab-limits">
        <div className="retention-status">
          <ShieldCheck size={20} />
          <div>
            <strong>Lab chat deletion is on hold</strong>
            <small>
              Members cannot delete chats. Manual and daily cleanup are blocked. Releasing this hold
              leaves daily cleanup off.
            </small>
          </div>
        </div>
        <label>
          Type RELEASE to lift the hold for {lab.name}
          <input
            value={confirm}
            autoComplete="off"
            disabled={working}
            onChange={(e) => setConfirm(e.target.value)}
          />
        </label>
        <button
          className="subtle"
          disabled={working || confirm !== 'RELEASE'}
          onClick={() => save({ action: 'hold', enabled: false, confirm })}
        >
          Release hold
        </button>
      </div>
    )
  return (
    <div className="stack lab-limits">
      <small>
        Cleanup covers private lab chats of current and former members. Saving a period never
        deletes chats.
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
      {lab.retentionScheduled && (
        <div className="retention-status">
          <CalendarClock size={20} />
          <div>
            <strong>Daily cleanup authorized</strong>
            <small>
              {lab.retentionLastRun
                ? 'Last scheduled run · ' + lab.retentionLastRun + ' UTC'
                : 'No scheduled runs recorded.'}{' '}
              A server scheduler must be running.
            </small>
            {changed ? (
              <small>Saving a new period turns off daily cleanup.</small>
            ) : (
              <button
                className="subtle"
                disabled={working}
                onClick={() => save({ action: 'schedule', enabled: false })}
              >
                Turn off daily cleanup
              </button>
            )}
          </div>
        </div>
      )}
      {saved && !changed && (
        <>
          <small>
            Only chats last changed before the cutoff qualify. Asking a question, moving or renaming
            a chat resets its age. Active runs are skipped. Clear the field and save to turn cleanup
            off.
          </small>
          {!batch && (
            <div className="retention-actions">
              <button className="subtle" disabled={working} onClick={() => run('preview')}>
                Preview cleanup
              </button>
              {!lab.retentionScheduled && (
                <button className="subtle" disabled={working} onClick={() => run('schedule')}>
                  Set up daily cleanup
                </button>
              )}
            </div>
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
            <strong>
              {daily
                ? 'Daily cleanup preview'
                : batch.chats
                  ? 'Deletion preview'
                  : 'No eligible chats'}
            </strong>
            <small>Before {batch.cutoff.slice(0, 10)} at 00:00 UTC</small>
          </div>
          {(batch.preview || daily) && (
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
              {batch.more && <small>Only the oldest 100 eligible chats are in this batch.</small>}
              <small>
                Deletes entire chats, including stored excerpts and context. Projects, bookmarks,
                usage totals, activity, backups and downloaded copies remain.
              </small>
              {daily && (
                <small>
                  When the server scheduler runs, it can permanently delete up to 100 eligible chats
                  per UTC day, including future matches, without further confirmation. A server
                  administrator must configure the scheduler.
                </small>
              )}
              <label>
                {daily
                  ? 'Type SCHEDULE to authorize daily cleanup for '
                  : 'Type DELETE to permanently remove this batch from '}
                {lab.name}
                <input
                  autoComplete="off"
                  disabled={working}
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                />
              </label>
              <small>Preview expires after 10 minutes. Deletion cannot be undone.</small>
              <div className="retention-buttons">
                <button className="subtle" disabled={working} onClick={reset}>
                  Cancel
                </button>
                {daily ? (
                  <button
                    className="danger"
                    disabled={working || !batch.schedulePreview || confirm !== 'SCHEDULE'}
                    onClick={async () => {
                      if (
                        !(await save({
                          action: 'schedule',
                          enabled: true,
                          confirm,
                          preview: batch.schedulePreview,
                        }))
                      )
                        reset()
                    }}
                  >
                    Enable daily cleanup
                  </button>
                ) : (
                  <button
                    className="danger"
                    disabled={working || confirm !== 'DELETE'}
                    onClick={() => run('delete')}
                  >
                    Delete {batch.chats} {batch.chats === 1 ? 'chat' : 'chats'}
                  </button>
                )}
              </div>
            </>
          )}
          {!batch.preview && !daily && (
            <button className="subtle" onClick={reset}>
              Done
            </button>
          )}
        </section>
      )}
      {!batch && !changed && (
        <section className="retention-hold">
          <strong>Chat hold</strong>
          <small>
            Block individual chat deletion and manual cleanup for this lab. Placing a hold also
            turns off daily cleanup.
          </small>
          <button
            className="subtle"
            disabled={working}
            onClick={() => save({ action: 'hold', enabled: true })}
          >
            <ShieldCheck />
            Place hold
          </button>
        </section>
      )}
    </div>
  )
}
