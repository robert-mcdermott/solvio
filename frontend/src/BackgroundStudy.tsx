import { useEffect, useRef, useState } from 'react'
import { api, type Turn } from './api'
import { spaceOf } from './fileSpaces'
import type { Inventory } from './libraryInput'
import { scheduleText, type VisitSchedule, type ScheduleBinding } from './visitSchedule'
import { checkedPin } from './studyCheck'
import type { Source } from './storageSummary'
import {
  checkUpload,
  progressRequest,
  releaseAdvice,
  type Progress,
  type ReleaseQuery,
  type ReuseOption,
} from './releaseProgress'

type Watch = Progress & {
  id: string
  baseline: string
  threshold: number | null
  protocol: Source | null
  schedule?: { rule: VisitSchedule; binding: ScheduleBinding } | null
  message: string
  result: string | null
  inputs: { id: string; name: string; number: number }[]
  retries: { id: string; label: string }[]
  options?: ReuseOption[]
  pinned?: Pick<ReuseOption, 'label' | 'originals'>[]
  ready?: string
}
type Response = { watch: Watch | null }

export function useBackgroundStudy(
  thread: string,
  text: string,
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

  const [question, setQuestion] = useState<{ id: string; query: ReleaseQuery }>()
  const inspecting = useRef(0)
  async function load(query?: ReleaseQuery) {
    const n = ++serial.current
    const { watch } = await api<Response>(url)
    if (n !== serial.current || here.current !== thread) return
    setActive({ thread, watch })
    if (query) {
      if (!watch)
        fail(
          'This conversation has no active background study. Start monitoring from a saved linked analysis.',
        )
      else if (current && watch.id !== current.id)
        fail('The background study has changed. Check the new inputs before continuing.')
      else setQuestion({ id: watch.id, query })
    }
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
    setQuestion(undefined)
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
      if (!document.hidden && !inspecting.current) void load().catch(() => {})
    }, 10000)
    return () => window.clearInterval(timer)
  }, [current?.id, thread])

  async function start(
    baseline: string,
    protocol?: string,
    threshold?: number,
    schedule?: VisitSchedule,
  ) {
    try {
      const guide = protocol
        ? checkedPin((await api<Inventory>('files')).files, protocol)
        : undefined
      if (here.current !== thread) return
      const { watch } = await api<Response>(url, 'POST', {
        baseline,
        protocol: guide,
        schedule,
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

  async function reuse(choice: ReuseOption) {
    if (!current) return
    const { watch } = await api<Response>(url, 'PATCH', { reuse: { watch: current.id, ...choice } })
    if (here.current === thread) {
      serial.current++
      setActive({ thread, watch })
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

  const query = eligible && thread && progressRequest(text)
  function inspect() {
    if (!query) return
    inspecting.current++
    void load(query)
      .catch(() => {
        if (here.current === thread)
          fail('Could not refresh study releases. Try again before uploading.')
      })
      .finally(() => {
        inspecting.current--
      })
  }

  return {
    inspect: query ? inspect : undefined,
    start,
    stop,
    retry,
    watching: !!current,
    panel: current && (
      <ReleasePanel
        key={current.id}
        watch={current}
        question={question?.id === current.id ? question.query : undefined}
        retry={retry}
        reuse={reuse}
        reload={load}
        stop={stop}
      />
    ),
  }
}

function versions(files: Source[]) {
  return files.map((f) => f.name + ' v' + f.number).join(', ')
}

function ReleasePanel({
  watch,
  question,
  reuse,
  retry,
  reload,
  stop,
}: {
  watch: Watch
  question?: ReleaseQuery
  reuse: (choice: ReuseOption) => Promise<void>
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
  const panel = useRef<HTMLDetailsElement>(null)
  const [answer, setAnswer] = useState('')
  const [review, setReview] = useState<ReuseOption>()
  const option = watch.options?.find((o) => o.label === label)
  const valid = /^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$/.test(label)
  const blocked = watch.blocked?.includes(label)
  const queued = watch.queue?.includes(label)
  const completed = watch.completed?.includes(label)
  const ready = valid && !blocked && !queued && !completed
  const missing = Object.hasOwn(watch.pending, label) ? watch.pending[label] : undefined
  useEffect(() => {
    setAnswer('')
  }, [JSON.stringify([watch.pending, watch.queue, watch.blocked])])
  useEffect(() => {
    if (!question || !panel.current) return
    panel.current.open = true
    panel.current.querySelector('summary')?.focus()
    panel.current.scrollIntoView({ block: 'nearest' })
    const advice = releaseAdvice(watch, question)
    if (busy) {
      setAnswer('An upload or retry is in progress. Check the file list when it finishes.')
      return
    }
    setAnswer(advice.message)
    if (question.resume) {
      setLabel(advice.label ?? '')
      setReview(question.review ? watch.options?.find((o) => o.label === advice.label) : undefined)
    }
    setError('')
    // Polling refreshes the file list without changing a label being edited.
  }, [question])

  function choose(name: string) {
    setLabel(name)
    setReview(undefined)
    setAnswer('')
    setError('')
  }

  async function accept(choice: ReuseOption) {
    if (busy) return
    setBusy(true)
    try {
      await reuse(choice)
      choose('')
    } catch (e) {
      setReview(undefined)
      setError((e as Error).message)
      await reload().catch(() => {})
    } finally {
      setBusy(false)
    }
  }

  async function upload(files: File[]) {
    if (!ready || busy || !files.length) return
    setBusy(true)
    setError('')
    try {
      const data = await api<Inventory>('files')
      const arrived = watch.inputs.flatMap((source) => {
        const entry = data.files.find((f) => f.id === source.id && f.name === source.name)
        if (!entry || !data.write) throw Error('Check your access to the original study files.')
        const version = entry.versions.find((v) => v.release === label)
        if (!version) return []
        if (
          !missing ||
          !watch.received?.[label]?.some(
            (v) => v.name === source.name && v.number === version.number,
          )
        )
          throw Error(
            'This label was already used or the release changed. Check the file list and use a fresh label if needed.',
          )
        return [{ name: source.name, size: version.size }]
      })
      checkUpload(files, arrived)
      const inputs = files.map((file) => {
        const source = watch.inputs.find((i) => i.name === file.name)
        const entry = data.files.find((f) => f.id === source?.id && f.name === file.name)
        if (!entry) throw Error('Choose only the listed study files with their original names.')
        return entry
      })
      for (const [i, file] of files.entries()) {
        if (!live.current) return
        const form = new FormData()
        form.append('file', file)
        const space = spaceOf(inputs[i])
        if (space) form.append('project', space)
        if (inputs[i].folder) form.append('folder', inputs[i].folder!)
        form.append('previous', inputs[i].versions[0].id)
        form.append('release', label)
        await api('files', 'POST', form)
      }
      if (files.length + arrived.length === watch.inputs.length) choose('')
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
      <details ref={panel}>
        <summary>
          Background study ·{' '}
          {watch.ready
            ? 'Ready for checks · ' + watch.ready
            : Object.keys(watch.pending).length
              ? Object.keys(watch.pending).length + ' incomplete'
              : watch.retries.length
                ? 'Retry available'
                : 'Monitoring releases'}
        </summary>
        {answer && <strong role="status">{answer}</strong>}
        {!!watch.queue?.length && <p>Ready for validation · {watch.queue.join(', ')}</p>}
        {watch.pinned?.map((p) => (
          <small key={p.label}>
            {p.label} · Reusing {versions(p.originals)}
          </small>
        ))}
        {Object.entries(watch.pending).map(([name, outstanding]) => (
          <article key={name}>
            <strong>
              {name} · {watch.inputs.length - outstanding.length} of {watch.inputs.length} files
            </strong>
            {watch.received?.[name] && (
              <span>
                Received {watch.received[name].map((f) => f.name + ' v' + f.number).join(', ')}
              </span>
            )}
            {watch.blocked?.includes(name) ? (
              <span>
                This label was used before monitoring began. Submit all files with a new label.
              </span>
            ) : (
              <span>
                Waiting for {outstanding.join(', ')}{' '}
                <button type="button" className="link" disabled={busy} onClick={() => choose(name)}>
                  Continue release
                </button>
              </span>
            )}
          </article>
        ))}
        {!!watch.inputs.length && (
          <>
            {!missing && (
              <p>Use one label for the full set. Add each file once, together or in stages.</p>
            )}
            <label>
              Release label{' '}
              <input
                maxLength={48}
                disabled={busy}
                value={label}
                onChange={(e) => choose(e.target.value)}
              />
            </label>
            {blocked && <small>Use a fresh label for this release.</small>}
            {queued && <small>This release has all its files.</small>}
            {completed && <small>Already checked. Choose a new label to submit changes.</small>}
            {ready && missing && !review && (
              <strong>
                Add only {missing.join(', ')} to {label}.
              </strong>
            )}
            {label && !valid && (
              <small>
                Start with a letter or digit. Only letters, digits, dots, hyphens and underscores
                are supported.
              </small>
            )}
            {option && !review && (
              <button
                type="button"
                disabled={busy}
                className="link"
                onClick={() => setReview(option)}
              >
                Review original versions for unchanged files
              </button>
            )}
            {review && (
              <article>
                <strong>Complete {review.label} with original versions?</strong>
                <span>New uploads · {versions(review.incoming)}</span>
                <span>Reuse from original analysis · {versions(review.originals)}</span>
                {Object.keys(review.newer).length > 0 && (
                  <span>
                    Newer versions excluded ·{' '}
                    {Object.entries(review.newer)
                      .map(([name, n]) => name + ' v' + n)
                      .join(', ')}
                  </span>
                )}
                <small>
                  Check the participant IDs, time points and units. This chat will keep these exact
                  versions even if newer files arrive. Corrections need a new label.
                </small>
                <div>
                  <button
                    type="button"
                    className="subtle"
                    disabled={busy || JSON.stringify(option) !== JSON.stringify(review)}
                    onClick={() => void accept(review)}
                  >
                    Reuse originals and validate
                  </button>
                  <button
                    type="button"
                    className="link"
                    disabled={busy}
                    onClick={() => setReview(undefined)}
                  >
                    Cancel
                  </button>
                </div>
                {JSON.stringify(option) !== JSON.stringify(review) && (
                  <span>The release changed. Check the current files before continuing.</span>
                )}
              </article>
            )}
            {!review && (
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
            )}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        <p role="status">{watch.message}</p>
        <small>
          Runs even when this chat is closed. Compare with{' '}
          {watch.inputs.map((i) => i.name + ' v' + i.number).join(', ')}.
          {watch.schedule &&
            ' ' + watch.schedule.binding.visits + ' · ' + scheduleText(watch.schedule.rule) + '.'}
          {watch.protocol &&
            ' Protocol ' + watch.protocol.name + ' v' + watch.protocol.number + '.'}{' '}
          Alerts cover failed checks, uniform measurement changes, a reversal or a change in whether
          the 95% interval includes the null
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
        <button type="button" className="link" disabled={busy} onClick={() => void stop()}>
          Stop background investigation
        </button>
      </details>
    </section>
  )
}
