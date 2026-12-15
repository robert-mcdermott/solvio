import { useState, useMemo } from 'react'
import { api } from './api'
import {
  actions,
  changePair,
  differences,
  initialPair,
  type ConflictNote,
  type ScreeningConflict,
  type ScreeningInfo,
} from './conflictComparison'
import { publicationUrl } from './publicationInventoryData'
import './conflict-review.css'

type Props = { path: string; rounds: ScreeningInfo[]; conflict: ScreeningConflict }

function Compare({ conflict, rounds }: Omit<Props, 'path'>) {
  const { copies } = conflict
  const [pair, select] = useState(() => initialPair(copies))
  const rows = useMemo(() => {
    const [left, right] = pair.map((i) => copies[i])
    const [a, b] = [left, right].map((c) => rounds[c.round - 1])
    return [
      ['Review question', a.question, b.question],
      ['Shared eligibility criteria', a.sharedCriteria, b.sharedCriteria],
      ['Title', left.title, right.title],
      ['Saved excerpt', left.excerpt, right.excerpt],
    ].map(([label, x, y]) => ({ label, parts: differences(x, y), changed: x !== y }))
  }, [copies, pair, rounds])
  return (
    <>
      <div className="comparison-meta">
        <a className="link" href={publicationUrl(conflict.pmid)} target="_blank" rel="noreferrer">
          Open PMID {conflict.pmid} in PubMed
        </a>
        <span>{copies.length} screenings · Highlighted text differs</span>
      </div>
      <div className="copy-scroll">
        <table aria-label="Compare screening copies">
          <thead>
            <tr>
              {pair.map((index, side) => {
                const copy = copies[index],
                  info = rounds[copy.round - 1]
                return (
                  <th scope="col" key={side}>
                    {copies.length > 2 ? (
                      <select
                        aria-label={side ? 'Right screening' : 'Left screening'}
                        value={index}
                        onChange={(e) => select(changePair(pair, side, Number(e.target.value)))}
                      >
                        {copies.map((c, i) => (
                          <option key={i} value={i}>
                            Screening {c.round} · {c.choice}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <strong>Screening {copy.round}</strong>
                    )}
                    <small>
                      {new Date(info.finalized).toLocaleDateString()} · {info.id.slice(0, 8)}
                    </small>
                    <span className={copy.choice === 'Include' ? 'copy-in' : 'copy-out'}>
                      {copy.choice === 'Include' ? 'Included' : 'Excluded · ' + copy.choice}
                    </span>
                  </th>
                )
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map(({ label, parts, changed }) => (
              <tr key={label}>
                {parts.map((segments, i) => (
                  <td key={i}>
                    <strong>
                      {label}
                      {changed && ' · Different'}
                    </strong>
                    <div>
                      {segments.length ? (
                        segments.map(({ text, changed }, n) =>
                          changed ? <mark key={n}>{text}</mark> : text,
                        )
                      ) : (
                        <em>
                          {label === 'Shared eligibility criteria'
                            ? 'No criteria shared'
                            : 'Unavailable'}
                        </em>
                      )}
                    </div>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

function History({ notes }: { notes: ConflictNote[] }) {
  return notes.map((note) => (
    <div className="conflict-note" key={note.revision}>
      <strong>{actions[note.action]}</strong>
      <div>{note.rationale}</div>
      <small>
        Revision {note.revision} · {note.reviewer} · {new Date(note.created).toLocaleString()}
      </small>
    </div>
  ))
}

function ConflictReview({ path, rounds, conflict }: Props) {
  const [notes, setNotes] = useState(conflict.reviews)
  const [opened, show] = useState(false)
  const [editing, edit] = useState(false)
  const [action, choose] = useState('')
  const [rationale, explain] = useState('')
  const [busy, wait] = useState(false)
  const [error, report] = useState('')
  const current = notes[0]
  function reset() {
    choose('')
    explain('')
    report('')
    edit(false)
  }
  async function save() {
    wait(true)
    report('')
    try {
      const note = await api<ConflictNote>(path + '/conflicts', 'POST', {
        ids: rounds.map((r) => r.id),
        pmid: conflict.pmid,
        fingerprint: conflict.fingerprint,
        revision: current?.revision ?? 0,
        action,
        rationale: rationale.trim(),
      })
      setNotes([note, ...notes].slice(0, 5))
      reset()
    } catch (e) {
      report((e as Error).message)
    } finally {
      wait(false)
    }
  }
  return (
    <details onToggle={(event) => show(event.currentTarget.open)}>
      <summary>
        PMID {conflict.pmid} {conflict.decisions && ' · Different decisions'}
        {conflict.texts && ' · Different titles or excerpts'}
        {current && ' · ' + actions[current.action]}
      </summary>
      {opened && (
        <>
          <Compare rounds={rounds} conflict={conflict} />
          {current && (
            <div role="status">
              <History notes={[current]} />
            </div>
          )}
          {notes.length > 1 && (
            <details>
              <summary>Earlier reviews · {notes.length - 1}</summary>
              <History notes={notes.slice(1)} />
            </details>
          )}
          {editing ? (
            <div className="conflict-form">
              <label>
                Follow-up for all {conflict.copies.length} copies
                <select value={action} disabled={busy} onChange={(e) => choose(e.target.value)}>
                  <option value="">Choose an action</option>
                  {Object.entries(actions).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Reason for this decision
                <textarea
                  rows={3}
                  maxLength={500}
                  value={rationale}
                  disabled={busy}
                  onChange={(e) => explain(e.target.value)}
                  placeholder="Explain which criteria or differences matter for this review."
                />
              </label>
              <p>
                Your name and reason are visible to project reviewers. Saving records the follow-up
                only. It does not start a search, repeat screening or change eligibility.
              </p>
              {error && <p role="alert">{error}</p>}
              <div className="sample-head">
                <button
                  type="button"
                  className="primary"
                  disabled={busy || !action || !rationale.trim()}
                  onClick={save}
                >
                  {busy ? 'Saving…' : 'Save conflict review'}
                </button>
                <button type="button" className="link" disabled={busy} onClick={reset}>
                  Cancel
                </button>
              </div>
            </div>
          ) : (
            <button type="button" className="subtle" onClick={() => edit(true)}>
              {current ? 'Revise conflict review' : 'Record follow-up'}
            </button>
          )}
        </>
      )}
    </details>
  )
}

export function ConflictReviews({
  path,
  rounds,
  conflicts,
}: Omit<Props, 'conflict'> & { conflicts: ScreeningConflict[] }) {
  return (
    <section className="screen-conflicts" aria-label="Cross-screening review">
      <strong>Held out of this synthesis · {conflicts.length}</strong>
      <p>
        Compare the questions, eligibility criteria and saved text. These papers stay out of this
        combination even after you record a follow-up.
      </p>
      {conflicts.map((conflict) => (
        <ConflictReview
          key={conflict.fingerprint}
          path={path}
          rounds={rounds}
          conflict={conflict}
        />
      ))}
    </section>
  )
}
