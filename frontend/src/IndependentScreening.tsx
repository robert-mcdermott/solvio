import { useEffect, useState } from 'react'
import { ClipboardCheck } from 'lucide-react'
import { api } from './api'
import { decisionLabelForPaper } from './reviewTable'
import { publicationUrl } from './publicationInventoryData'

type Round = {
  id: string
  question: string
  created: string
  submitted: string | null
  mine: boolean
}
type Vote = { name: string; choices: Record<string, string>; assisted?: boolean }
type Results = {
  first: Vote
  second: Vote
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
  papers: { pmid: string; title: string; excerpt: string }[]
} & (Results | { options: string[] })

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
        Resolve differences together before starting a new synthesis. This comparison leaves chat
        decisions unchanged.
      </p>
    </>
  )
}

function Review({
  item,
  owner,
  request,
  busy,
}: {
  item: Detail
  owner: boolean
  request: (id: string, method: string, data?: unknown) => void
  busy: boolean
}) {
  const [choices, setChoices] = useState<Record<string, string>>({})
  const [confirm, setConfirm] = useState(false)
  const ready = item.papers.every((p) => !!choices[p.pmid])
  const voting = 'options' in item && !item.mine
  return (
    <section className="review-sample screening" aria-label="Independent screening">
      <h3>{item.question}</h3>
      {'agreement' in item ? (
        <Agreement result={item} />
      ) : (
        <p>
          {item.mine
            ? 'Waiting for a different project editor or the lab owner.'
            : 'Check each abstract excerpt independently. Submitting reveals both decisions to project reviewers and cannot be undone. Leaving discards your draft.'}
        </p>
      )}
      {item.papers.map((p) => {
        const a = 'first' in item ? item.first.choices[p.pmid] : ''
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
              <span>Remove the shared copy and both votes?</span>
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

export function IndependentScreening({ project, owner }: { project: string; owner: boolean }) {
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
        <Review key={detail.id} item={detail} owner={owner} request={request} busy={busy} />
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
                  ? 'View agreement'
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
