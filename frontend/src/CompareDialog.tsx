import { useEffect, useState, type FormEvent } from 'react'
import { api, type ProjectDetail } from './api'
import { Modal } from './Dialogs'
import { isPaper, paperKey, questionsIn, type Choice } from './comparePapers'
import './files-page.css'
import './paper-table.css'

export type CompareRequest = { question: string; papers: Choice['pick'][]; fields: string[] }

/** Choose the papers of a table and, if wanted, the questions that become its columns. */
export function CompareDialog({ question: asked, papers, project, model, limit, columns, close, start }: {
  question: string
  // The first group is chosen to begin with.
  papers: Choice[]
  // The project of the chat, whose saved papers can join.
  project?: string
  model: string
  limit: number
  columns: number
  close: () => void
  start: (request: CompareRequest) => Promise<void>
}) {
  const [question, setQuestion] = useState(asked)
  const [saved, setSaved] = useState<Choice[]>([])
  const [picked, pick] = useState(() => papers.filter((p) => p.group === papers[0]?.group).slice(0, limit).map((p) => p.key))
  const [fields, setFields] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  useEffect(() => {
    if (!project) return
    let live = true
    api<ProjectDetail>('projects/' + project).then(
      (found) =>
        live &&
        setSaved(
          found.papers.flatMap((p) =>
            isPaper(p.source)
              ? {
                  key: paperKey(p.source),
                  pick: { saved: p.id },
                  title: p.source.title,
                  detail: [p.source.authors.split(/,\s*/)[0], p.source.publicationYear].filter(Boolean).join(', '),
                  group: 'Saved in this project',
                }
              : [],
          ),
        ),
      // The papers of the chat can still be compared.
      () => undefined,
    )
    return () => {
      live = false
    }
  }, [project])
  const all = [...papers, ...saved.filter((s) => !papers.some((p) => p.key === s.key))]
  const groups = [...new Set(all.map((p) => p.group))]
  const chosen = all.filter((p) => picked.includes(p.key))
  const own = questionsIn(fields)
  const problem =
    chosen.length < 2
      ? 'Choose at least two papers.'
      : chosen.length > limit
        ? 'A table holds up to ' + limit + ' papers.'
        : own.length > columns
          ? 'A table has up to ' + columns + ' columns.'
          : own.some((q) => q.length < 3 || q.length > 300)
            ? 'Each question has 3 to 300 characters.'
            : ''
  async function send(e: FormEvent) {
    e.preventDefault()
    if (problem || !question.trim() || busy) return
    setBusy(true)
    fail('')
    try {
      await start({ question: question.trim(), papers: chosen.map((p) => p.pick), fields: own })
      close()
    } catch (e) {
      fail((e as Error).message)
      setBusy(false)
    }
  }
  function leave() {
    const typed = fields.trim() || question.trim() !== asked.trim()
    if (!typed || busy || window.confirm('Close without comparing? Your questions will be cleared.')) close()
  }
  return (
    <Modal title="Compare papers" close={leave}>
      <form className="file-ask compare-form" onSubmit={send}>
        <p>
          {model} reads each paper and fills in one row. Every value links to the passage it comes from.
        </p>
        <label>
          What do you want to know?
          <textarea
            required
            rows={2}
            maxLength={5000}
            value={question}
            placeholder="How well do reminder calls help people to stop smoking?"
            onChange={(e) => setQuestion(e.target.value)}
          />
        </label>
        <fieldset>
          <legend>
            Papers <small>{chosen.length} of up to {limit}</small>
          </legend>
          <div className="compare-papers">
            {groups.map((group) => {
              const members = all.filter((p) => p.group === group)
              const every = members.every((p) => picked.includes(p.key))
              return (
                <section key={group} aria-label={group}>
                  {groups.length > 1 && (
                    <h3>
                      {group}
                      <button
                        type="button"
                        className="link"
                        onClick={() =>
                          pick((list) => {
                            const rest = list.filter((k) => !members.some((p) => p.key === k))
                            return every ? rest : [...rest, ...members.map((p) => p.key)]
                          })
                        }
                      >
                        {every ? 'Clear' : 'Choose all'}
                      </button>
                    </h3>
                  )}
                  {members.map((p) => (
                    <label key={p.key}>
                      <input
                        type="checkbox"
                        checked={picked.includes(p.key)}
                        onChange={(e) =>
                          pick((list) => (e.target.checked ? [...list, p.key] : list.filter((k) => k !== p.key)))
                        }
                      />
                      <span>
                        {p.title}
                        {p.detail && <small>{p.detail}</small>}
                      </span>
                    </label>
                  ))}
                </section>
              )
            })}
          </div>
        </fieldset>
        <label>
          <span>
            Questions for every paper <small>Optional, one per line</small>
          </span>
          <textarea
            rows={3}
            value={fields}
            placeholder={'Who took part, and how many?\nHow long was the follow-up?'}
            onChange={(e) => setFields(e.target.value)}
          />
          <small>
            Each becomes a column. Leave this empty and {model} suggests columns that fit your question. You can add
            and remove columns later.
          </small>
        </label>
        {(error || (problem && chosen.length > 1)) && (
          <p role="alert" className="notice">
            {error || problem}
          </p>
        )}
        <footer>
          <button type="button" className="subtle" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={!!problem || !question.trim() || busy}>
            {busy ? 'Starting…' : 'Compare ' + chosen.length + ' papers'}
          </button>
        </footer>
      </form>
    </Modal>
  )
}
