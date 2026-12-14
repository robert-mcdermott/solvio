import type { ScreeningAudit } from './screeningTrace'
import { ScreeningFlow } from './ScreeningFlow'
import type { Breakdown, ScreeningCounts } from './screeningCounts'
import { CohortReview } from './CohortReview'
import type { CohortData, ReviewState } from './cohortReviews'
import { ScreeningCheck } from './ReferenceCheck'
import { useState } from 'react'
import { api, type Accepted } from './api'
import type { SearchRoute } from './LibrarySearch'
import { providerNames } from './ResearchOptions'

type Paper = { pmid: string; title: string; excerpt: string; rounds?: number[] }
type Listed = { id: string; question: string; created: string }
type Pool = CohortData & {
  flow?: Breakdown
  audit?: ScreeningAudit
  excludedPmids: string[]
  rounds: {
    id: string
    question: string
    finalized: string
    total: number
    included: number
    resolved: number
  }[]
  records: number
  unique: number
  excluded: number
  papers: Paper[]
  conflicts: {
    pmid: string
    decisions: boolean
    texts: boolean
    copies: { round: number; included: boolean; title: string; excerpt: string }[]
  }[]
}

function pooledCounts(pool: Pool): ScreeningCounts {
  return {
    total: pool.unique,
    records: pool.records,
    rounds: pool.rounds,
    resolved: pool.rounds.reduce((n, r) => n + r.resolved, 0),
    excluded: pool.excluded,
    conflicts: pool.conflicts.length,
    included: pool.papers.length,
    flow: pool.flow,
  }
}

export type SynthesisOptions = {
  route?: SearchRoute
  policy?: string
  start: (run: Accepted) => void
}

export function ScreeningSynthesis({
  included,
  counts,
  audit,
  pool,
  snapshot,
  path,
  id,
  ids,
  options,
}: {
  included: Paper[]
  audit?: ScreeningAudit
  counts: Omit<ScreeningCounts, 'included'>
  pool?: Pool
  snapshot: CohortData
  path: string
  options: SynthesisOptions
} & ({ id: string; ids?: never } | { ids: string[]; id?: never })) {
  const { route, policy, start } = options
  const [editing, edit] = useState(false)
  const [saved, update] = useState<ReviewState>()
  const data = { ...snapshot, ...saved }
  const limit = ids ? 15 : 5
  const [selected, select] = useState<string[]>(() =>
    included.length <= limit ? included.map((p) => p.pmid) : [],
  )
  const [question, ask] = useState('')
  const [template, choose] = useState('general')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const selection = included.filter((p) => selected.includes(p.pmid))
  const represented = new Set(selection.flatMap((p) => p.rounds ?? [])).size
  const ready = ids ? selected.length >= 2 && represented >= 2 : !!selected.length
  const diagram = (
    <ScreeningFlow
      trace={audit && { audit, selected }}
      input={{ ...counts, included: included.length }}
      selected={selection.length}
    />
  )
  if (!included.length)
    return (
      <>
        {diagram}
        <p>No papers are eligible for synthesis.</p>
      </>
    )
  async function submit() {
    if (!route || !policy) return
    const { project, model, reasoning } = route
    setBusy(true)
    setError('')
    try {
      const run = await api<Accepted>('chat', 'POST', {
        project,
        mode: 'investigation',
        studyReview: true,
        studyTemplate: template,
        question,
        route: model.id,
        reasoning,
        searchPolicy: policy,
        screeningReview: {
          id,
          ids,
          version: data.version,
          modelVersion: model.version,
          pmids: selection.map((p) => p.pmid),
        },
      })
      start(run)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <details className="screen-synthesis" open={!!ids}>
      <summary>{ids ? 'Select publications' : 'Synthesize final inclusions'}</summary>
      <p>
        Choose {ids ? '2–15 papers drawn from at least two screenings' : 'up to five papers'} for a
        new private investigation in this project. Expand each title to check the saved excerpt.
        Publication status will not be refreshed.
      </p>
      {diagram}
      {pool && <ScreeningCheck pool={pool} selected={selected} />}
      <CohortReview
        path={path}
        ids={ids ?? [id]}
        data={data}
        included={included}
        selected={selected}
        editing={editing}
        edit={edit}
        update={update}
        busy={busy}
        setBusy={setBusy}
      />
      {included.map((p) => (
        <div key={p.pmid} className="screen-paper">
          <input
            aria-label={'Include PMID ' + p.pmid + ' in synthesis'}
            type="checkbox"
            disabled={busy || (!selected.includes(p.pmid) && selected.length >= limit)}
            checked={selected.includes(p.pmid)}
            onChange={(e) =>
              select(
                e.target.checked ? [...selected, p.pmid] : selected.filter((uid) => uid !== p.pmid),
              )
            }
          />
          <details>
            <summary>
              {p.title} · PMID {p.pmid}
              {p.rounds && (
                <small>
                  {' '}
                  · {p.rounds.length > 1 ? 'Screenings' : 'Screening'} {p.rounds.join(', ')}
                </small>
              )}
            </summary>
            <p>{p.excerpt}</p>
          </details>
        </div>
      ))}
      {route && policy ? (
        <>
          <div className="study-options">
            <strong>
              {selected.length} of {included.length} selected
              {ids && ' · ' + represented + ' of ' + ids.length + ' screenings represented'}
            </strong>
            <label>
              Extract
              <select disabled={busy} value={template} onChange={(e) => choose(e.target.value)}>
                <option value="general">General study details</option>
                <option value="outcomes">Outcomes &amp; follow-up</option>
              </select>
            </label>
          </div>
          <label>
            Research question
            <textarea
              disabled={busy}
              rows={3}
              maxLength={6000}
              value={question}
              onChange={(e) => ask(e.target.value)}
              placeholder="Which studies used comparable fatigue scales and follow-up periods?"
            />
          </label>
          <p>
            Send the selected excerpts and question to{' '}
            <strong>
              {providerNames[route.model.provider] || route.model.provider} / {route.model.model}
            </strong>{' '}
            · {route.model.cloud ? 'Cloud' : 'Local'} · {route.reasoning} reasoning.{' '}
            {selected.length > 0 && (
              <>
                Up to {Math.ceil(selected.length / 5) + 2} calls for extraction, synthesis and
                citation review. Solvio checks up to eight claim–source pairs.{' '}
              </>
            )}{' '}
            Votes, names and rationales stay out of model requests.
          </p>
          <p>
            The new chat keeps the selected excerpts and any saved pair judgments even if a
            screening is removed.
          </p>
          {error && (
            <p className="notice" role="alert">
              {error}
            </p>
          )}
          <button
            className="primary"
            disabled={busy || editing || !question.trim() || !ready}
            onClick={submit}
          >
            {busy ? 'Starting…' : 'Start private synthesis'}
          </button>
        </>
      ) : (
        <p>
          To synthesize these excerpts, select a model and enable direct NCBI PubMed in this lab.
        </p>
      )}
    </details>
  )
}

export function CombineScreenings({
  rounds,
  path,
  options,
}: {
  rounds: Listed[]
  path: string
  options: SynthesisOptions
}) {
  const [active, show] = useState(false)
  const [selected, select] = useState<string[]>([])
  const [pool, setPool] = useState<Pool>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function preview() {
    setBusy(true)
    setError('')
    try {
      setPool(
        await api<Pool>(path + '/preview', 'POST', {
          ids: rounds.filter((r) => selected.includes(r.id)).map((r) => r.id),
        }),
      )
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  if (!active)
    return (
      <button className="subtle" onClick={() => show(true)}>
        Combine screenings
      </button>
    )
  return (
    <section className="screening review-sample" aria-label="Combine screenings">
      <div className="inventory-action">
        <h3>Combine screenings</h3>
        <button
          className="link"
          disabled={busy}
          onClick={() => {
            if (pool) setPool(undefined)
            else show(false)
          }}
        >
          {pool ? 'Change screenings' : 'Cancel'}
        </button>
      </div>
      {!pool ? (
        <>
          <p>
            Choose 2–10 finalized screenings in this project, including batches from different
            inventories. Check that their eligibility criteria are compatible. Previewing uses no
            model calls.
          </p>
          {rounds.map((r) => (
            <label className="screen-paper" key={r.id}>
              <input
                type="checkbox"
                disabled={busy || (!selected.includes(r.id) && selected.length >= 10)}
                checked={selected.includes(r.id)}
                onChange={(e) =>
                  select(
                    e.target.checked ? [...selected, r.id] : selected.filter((id) => id !== r.id),
                  )
                }
              />
              <span>
                {r.question}
                <br />
                <small>
                  {new Date(r.created).toLocaleString()} · {r.id.slice(0, 8)}
                </small>
              </span>
            </label>
          ))}
          {error && (
            <p className="notice" role="alert">
              {error}
            </p>
          )}
          <button className="primary" disabled={selected.length < 2 || busy} onClick={preview}>
            Preview coverage · {selected.length} selected
          </button>
        </>
      ) : (
        <>
          <div className="agreement-summary">
            <div>
              <strong>{pool.records}</strong>Screened entries
            </div>
            <div>
              <strong>{pool.unique}</strong>Unique PMIDs
            </div>
            <div>
              <strong>{pool.papers.length}</strong>Eligible
            </div>
            <div>
              <strong>{pool.conflicts.length}</strong>Held out
            </div>
          </div>
          <p>
            {pool.records - pool.unique} repeated entries · {pool.excluded} unique PMIDs excluded by
            all screenings that considered them. Publications can describe overlapping cohorts.
          </p>
          <ol>
            {pool.rounds.map((r) => (
              <li key={r.id}>
                {r.question}{' '}
                <small>
                  · {r.included} of {r.total} included · {r.id.slice(0, 8)}
                </small>
              </li>
            ))}
          </ol>
          {pool.conflicts.length > 0 && (
            <div className="notice">
              <strong>Held out of this synthesis</strong>
              <p>
                Inspect the differences below. These papers cannot be selected in this combination.
              </p>
              {pool.conflicts.map((c) => (
                <details key={c.pmid}>
                  <summary>
                    PMID {c.pmid}
                    {c.decisions ? ' · Different decisions' : ''}
                    {c.texts ? ' · Different titles or excerpts' : ''}
                  </summary>
                  {c.copies.map((row) => (
                    <div key={row.round}>
                      <strong>
                        Screening {row.round} · {row.included ? 'Included' : 'Excluded'}
                      </strong>
                      <p>{row.title}</p>
                      <p>{row.excerpt}</p>
                    </div>
                  ))}
                </details>
              ))}
            </div>
          )}
          {pool.papers.length < 2 ? (
            <>
              <ScreeningFlow
                trace={pool.audit && { audit: pool.audit, selected: [] }}
                input={pooledCounts(pool)}
                selected={0}
              />
              <ScreeningCheck pool={pool} selected={[]} />
              <p>
                At least two eligible papers are needed. Change the screenings or open a single
                screening below.
              </p>
            </>
          ) : (
            <ScreeningSynthesis
              counts={pooledCounts(pool)}
              audit={pool.audit}
              included={pool.papers}
              snapshot={pool}
              path={path}
              pool={pool}
              ids={pool.rounds.map((r) => r.id)}
              options={options}
            />
          )}
        </>
      )}
    </section>
  )
}
