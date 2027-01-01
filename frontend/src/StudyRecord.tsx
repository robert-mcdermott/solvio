import { useEffect, useState } from 'react'
import { ArrowUpRight, ChevronDown, Plus, Settings2, X } from 'lucide-react'
import { api } from './api'
import type { Project, ProjectDetail } from './api'
import { again, fileNames, foundIn, repeatRequest, type RepeatRequest, type Study, type StudyQuestion } from './projectStudy'

export type AskAgain = {
  project: string
  entry: string
  thread: string
  files: { name: string; size: number }[]
}

export function StudyRecord({
  project,
  shared,
  editInstructions,
  open,
  ask,
  repeat,
  find,
}: {
  project: ProjectDetail | (Project & { instructions: string })
  shared: boolean
  editInstructions?: () => void
  open: (chat: string, run?: string) => void
  ask?: (question: string, from?: AskAgain) => void
  // Test a finding again on other data.
  repeat?: (request: RepeatRequest) => void
  // Whether public studies can be searched here.
  find?: boolean
}) {
  const [study, setStudy] = useState<Study>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState(false)
  const [text, setText] = useState('')
  // The answer that is being set aside, and why.
  const [aside, setAside] = useState<{ id: string; reason: string }>()
  const path = 'projects/' + project.id + '/study'
  useEffect(() => {
    let current = true
    api<Study>(path)
      .then((s) => current && setStudy(s))
      .catch((e) => current && setError(e.message))
    return () => {
      current = false
    }
  }, [path])

  async function change(data: { action: string; text?: string; entry?: string }) {
    if (pending) return false
    setPending(true)
    setError('')
    try {
      setStudy(await api<Study>(path, 'POST', data))
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setPending(false)
    }
  }

  if (!study)
    return (
      <div className="project-empty" role="status">
        {error || 'Opening the study record…'}
      </div>
    )
  const entries = new Map(study.entries.map((e) => [e.id, e]))
  const askThis = (q: StudyQuestion) =>
    ask?.(
      q.text,
      q.entry && q.thread && q.files
        ? { project: project.id, entry: q.entry, thread: q.thread, files: q.files }
        : undefined,
    )
  return (
    <div className="study-record">
      <p className="project-hint">
        Answers from your own chats in this project that ran a program.{' '}
        {shared && 'Other members don’t see them. '}
        New research with several steps builds on them, and their tests are counted together.
      </p>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}

      <section aria-label="Questions to ask next">
        <h3>Ask next</h3>
        {study.open.length === 0 && (
          <p className="project-hint">
            {study.entries.length
              ? 'No open questions. Add one below.'
              : 'Reports suggest questions here. You can add your own too.'}
          </p>
        )}
        <ul className="study-list">
          {study.open.map((q) => (
            <li key={q.text}>
              <div>
                <p>{q.text}</p>
                <small>
                  {q.own
                    ? 'Added by you'
                    : q.files?.length
                      ? 'Suggested by a report · ' + fileNames(q.files).join(', ')
                      : 'Suggested by a report'}
                </small>
              </div>
              <div className="study-actions">
                {ask && (
                  <button className="subtle" onClick={() => askThis(q)}>
                    Ask
                  </button>
                )}
                <button
                  className="icon"
                  title="Remove this question"
                  aria-label={'Remove: ' + q.text}
                  disabled={pending}
                  onClick={() => change({ action: 'dismiss', text: q.text })}
                >
                  <X size={16} />
                </button>
              </div>
            </li>
          ))}
        </ul>
        <form
          className="study-add"
          onSubmit={async (e) => {
            e.preventDefault()
            if (text.trim() && (await change({ action: 'add', text: text.trim() }))) setText('')
          }}
        >
          <input
            aria-label="Add a question"
            placeholder="Add a question for later"
            maxLength={600}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <button className="subtle" disabled={pending || !text.trim()}>
            <Plus size={16} /> Add
          </button>
        </form>
      </section>

      <section aria-label="Answers so far">
        <h3>Answers so far</h3>
        {study.entries.length === 0 && (
          <p className="project-hint">
            Attach a table to a question in this project, and its answer appears here.
          </p>
        )}
        <ul className="study-list">
          {study.entries.map((e) => (
            <li key={e.id} data-aside={e.aside !== undefined || undefined}>
              <div>
                <button className="link study-asked" onClick={() => open(e.thread, e.id)}>
                  {e.asked} <ArrowUpRight size={14} />
                </button>
                <p>{e.answer || 'The answer isn’t shown because its numbers didn’t match.'}</p>
                <small>{foundIn(e)}</small>
                {e.repeats?.map((r) => (
                  <small key={r.entry} className="study-repeat">
                    <strong data-verdict={r.verdict}>{r.label}</strong> in {r.files.join(', ')} · {r.name}{' '}
                    <button className="link" onClick={() => open(r.thread, r.entry)}>
                      Open
                    </button>
                  </small>
                ))}
                {e.aside !== undefined && (
                  <small>
                    Set aside{e.aside && ': ' + e.aside}. New research doesn’t read this answer. Its
                    tests still count.
                  </small>
                )}
                {aside?.id === e.id && (
                  <form
                    className="study-add"
                    onSubmit={async (event) => {
                      event.preventDefault()
                      if (await change({ action: 'aside', entry: e.id, text: aside.reason.trim() }))
                        setAside(undefined)
                    }}
                  >
                    <input
                      autoFocus
                      aria-label="Why set this answer aside?"
                      placeholder="Why? For example, wrong outcome"
                      maxLength={300}
                      value={aside.reason}
                      onChange={(event) => setAside({ id: e.id, reason: event.target.value })}
                    />
                    <button className="subtle" disabled={pending}>
                      Set aside
                    </button>
                    <button className="link" type="button" onClick={() => setAside(undefined)}>
                      Cancel
                    </button>
                  </form>
                )}
              </div>
              {aside?.id !== e.id && (
                <div className="study-actions">
                  {repeat && e.findings && e.aside === undefined && (
                    <button className="subtle" onClick={() => repeat(repeatRequest(project.id, e))}>
                      Repeat on new data
                    </button>
                  )}
                  {repeat && find && e.findings && e.aside === undefined && (
                    <button
                      className="subtle"
                      onClick={() => repeat({ ...repeatRequest(project.id, e), search: true })}
                    >
                      Find a public dataset
                    </button>
                  )}
                  <button
                    className="link"
                    disabled={pending}
                    onClick={() =>
                      e.aside !== undefined
                        ? change({ action: 'include', entry: e.id })
                        : setAside({ id: e.id, reason: '' })
                    }
                  >
                    {e.aside !== undefined ? 'Use again' : 'Set aside'}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </section>

      {study.tests.length > 0 && (
        <section aria-label="Tests in this project">
          <h3>Tests in this project</h3>
          <p className="project-hint">
            The more questions you test on the same data, the more likely one looks real by chance.
            Solvio counts them across your chats, by data file.
          </p>
          {study.tests.map((t, i) => (
            <details key={t.files.join()} className="trace" open={i === 0}>
              <summary>
                <ChevronDown size={15} /> {t.files.join(', ')} ·{' '}
                {t.rows.length === 1 ? '1 question' : t.rows.length + ' questions'}
              </summary>
              <p>
                {t.summary}
                {t.left > 0 &&
                  (t.left === 1
                    ? ' One more p-value belongs to no question and isn’t counted.'
                    : ` ${t.left} more p-values belong to no question and aren’t counted.`)}
              </p>
              {t.rows.length > 0 && (
                <div className="table-wrap">
                  <table className="tests">
                    <thead>
                      <tr>
                        <th>Question</th>
                        <th>p</th>
                        <th>Corrected p</th>
                        <th>After correction</th>
                      </tr>
                    </thead>
                    <tbody>
                      {t.rows.map((r) => (
                        <tr key={r.key}>
                          <td>
                            {entries.has(r.entry) ? (
                              <button
                                className="link"
                                onClick={() => open(entries.get(r.entry)!.thread, r.entry)}
                              >
                                {r.asks}
                              </button>
                            ) : (
                              r.asks
                            )}
                            {r.main && <strong> Main question</strong>}
                            {r.again.length > 0 && <small> {again(r)}</small>}
                          </td>
                          <td>{r.shown[0]}</td>
                          <td>{r.shown[1]}</td>
                          <td>{r.verdict}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </details>
          ))}
        </section>
      )}

      <section aria-label="Rules for this project">
        <h3>Rules for this project</h3>
        <p className={project.instructions ? 'study-rules' : 'project-hint'}>
          {project.instructions ||
            'None yet. Instructions such as “Leave out participants under 18” apply to every new analysis in the project.'}
        </p>
        {editInstructions && (
          <button className="subtle" onClick={editInstructions}>
            <Settings2 size={16} /> {project.instructions ? 'Edit instructions' : 'Add instructions'}
          </button>
        )}
      </section>
    </div>
  )
}
