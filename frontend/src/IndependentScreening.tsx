import { useEffect, useState } from 'react'
import { ClipboardCheck } from 'lucide-react'
import { screeningCsv, type Votes } from './screeningDecisions'
import { api, download, type Accepted } from './api'
import type { SearchRoute } from './LibrarySearch'
import { providerNames } from './ResearchOptions'
import { decisionLabelForPaper } from './reviewTable'
import { publicationUrl } from './publicationInventoryData'

type Round = {
  id: string
  question: string
  created: string
  submitted: string | null
  pending: number
  mine: boolean
}
type Results = Votes & {
  version?: string
  agreement: {
    agreed: number
    decided: number
    bothIn: number
    bothOut: number
    firstOnly: number
    secondOnly: number
    deferred: number
    differentReasons: number
    kappa: number | null
  }
}
type Detail = Round & {
  options: string[]
  papers: { pmid: string; title: string; excerpt: string }[]
} & (Results | { first?: never })

const endpoint = (project: string) => 'projects/' + project + '/screenings'

export function ShareScreening({ project, run }: { project: string; run: string }) {
  const [state, setState] = useState<'idle' | 'sending' | 'sent'>('idle')
  const [error, setError] = useState('')
  async function share() {
    setError('')
    setState('sending')
    try {
      await api(endpoint(project), 'POST', { run })
      setState('sent')
    } catch (e) {
      setError((e as Error).message)
      setState('idle')
    }
  }
  return (
    <details className="screen-share">
      <summary>Request independent review</summary>
      <p>
        Share a lasting copy of this question, eligible papers and excerpts with the lab owner and
        editors who have project access. After another person submits, both names, decisions and
        whether AI suggestions were shown become visible. Your private notes, chat and AI passages
        stay private. Deleting the chat leaves this copy in the project.
      </p>
      {state === 'sent' ? (
        <strong role="status">Shared. Open Screening in the project to follow the review.</strong>
      ) : (
        <button className="subtle" disabled={state === 'sending'} onClick={share}>
          Share with project reviewers
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

function Agreement({ result }: { result: Results }) {
  const { agreement: a, first, second } = result
  return (
    <>
      <div className="agreement-summary">
        <div>
          <strong>{a.decided ? ((100 * a.agreed) / a.decided).toFixed(1) + '%' : '—'}</strong>
          Agreement · {a.agreed} of {a.decided}
        </div>
        <div>
          <strong>{a.kappa === null ? '—' : a.kappa.toFixed(2)}</strong>Cohen’s κ
        </div>
        <div>
          <strong>{a.firstOnly + a.secondOnly}</strong>Disagreements
        </div>
        <div>
          <strong>{a.deferred}</strong>Deferred
        </div>
      </div>
      <p>
        Both included {a.bothIn} · Both excluded {a.bothOut} · Only {first.name} included{' '}
        {a.firstOnly} · Only {second.name} included {a.secondOnly}. Exclusion reasons differed on{' '}
        {a.differentReasons} {a.differentReasons === 1 ? 'paper' : 'papers'}.
      </p>
      <p>
        Agreement covers inclusion versus exclusion where both decided. A dash means the statistic
        is undefined. Small samples and uneven decisions can make κ unstable.{' '}
        {first.assisted
          ? 'Solvio provided AI suggestions to the first reviewer.'
          : 'No AI suggestions were shown in this screening.'}{' '}
        These statistics always reflect the original votes. Final decisions leave private chat
        decisions unchanged.
      </p>
    </>
  )
}

type SynthesisOptions = {
  route?: SearchRoute
  policy?: string
  start: (run: Accepted) => void
}

function ScreeningSynthesis({
  item,
  options,
}: {
  item: Detail & Results
  options: SynthesisOptions
}) {
  const { route, policy, start } = options
  const included = item.papers.filter((p) => item.final?.[p.pmid] === 'Include')
  const [selected, select] = useState<string[]>(() =>
    included.length <= 5 ? included.map((p) => p.pmid) : [],
  )
  const [question, ask] = useState('')
  const [template, choose] = useState('general')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  if (!included.length) return <p>No papers were included in this screening.</p>
  if (!route || !policy)
    return (
      <p>To synthesize these excerpts, select a model and enable direct NCBI PubMed in this lab.</p>
    )
  const { project, model, reasoning } = route
  async function submit() {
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
          id: item.id,
          version: item.version,
          modelVersion: model.version,
          pmids: included.filter((p) => selected.includes(p.pmid)).map((p) => p.pmid),
        },
      })
      start(run)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }
  return (
    <details className="screen-synthesis">
      <summary>Synthesize final inclusions</summary>
      <p>
        Choose up to five papers for a new private investigation in this project. Expand each title
        to check the saved excerpt. Publication status will not be refreshed.
      </p>
      {included.map((p) => (
        <div key={p.pmid} className="screen-paper">
          <input
            aria-label={'Include PMID ' + p.pmid + ' in synthesis'}
            type="checkbox"
            disabled={busy || (!selected.includes(p.pmid) && selected.length >= 5)}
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
            </summary>
            <p>{p.excerpt}</p>
          </details>
        </div>
      ))}
      <div className="study-options">
        <strong>
          {selected.length} of {included.length} selected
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
          {providerNames[model.provider] || model.provider} / {model.model}
        </strong>{' '}
        · {model.cloud ? 'Cloud' : 'Local'} · {reasoning} reasoning. Up to three calls for
        extraction, synthesis and citation review. Votes, names and rationales stay out of model
        requests.
      </p>
      <p>The new chat keeps the selected excerpts even if the screening is removed.</p>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      <button
        className="primary"
        disabled={busy || !question.trim() || !selected.length}
        onClick={submit}
      >
        {busy ? 'Starting…' : 'Start private synthesis'}
      </button>
    </details>
  )
}

function Review({
  options,
  item,
  owner,
  request,
  busy,
}: {
  options: SynthesisOptions
  item: Detail
  owner: boolean
  request: (id: string, method: string, data?: unknown) => void
  busy: boolean
}) {
  const [choices, setChoices] = useState<Record<string, string>>({})
  const [confirm, setConfirm] = useState(false)
  const ready = item.papers.every((p) => !!choices[p.pmid])
  const voting = !('agreement' in item) && !item.mine
  const [reasons, setReasons] = useState<Record<string, string>>({})
  const [verified, setVerified] = useState(false)
  const resolving = 'agreement' in item && !item.final
  const complete = resolving && item.disputed.every((id) => choices[id] && reasons[id]?.trim())
  function exportFinal() {
    if (!('agreement' in item) || !item.final) return
    download('screening-' + item.id + '.csv', screeningCsv(item), 'text/csv')
  }
  return (
    <section className="review-sample screening" aria-label="Independent screening">
      <h3>{item.question}</h3>
      {'agreement' in item ? (
        <>
          <Agreement result={item} />
          {item.final ? (
            <div className="inventory-action">
              <strong>
                Final · {Object.values(item.final).filter((x) => x === 'Include').length} of{' '}
                {item.papers.length} included
              </strong>
              <span>
                {item.resolution
                  ? 'Resolved by ' +
                    item.resolution.name +
                    ' · ' +
                    new Date(item.resolution.created).toLocaleString()
                  : 'All decisions match'}
              </span>
              <button className="subtle" onClick={exportFinal}>
                Download decisions CSV
              </button>
            </div>
          ) : (
            <p>
              <strong>
                Resolve {item.disputed.length} {item.disputed.length === 1 ? 'paper' : 'papers'}
              </strong>{' '}
              · Discuss differences and deferrals with the reviewers. Record a final decision and
              rationale for each. Leaving discards your draft.
            </p>
          )}
        </>
      ) : (
        <p>
          {item.mine
            ? 'Waiting for a different project editor or the lab owner.'
            : 'Check each abstract excerpt independently. Submitting reveals both decisions to project reviewers and cannot be undone. Leaving discards your draft.'}
        </p>
      )}
      {'agreement' in item && item.final && <ScreeningSynthesis item={item} options={options} />}
      {item.papers.map((p) => {
        const a = 'agreement' in item ? item.first.choices[p.pmid] : ''
        const b = 'second' in item ? item.second.choices[p.pmid] : ''
        return (
          <div key={p.pmid} className="screen-row">
            <details>
              <summary>{p.title}</summary>
              <p>{p.excerpt}</p>
              <a className="link" href={publicationUrl(p.pmid)} target="_blank" rel="noreferrer">
                PMID {p.pmid}
              </a>
            </details>
            {'agreement' in item ? (
              <div>
                <strong>
                  {[a, b].includes('Defer')
                    ? 'Deferred'
                    : (a === 'Include') !== (b === 'Include')
                      ? 'Disagree'
                      : a !== b
                        ? 'Different reasons'
                        : 'Agree'}
                </strong>
                <div>
                  {item.first.name} · {decisionLabelForPaper(a)}
                </div>
                <div>
                  {item.second.name} · {decisionLabelForPaper(b)}
                </div>
                {item.final ? (
                  <>
                    <strong>Final · {decisionLabelForPaper(item.final[p.pmid])}</strong>
                    {item.resolution?.decisions[p.pmid] && (
                      <div>{item.resolution.decisions[p.pmid].reason}</div>
                    )}
                  </>
                ) : (
                  item.disputed.includes(p.pmid) && (
                    <div className="resolve-choice">
                      <select
                        aria-label={'Final decision for PMID ' + p.pmid}
                        disabled={busy}
                        value={choices[p.pmid] || ''}
                        onChange={(e) => setChoices({ ...choices, [p.pmid]: e.target.value })}
                      >
                        <option value="">Final decision…</option>
                        <option>Include</option>
                        {item.options.map((s) => (
                          <option key={s} value={s}>
                            Exclude · {s}
                          </option>
                        ))}
                      </select>
                      <textarea
                        aria-label={'Rationale for PMID ' + p.pmid}
                        placeholder="Reason for final decision"
                        rows={2}
                        maxLength={500}
                        disabled={busy}
                        value={reasons[p.pmid] || ''}
                        onChange={(e) => setReasons({ ...reasons, [p.pmid]: e.target.value })}
                      />
                    </div>
                  )
                )}
              </div>
            ) : (
              !item.mine && (
                <select
                  aria-label={'Independent decision for PMID ' + p.pmid}
                  disabled={busy}
                  value={choices[p.pmid] || ''}
                  onChange={(e) => setChoices({ ...choices, [p.pmid]: e.target.value })}
                >
                  <option value="">Undecided</option>
                  <option>Include</option>
                  <option value="Defer">Defer</option>
                  {item.options.map((s) => (
                    <option key={s} value={s}>
                      Exclude · {s}
                    </option>
                  ))}
                </select>
              )
            )}
          </div>
        )
      })}
      <div className="inventory-action">
        {resolving && (
          <>
            <label>
              <input
                type="checkbox"
                disabled={busy}
                checked={verified}
                onChange={(e) => setVerified(e.target.checked)}
              />{' '}
              I’ve reviewed these decisions. Saving them is permanent.
            </label>
            <button
              className="primary"
              disabled={busy || !complete || !verified}
              onClick={() =>
                request(item.id, 'PATCH', {
                  decisions: Object.fromEntries(
                    item.disputed.map((id) => [id, { choice: choices[id], reason: reasons[id] }]),
                  ),
                })
              }
            >
              Save final decisions
            </button>
          </>
        )}
        {voting && (
          <button
            className="primary"
            disabled={!ready || busy}
            onClick={() => request(item.id, 'POST', { choices })}
          >
            Submit independent review
          </button>
        )}
        {owner &&
          (confirm ? (
            <>
              <span>Remove the shared copy, votes and any final decisions?</span>
              <button className="link" disabled={busy} onClick={() => setConfirm(false)}>
                Cancel
              </button>
              <button className="subtle" disabled={busy} onClick={() => request(item.id, 'DELETE')}>
                Confirm removal
              </button>
            </>
          ) : (
            <button className="link" disabled={busy} onClick={() => setConfirm(true)}>
              Remove shared copy
            </button>
          ))}
      </div>
    </section>
  )
}

export function IndependentScreening({
  project,
  owner,
  ...options
}: { project: string; owner: boolean } & SynthesisOptions) {
  const [items, setItems] = useState<Round[]>([])
  const [detail, setDetail] = useState<Detail>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [refresh, reload] = useState(0)
  const path = endpoint(project)
  useEffect(() => {
    let live = true
    setBusy(true)
    setError('')
    api<{ items: Round[] }>(path)
      .then((r) => {
        if (live) setItems(r.items)
      })
      .catch((e) => {
        if (live) setError(e.message)
      })
      .finally(() => {
        if (live) setBusy(false)
      })
    return () => {
      live = false
    }
  }, [path, refresh])
  async function request(id: string, method: string, data?: unknown) {
    setBusy(true)
    setError('')
    try {
      const item = await api<Detail>(path + '/' + id, method, data)
      if (method === 'DELETE') {
        setDetail(undefined)
        reload((n) => n + 1)
      } else setDetail(item)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <div className="inventory-action">
        <h3>Independent screening</h3>
        <button
          className="subtle"
          disabled={busy}
          onClick={() => {
            setDetail(undefined)
            reload((n) => n + 1)
          }}
        >
          {detail ? 'Back to screenings' : 'Refresh'}
        </button>
      </div>
      {error && (
        <p className="notice" role="alert">
          {error}
        </p>
      )}
      {detail ? (
        <Review
          options={options}
          key={detail.id}
          item={detail}
          owner={owner}
          request={request}
          busy={busy}
        />
      ) : (
        <>
          <p className="project-hint">
            In a project chat, open Study screening under a saved PubMed inventory review and choose
            Request independent review. A second editor can review the same excerpts here without
            seeing the first decisions.
          </p>
          {!items.length && !busy && !error && <p>No screenings shared yet.</p>}
          {items.map((item) => (
            <button
              className="project-chat"
              key={item.id}
              disabled={busy}
              onClick={() => request(item.id, 'GET')}
            >
              <ClipboardCheck size={17} />
              <span>{item.question}</span>
              <small>
                {new Date(item.created).toLocaleString()} ·{' '}
                {item.submitted
                  ? item.pending
                    ? 'Resolve ' + item.pending + ' · View agreement'
                    : 'Final decisions · View agreement'
                  : item.mine
                    ? 'Waiting for reviewer'
                    : 'Review independently'}
              </small>
            </button>
          ))}
        </>
      )}
    </>
  )
}
