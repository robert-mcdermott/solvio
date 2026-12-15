import { useState } from 'react'
import { BookOpen, ListChecks, Scale } from 'lucide-react'
import { api, type Turn } from './api'
import {
  forPair,
  passage,
  studyLabels,
  summary,
  timingPrompt,
  singleVisit,
  verdictLabels,
  type TrialEvidence,
  type TrialReview,
  type Verdict,
} from './trialComparison'
import './trial-comparison.css'

type Props = {
  data: TrialEvidence
  turn: Turn
  inspect: (index: number) => void
  saved: (review: TrialReview) => void
}

export function TrialComparison({ data, turn, inspect, saved }: Props) {
  const [selected, setSelected] = useState(0)
  const [endpoint, setEndpoint] = useState(1)
  const [editing, setEditing] = useState(false)
  const registry = turn.sources[data.registry - 1]
  const outcomes = registry.primaryOutcomes ?? []
  const paper = data.papers[selected]
  const publication = turn.sources[paper.number - 1]
  const current = forPair(data, paper.number, endpoint)[0]
  return (
    <section className="trial-compare" aria-label="Trial outcome comparison">
      <div className="trial-heading">
        <Scale size={18} />
        <strong>Registered and published outcomes</strong>
        <span>{current ? studyLabels[current.study] : 'Not reviewed'}</span>
      </div>
      {data.papers.length > 1 && (
        <label>
          Publication
          <select
            value={selected}
            disabled={editing}
            onChange={(e) => setSelected(Number(e.target.value))}
          >
            {data.papers.map((p, i) => (
              <option key={p.number} value={i}>
                [{p.number}] {turn.sources[p.number - 1].title}
              </option>
            ))}
          </select>
        </label>
      )}
      {outcomes.length > 1 && (
        <label>
          Registered primary outcome
          <select
            value={endpoint}
            disabled={editing}
            onChange={(e) => setEndpoint(Number(e.target.value))}
          >
            {outcomes.map((o, i) => (
              <option key={i} value={i + 1}>
                {i + 1}. {o.measure || 'Measure unavailable'}
              </option>
            ))}
          </select>
        </label>
      )}
      {(registry.primaryOutcomeCount ?? 0) > 4 && (
        <small>
          Showing the first 4 of {registry.primaryOutcomeCount} registered primary outcomes.
        </small>
      )}
      <div className="trial-columns">
        <button type="button" onClick={() => inspect(paper.number - 1)}>
          <span>
            <BookOpen size={14} /> Publication [{paper.number}] · {publication.key}
          </span>
          {publication.title}
        </button>
        <button type="button" onClick={() => inspect(data.registry - 1)}>
          <span>
            <ListChecks size={14} /> Registry [{data.registry}] · {registry.key}
          </span>
          {registry.title}
        </button>
      </div>
      {publication.publicationAlerts?.length ? (
        <div className="notice">
          Check the publication alert in record [{paper.number}] before relying on this comparison.
        </div>
      ) : null}
      <EvidencePair
        key={selected + '-' + endpoint + '-' + (current?.revision ?? 0)}
        data={data}
        turn={turn}
        paperIndex={selected}
        endpoint={endpoint}
        editing={editing}
        setEditing={setEditing}
        saved={saved}
      />
      <small>
        A shared ID alone cannot confirm a study match. Check population and intervention. The saved
        registry record may differ from the original protocol.
      </small>
    </section>
  )
}

function EvidencePair({
  data,
  turn,
  paperIndex,
  endpoint,
  editing,
  setEditing,
  saved,
}: Omit<Props, 'inspect'> & {
  paperIndex: number
  endpoint: number
  editing: boolean
  setEditing: (value: boolean) => void
}) {
  const paper = data.papers[paperIndex]
  const registry = turn.sources[data.registry - 1]
  const outcome = registry.primaryOutcomes?.[endpoint - 1]
  const [latest, ...prior] = forPair(data, paper.number, endpoint)
  const [primary, setPrimary] = useState(latest ? latest.primary : paper.primary)
  const [window, setWindow] = useState(latest ? latest.window : paper.window)
  const [study, setStudy] = useState<TrialReview['study']>(latest?.study ?? 'uncertain')
  const [measure, setMeasure] = useState<Verdict>(latest?.measure ?? 'unclear')
  const [timing, setTiming] = useState<Verdict>(latest?.timing ?? 'unclear')
  const [rationale, setRationale] = useState(latest?.rationale ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const prompt = timingPrompt(passage(paper, window), outcome?.timeFrame ?? '')
  async function submit() {
    if (saving || !rationale.trim()) return
    setSaving(true)
    setError('')
    try {
      const review = await api<TrialReview>('runs/' + turn.id + '/trial-review', 'POST', {
        version: data.version,
        revision: latest?.revision ?? 0,
        paper: paper.number,
        endpoint,
        study,
        primary,
        window,
        measure,
        timing,
        rationale,
      })
      saved(review)
      setEditing(false)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }
  function field(isTime: boolean) {
    const label = isTime ? 'Timing' : 'Outcome'
    const index = isTime ? window : primary
    const text = passage(paper, index)
    const visit = isTime && primary === window ? singleVisit(text) : null
    const registered = isTime ? outcome?.timeFrame : outcome?.measure
    const verdict = isTime ? timing : measure
    const setVerdict = isTime ? setTiming : setMeasure
    return (
      <div className="trial-field">
        <div className="trial-label">
          {label}
          {latest && !editing && (
            <strong className={verdict === 'different' ? 'different' : ''}>
              {verdictLabels[verdict]}
            </strong>
          )}
        </div>
        <div className="trial-columns">
          <div>
            <small>
              {latest || editing ? 'Publication' : 'Suggested passage'} {index && '· §' + index}
            </small>
            {visit ? (
              <mark>{visit.label}</mark>
            ) : (
              text || (
                <em>
                  {editing || latest ? 'No passage selected' : 'No single passage identified'}
                </em>
              )
            )}
            {editing && (
              <select
                aria-label={label + ' passage'}
                disabled={saving}
                value={index ?? ''}
                onChange={(e) => {
                  const n = Number(e.target.value) || null
                  if (isTime) setWindow(n)
                  else setPrimary(n)
                  setVerdict('unclear')
                }}
              >
                <option value="">No supporting passage</option>
                {paper.passages.map((p, i) => (
                  <option key={i} value={i + 1}>
                    §{i + 1} · {p.slice(0, 120)}
                    {p.length > 120 ? '…' : ''}
                  </option>
                ))}
              </select>
            )}
          </div>
          <div>
            <small>{isTime ? 'Registered time frame' : 'Registered primary outcome'}</small>
            {isTime && visit && registered ? (
              <mark>{registered}</mark>
            ) : (
              registered || <em>Unavailable in the saved fields</em>
            )}
          </div>
        </div>
        {editing && (
          <label>
            {label} assessment
            <select
              aria-label={label + ' assessment'}
              disabled={saving || !text || !registered || study !== 'same'}
              value={verdict}
              onChange={(e) => setVerdict(e.target.value as Verdict)}
            >
              {Object.entries(verdictLabels).map(([key, value]) => (
                <option value={key} key={key}>
                  {value}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
    )
  }
  return (
    <>
      {!outcome && (
        <details>
          <summary>Registry excerpt · Separate outcome fields unavailable</summary>
          {registry.excerpt}
        </details>
      )}
      {editing && (
        <label>
          Study match
          <select
            value={study}
            disabled={saving}
            onChange={(e) => {
              setStudy(e.target.value as TrialReview['study'])
              setMeasure('unclear')
              setTiming('unclear')
            }}
          >
            {Object.entries(studyLabels).map(([key, value]) => (
              <option key={key} value={key}>
                {value}
              </option>
            ))}
          </select>
        </label>
      )}
      {field(false)}
      {field(true)}
      {prompt && <div className="trial-prompt">{prompt}</div>}
      {editing ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void submit()
          }}
        >
          <small>
            To compare fields, choose Same study and select supporting passages. Leave missing or
            ambiguous evidence unclear.
          </small>
          <label>
            Private review note
            <textarea
              required
              maxLength={500}
              rows={3}
              disabled={saving}
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              placeholder="Explain the study match and any differences in definition or timing."
            />
          </label>
          <small>
            Chat exports include your assessments and passages. Notes stay private and are excluded
            from exports, shared chats and model calls.
          </small>
          {error && (
            <div role="alert" className="notice">
              {error}
            </div>
          )}
          <div className="trial-actions">
            <button
              type="button"
              disabled={saving}
              className="subtle"
              onClick={() => {
                setPrimary(latest ? latest.primary : paper.primary)
                setWindow(latest ? latest.window : paper.window)
                setStudy(latest?.study ?? 'uncertain')
                setMeasure(latest?.measure ?? 'unclear')
                setTiming(latest?.timing ?? 'unclear')
                setRationale(latest?.rationale ?? '')
                setError('')
                setEditing(false)
              }}
            >
              Cancel
            </button>
            <button type="submit" disabled={saving || !rationale.trim()} className="primary">
              {saving ? 'Saving…' : 'Save assessment'}
            </button>
          </div>
        </form>
      ) : (
        <>
          {latest && (
            <div className="trial-note">
              <small>
                Private assessment · Revision {latest.revision} ·{' '}
                {new Date(latest.created).toLocaleString()}
              </small>
              {latest.rationale}
            </div>
          )}
          {!!prior.length && (
            <details>
              <summary>Previous assessments · {prior.length}</summary>
              {prior.map((r) => (
                <div key={r.revision} className="trial-note">
                  <small>
                    Revision {r.revision} · {new Date(r.created).toLocaleString()} · {summary(r)}
                  </small>
                  <small>
                    Outcome {r.primary ? '§' + r.primary : 'unselected'} · Timing{' '}
                    {r.window ? '§' + r.window : 'unselected'}
                  </small>
                  {r.rationale}
                </div>
              ))}
            </details>
          )}
          <div className="trial-actions">
            <button className="subtle" type="button" onClick={() => setEditing(true)}>
              {latest ? 'Revise assessment' : 'Review study match'}
            </button>
          </div>
        </>
      )}
    </>
  )
}
