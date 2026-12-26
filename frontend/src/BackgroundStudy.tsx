import { useEffect, useRef, useState } from 'react'
import { api, type Turn } from './api'
import type { Inventory } from './libraryInput'
import { checkedPin } from './studyCheck'
import type { Source } from './storageSummary'

type Watch = {
  id: string
  baseline: string
  threshold: number | null
  protocol: Source | null
  message: string
  result: string | null
  inputs: { id: string; name: string; number: number }[]
  pending: Record<string, string[]>
  retries: { id: string; label: string }[]
  ready?: string
}
type Response = { watch: Watch | null }

export function useBackgroundStudy(
  thread: string,
  eligible: boolean,
  turns: Turn[],
  idle: boolean,
  refresh: (turns: Turn[]) => void,
  fail: (message: string) => void,
) {
  const [active, setActive] = useState<{
    thread: string
    watch: Watch | null
  }>()
  const current = eligible && active?.thread === thread ? active.watch : null
  const url = 'conversations/' + thread + '/study-watch'
  const serial = useRef(0)
  const here = useRef(thread)
  here.current = thread
  const latest = useRef({ idle, turns })
  latest.current = { idle, turns }

  async function load() {
    const n = ++serial.current
    const { watch } = await api<Response>(url)
    if (n !== serial.current || here.current !== thread) return
    setActive({ thread, watch })
    if (
      !watch?.result ||
      !latest.current.idle ||
      latest.current.turns.some((t) => t.id === watch.result)
    )
      return
    const previous = latest.current.turns
    const chat = await api<{ turns: Turn[] }>('conversations/' + thread)
    if (
      n === serial.current &&
      here.current === thread &&
      latest.current.idle &&
      previous === latest.current.turns
    )
      refresh(chat.turns)
  }
  useEffect(() => {
    if (!thread || !eligible) return
    void load().catch(() => {
      if (here.current === thread) setActive(undefined)
    })
    return () => {
      serial.current++
    }
  }, [thread, eligible])
  useEffect(() => {
    if (!current) return
    const timer = window.setInterval(() => {
      if (!document.hidden) void load().catch(() => {})
    }, 10000)
    return () => window.clearInterval(timer)
  }, [current?.id, thread])

  async function start(baseline: string, protocol?: string, threshold?: number) {
    try {
      const guide = protocol
        ? checkedPin((await api<Inventory>('files')).files, protocol)
        : undefined
      if (here.current !== thread) return
      const { watch } = await api<Response>(url, 'POST', {
        baseline,
        protocol: guide,
        threshold,
      })
      if (here.current !== thread) return
      serial.current++
      setActive({ thread, watch })
    } catch (e) {
      if (here.current === thread) fail((e as Error).message)
    }
  }

  async function retry(label: string) {
    const item = current?.retries.find((r) => r.label === label)
    if (!item) {
      fail(
        'Choose a retryable release under Background study. Corrected data needs a new release label.',
      )
      return
    }
    try {
      const { watch } = await api<Response>(url, 'PATCH', { retry: item.id })
      if (here.current === thread) {
        serial.current++
        setActive({ thread, watch })
      }
    } catch (e) {
      if (here.current === thread) fail((e as Error).message)
    }
  }

  async function stop() {
    if (!current) return
    try {
      await api(url + '?id=' + current.id, 'DELETE')
      if (here.current === thread) {
        serial.current++
        setActive(undefined)
      }
    } catch (e) {
      fail((e as Error).message)
    }
  }

  return {
    start,
    stop,
    retry,
    watching: !!current,
    panel: current && (
      <ReleasePanel key={current.id} watch={current} retry={retry} reload={load} stop={stop} />
    ),
  }
}

function ReleasePanel({
  watch,
  retry,
  reload,
  stop,
}: {
  watch: Watch
  retry: (label: string) => Promise<void>
  reload: () => Promise<void>
  stop: () => Promise<void>
}) {
  const [label, setLabel] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])
  const ready = /^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$/.test(label)

  async function upload(files: File[]) {
    if (!ready || busy || !files.length) return
    setBusy(true)
    setError('')
    try {
      const data = await api<Inventory>('files')
      const inputs = files.map((file) => {
        const source = watch.inputs.find((i) => i.name === file.name)
        const entry = data.files.find((f) => f.id === source?.id && f.name === file.name)
        if (!entry || !data.write || files.filter((f) => f.name === file.name).length !== 1)
          throw Error('Choose each listed file once and check your write access.')
        if (entry.versions.some((v) => v.release === label))
          throw Error(file.name + ' already belongs to this release.')
        return entry
      })
      if (files.some((f) => !f.size) || files.reduce((n, f) => n + f.size, 0) > 16 * 1024 ** 2)
        throw Error('Choose nonempty files up to 16 MiB combined.')
      for (const [i, file] of files.entries()) {
        if (!live.current) return
        const form = new FormData()
        form.append('file', file)
        if (inputs[i].project) form.append('project', inputs[i].project!)
        form.append('previous', inputs[i].versions[0].id)
        form.append('release', label)
        await api('files', 'POST', form)
      }
      if (files.length === (watch.pending[label]?.length ?? watch.inputs.length)) setLabel('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      if (live.current) {
        await reload().catch(() => setError('Check the library before resuming the upload.'))
        setBusy(false)
      }
    }
  }

  return (
    <section className="research-files library-reply study-release" aria-label="Background study">
      <details>
        <summary>
          Background study ·{' '}
          {watch.ready
            ? 'Checking ' + watch.ready
            : Object.keys(watch.pending).length
              ? 'Waiting for files'
              : watch.retries.length
                ? 'Retry available'
                : 'Monitoring releases'}
        </summary>
        <p role="status">{watch.message}</p>
        <small>
          Runs even when this chat is closed. Compare with{' '}
          {watch.inputs.map((i) => i.name + ' v' + i.number).join(', ')}.
          {watch.protocol &&
            ' Protocol ' + watch.protocol.name + ' v' + watch.protocol.number + '.'}{' '}
          Alerts cover failed checks, a reversal or a change in whether the 95% interval includes
          the null
          {watch.threshold ? ' or an absolute change of at least ' + watch.threshold : ''} for the
          first estimate.
        </small>
        {watch.retries.map((r) => (
          <p key={r.id}>
            Storage or execution failed. Recheck the same versions after service is restored.{' '}
            <button
              type="button"
              className="link"
              disabled={busy}
              onClick={async () => {
                setBusy(true)
                try {
                  await retry(r.label)
                } finally {
                  setBusy(false)
                }
              }}
            >
              Retry release {r.label}
            </button>
          </p>
        ))}
        {Object.entries(watch.pending).map(([name, missing]) => (
          <p key={name}>
            {name} · Waiting for {missing.join(', ')}{' '}
            <button className="link" disabled={busy} onClick={() => setLabel(name)}>
              Continue release
            </button>
          </p>
        ))}
        {!!watch.inputs.length && (
          <>
            <p>
              Use one unique label for the whole release. Upload each listed file as a full new
              version, together or in stages.
            </p>
            <label>
              Release label{' '}
              <input
                maxLength={48}
                disabled={busy}
                value={label}
                onChange={(e) => setLabel(e.target.value)}
              />
            </label>
            {label && !ready && (
              <small>
                Start with a letter or digit. Only letters, digits, dots, hyphens and underscores
                are supported.
              </small>
            )}
            <label className="subtle library-picker">
              Add release files
              <input
                aria-label="Add release files"
                type="file"
                multiple
                accept=".csv,.tsv"
                disabled={!ready || busy}
                onChange={(e) => {
                  void upload(Array.from(e.target.files ?? []))
                  e.target.value = ''
                }}
              />
            </label>
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <button type="button" className="link" disabled={busy} onClick={() => void stop()}>
          Stop background investigation
        </button>
      </details>
    </section>
  )
}
