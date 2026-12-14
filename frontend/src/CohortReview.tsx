import { PopulationExplorer } from './PopulationExplorer'
import { screeningPopulation } from './population'
import { useState } from 'react'
import { api } from './api'
import { decisions, reviewPairs, type CohortData, type ReviewState } from './cohortReviews'
import { publicationUrl } from './publicationInventoryData'

export function CohortReview({
  path,
  ids,
  data,
  included,
  selected,
  editing,
  edit,
  update,
  busy,
  setBusy,
}: {
  path: string
  ids: string[]
  data: CohortData
  included: { pmid: string; title: string }[]
  selected: string[]
  editing: boolean
  edit: (flag: boolean) => void
  update: (value: ReviewState) => void
  busy: boolean
  setBusy: (value: boolean) => void
}) {
  const pairs = reviewPairs(data)
  const [key, choose] = useState('')
  const [decision, decide] = useState('')
  const [passages, pick] = useState<Record<string, number>>({})
  const [reason, explain] = useState('')
  const [error, report] = useState('')
  if (!pairs.length) return null
  const active = pairs.filter((p) => p.pmids.every((id) => selected.includes(id)))
  const current = pairs.find((p) => p.key === key) ?? active[0] ?? pairs[0]
  const latest = current.history[0]
  const reviewed = active.filter((p) => p.history.length).length
  const uncertain = active.filter((p) => p.history[0]?.decision === 'uncertain').length
  const ready = decision && reason.trim() && current.pmids.every((p) => passages[p])
  function reset() {
    edit(false)
    decide('')
    pick({})
    explain('')
    report('')
  }
  async function save() {
    setBusy(true)
    report('')
    try {
      const response = await api<ReviewState>(path + '/cohorts', 'POST', {
        ids,
        version: data.version,
        decision,
        passages,
        rationale: reason.trim(),
      })
      update(response)
      reset()
    } catch (e) {
      report((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <section className="cohort-review" aria-label="Participant overlap review">
      <strong>Possible participant overlap</strong>
      <p role="status">
        {active.length} flagged {active.length === 1 ? 'pair' : 'pairs'} in your selection ·{' '}
        {active.length - reviewed} unassessed · {uncertain} uncertain
      </p>
      <PopulationExplorer
        data={screeningPopulation(included, selected, data.overlaps, pairs)}
        current={current.key}
        choose={choose}
        disabled={busy || editing}
      />
      <label>
        Review a publication pair
        <select
          disabled={busy || editing}
          value={current.key}
          onChange={(e) => choose(e.target.value)}
        >
          {pairs.map((p) => (
            <option value={p.key} key={p.key}>
              PMIDs {p.pmids.join(' and ')} ·{' '}
              {p.history[0] ? decisions[p.history[0].decision] : 'Unassessed'}
              {p.pmids.every((id) => selected.includes(id)) ? '' : ' · Outside selection'}
            </option>
          ))}
        </select>
      </label>
      <p>
        <strong>{current.signals.join(' · ')}</strong>
      </p>
      <p>
        A shared mention can refer to another study. Check sites, recruitment dates and participant
        groups in the full reports. Each PMID stays separate.
      </p>
      {current.pmids.map((id) => (
        <details key={id} open={editing || undefined}>
          <summary>
            PMID {id} · {included.find((p) => p.pmid === id)?.title}
          </summary>
          <a className="link" href={publicationUrl(id)} target="_blank" rel="noreferrer">
            Open in PubMed
          </a>
          {data.cohortPassages[id].map((text, i) => (
            <label className="screen-paper" key={i}>
              {editing && (
                <input
                  type="radio"
                  name={'passage-' + id}
                  disabled={busy}
                  checked={passages[id] === i + 1}
                  onChange={() => pick({ ...passages, [id]: i + 1 })}
                />
              )}
              <span>
                <b>§{i + 1}</b> {text}
              </span>
            </label>
          ))}
        </details>
      ))}
      {current.history.map((r, i) => (
        <details key={r.revision} open={i === 0}>
          <summary>
            {decisions[r.decision]} · Revision {r.revision} · {r.reviewer}
          </summary>
          <small>
            {new Date(r.created).toLocaleString()} ·{' '}
            {current.pmids.map((id) => 'PMID ' + id + ' §' + r.passages[id]).join(' · ')}
          </small>
          <p>{r.rationale}</p>
        </details>
      ))}
      {latest?.revision > 5 && <small>Showing the latest five revisions.</small>}
      {editing ? (
        <>
          <p>
            Choose one supporting passage above for each paper. Use uncertain if the evidence is
            insufficient.
          </p>
          <label>
            Participant groups
            <select value={decision} disabled={busy} onChange={(e) => decide(e.target.value)}>
              <option value="">Choose an assessment</option>
              {Object.entries(decisions).map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Rationale
            <textarea
              rows={3}
              value={reason}
              onChange={(e) => explain(e.target.value)}
              disabled={busy}
              maxLength={500}
              placeholder="What evidence supports this judgment? Include full-text references where relevant."
            />
          </label>
          <p>
            Project reviewers can see your name and rationale. Revisions stay in this project even
            if a screening is removed. Saving makes no model call.
          </p>
          {error && <p role="alert">{error}</p>}
          <div className="sample-head">
            <button className="primary" disabled={!ready || busy} onClick={save}>
              {busy ? 'Saving…' : 'Save assessment'}
            </button>
            <button className="link" disabled={busy} onClick={reset}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <button
          className="subtle"
          disabled={busy}
          onClick={() => {
            choose(current.key)
            edit(true)
          }}
        >
          {latest ? 'Revise assessment' : 'Assess overlap'}
        </button>
      )}
      <p>
        For selected pairs with passages in the synthesis, Solvio sends the saved decision and
        record numbers to the model. Names and rationales stay in the project. Save or cancel any
        draft before starting.
      </p>
    </section>
  )
}
