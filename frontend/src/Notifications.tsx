import { useEffect, useState } from 'react'
import {
  Activity,
  Bell,
  Check,
  CheckCheck,
  CircleCheck,
  CircleX,
  ClipboardCheck,
} from 'lucide-react'
import { request } from './api'
import './notifications.css'

export type Receipt = { id: string; status: string }
type Alert = Receipt & {
  status: 'awaiting' | 'failed' | 'complete'
  thread_id: string
  unread_since: string
  title: string
}
type Inbox = { items: Alert[]; unread: number }
type Acknowledge = (items: Receipt[]) => Promise<void>

const labels = {
  awaiting: [ClipboardCheck, 'Search plan ready for review'],
  complete: [CircleCheck, 'Answer ready'],
  failed: [CircleX, 'Run failed'],
} as const

export function NotificationBell({ count, open }: { count: number; open: () => void }) {
  return (
    <button
      className="icon notification-bell"
      title="Notifications"
      aria-label={count ? 'Notifications, ' + count + ' unread' : 'Notifications'}
      onClick={open}
    >
      <Bell />
      {count > 0 && <span aria-hidden="true">{count > 99 ? '99+' : count}</span>}
    </button>
  )
}

// Opening the inbox never acknowledges its contents. Only an unobstructed turn
// that stays in view in the focused tab can be marked read automatically.
export function useVisibleRead(item: Receipt, enabled: boolean, acknowledge: Acknowledge) {
  const { id, status } = item
  useEffect(() => {
    if (!enabled || !id || !window.IntersectionObserver) return
    const node = document.getElementById('run-' + id)
    if (!node) return
    let timer: number
    let visible = false
    function check() {
      window.clearTimeout(timer)
      if (!visible || document.hidden || !document.hasFocus()) return
      timer = window.setTimeout(() => {
        if (visible && !document.hidden && document.hasFocus()) {
          acknowledge([{ id, status }]).catch(() => {
            /* Keep the alert unread on network failure. */
          })
        }
      }, 1200)
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        visible = entry.isIntersecting
        check()
      },
      { root: node.closest('.transcript'), rootMargin: '-24px 0px' },
    )
    observer.observe(node)
    document.addEventListener('visibilitychange', check)
    window.addEventListener('focus', check)
    window.addEventListener('blur', check)
    return () => {
      observer.disconnect()
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', check)
      window.removeEventListener('focus', check)
      window.removeEventListener('blur', check)
    }
  }, [id, status, enabled, acknowledge])
}

export function Notifications({
  workspace,
  open,
  activity,
  acknowledge,
  onCount,
}: {
  workspace: string
  open: (thread: string, run: string) => void
  activity: () => void
  acknowledge: Acknowledge
  onCount: (count: number) => void
}) {
  const [inbox, setInbox] = useState<Inbox>()
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    if (saving) return
    const controller = new AbortController()
    const { signal } = controller
    let timer: number
    let loading = false
    async function load() {
      window.clearTimeout(timer)
      if (signal.aborted || document.hidden || loading) return
      loading = true
      try {
        const response = await request('notifications', 'GET', undefined, signal)
        const next: Inbox = await response.json()
        if (signal.aborted) return
        setInbox(next)
        onCount(next.unread)
        setError('')
      } catch {
        if (signal.aborted) return
        setInbox(undefined)
        setError('Notifications unavailable. Retrying shortly.')
      } finally {
        loading = false
        if (!signal.aborted && !document.hidden) timer = window.setTimeout(load, 6000)
      }
    }
    load()
    document.addEventListener('visibilitychange', load)
    return () => {
      controller.abort()
      window.clearTimeout(timer)
      document.removeEventListener('visibilitychange', load)
    }
  }, [saving, onCount])

  async function mark(items: Alert[]) {
    setSaving(true)
    try {
      await acknowledge(items)
      setInbox(undefined)
    } catch {
      setError('Could not mark notifications as read. Try again.')
    } finally {
      setSaving(false)
    }
  }
  return (
    <div className="inbox">
      <div className="inbox-head">
        <span>
          {workspace}
          {inbox && ' · ' + inbox.unread + ' unread'}
        </span>
        {!!inbox?.items.length && (
          <button className="link" disabled={saving} onClick={() => mark(inbox.items)}>
            <CheckCheck size={15} />
            Mark shown as read
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {!inbox && !error && <p role="status">Loading notifications…</p>}
      {inbox &&
        (inbox.items.length ? (
          <div className="inbox-list">
            {inbox.items.map((item) => {
              const [Icon, label] = labels[item.status]
              const date = new Date(item.unread_since)
              return (
                <div key={item.id + item.status} className={'inbox-row ' + item.status}>
                  <button
                    className="alert-open"
                    disabled={saving}
                    onClick={() => open(item.thread_id, item.id)}
                  >
                    <span className="alert-icon">
                      <Icon size={18} />
                    </span>
                    <span>
                      <strong>{label}</strong>
                      <span>{item.title}</span>
                      <time dateTime={item.unread_since}>
                        {date.toLocaleString(undefined, {
                          dateStyle: 'medium',
                          timeStyle: 'short',
                        })}
                      </time>
                    </span>
                  </button>
                  <button
                    className="icon"
                    title="Mark as read"
                    aria-label={'Mark as read · ' + item.title}
                    disabled={saving}
                    onClick={() => mark([item])}
                  >
                    <Check />
                  </button>
                </div>
              )
            })}
          </div>
        ) : (
          <div className="inbox-empty">
            <CircleCheck size={26} />
            <h3>No unread notifications</h3>
            <p>New answers, failed runs and search plans awaiting review will appear here.</p>
          </div>
        ))}
      {inbox && inbox.unread > inbox.items.length && (
        <p>
          Showing the newest {inbox.items.length}. Mark items as read to see older notifications.
        </p>
      )}
      <button className="link inbox-history" onClick={activity}>
        <Activity size={16} />
        View research activity
      </button>
    </div>
  )
}
