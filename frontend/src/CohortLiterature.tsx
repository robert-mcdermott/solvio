import { useEffect, useRef, useState } from 'react'
import { download } from './api'
import { BookOpen } from 'lucide-react'
import { fmt, interval, type MeanComparison } from './measurementComparison'

export type LiteratureAction = {
  destination: string
  request?: { topic: string }
  service: string
  disabled: boolean
  submit: (
    question: string,
    reference: number,
    terms: string[],
    synthetic: boolean,
  ) => Promise<boolean>
}

type Passage = { record: number; passage: number; quote: string }
type Assessed = Passage & {
  finding?: string
  comparison?: string
  verdict?: 'support' | 'conflict' | 'unclear'
  reason?: string
  flags?: string[]
  contrasts?: (Passage & {
    signal: string
    reason: string
    proposed: boolean
  })[]
}

export type CohortEvidence = {
  discussionVersion?: number
  discussion?: { markdown: string; replay: string }
  turn: string
  digest: string
  data: {
    endpoint: string
    unit: string
    method: string
    windowDays?: number
    synthetic: boolean
    reference: number
    cohorts: {
      group: number
      included: number
      excluded: number
      mean: number
      interval95: [number, number] | null
      difference: number
    }[]
  }
  passages?: Assessed[]
}

export function CohortLiterature({
  review,
  reference,
  action,
}: {
  review: MeanComparison
  reference: number
  action: LiteratureAction
}) {
  const { rows } = review
  const [topic, setTopic] = useState('')
  const panel = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    if (!action.request || !panel.current) return
    if (action.request.topic) setTopic(action.request.topic)
    panel.current.open = true
    panel.current.scrollIntoView({ block: 'center' })
    panel.current.querySelector('input')?.focus({ preventScroll: true })
  }, [action.request])
  const [question, setQuestion] = useState(
    'How do the cohort estimates compare with published findings? Check follow-up timing, missing observations and differences in study design.',
  )
  const [synthetic, setSynthetic] = useState(
    rows.some((row) => /synthetic|example|demo/i.test(row.spec.title)),
  )
  const terms = topic.split(',').map((term) => term.trim())
  const valid =
    terms.length <= 3 &&
    new Set(terms).size === terms.length &&
    terms.every(
      (term) => /^[\p{L}\p{N}_ +\-]{1,55}$/u.test(term) && !/\b(AND|OR|NOT)\b/i.test(term),
    )
  const spec = rows[reference].spec
  return (
    <details className="cohort-literature" ref={panel}>
      <summary>
        <BookOpen size={16} /> Interpret with PubMed
      </summary>
      <form
        onSubmit={async (event) => {
          event.preventDefault()
          if (action.disabled || !valid || !question.trim()) return
          if ((await action.submit(question.trim(), reference, terms, synthetic)) && panel.current)
            panel.current.open = false
        }}
      >
        <p>
          Solvio will draft a discussion, check citations and look for contrary findings in the
          retrieved abstracts. You can download the draft and replay it offline.
        </p>
        <label>
          Public search terms
          <input
            value={topic}
            placeholder="e.g. walking distance, rehabilitation"
            maxLength={169}
            onChange={(event) => setTopic(event.target.value)}
            required
          />
        </label>
        <small>
          Use up to three phrases separated by commas. Only these terms go to PubMed via{' '}
          {action.service} after you review the query.
        </small>
        {topic && !valid && (
          <small role="alert">
            Use distinct phrases of 1–55 letters, digits, spaces, underscores, plus or minus signs.
            Omit AND, OR and NOT.
          </small>
        )}
        <label>
          Question for the model
          <textarea
            value={question}
            maxLength={600}
            rows={3}
            required
            onChange={(event) => setQuestion(event.target.value)}
          />
        </label>
        <label className="example-check">
          <input
            type="checkbox"
            checked={synthetic}
            onChange={(e) => setSynthetic(e.target.checked)}
          />
          These cohorts use synthetic data
        </label>
        <p>
          <strong>
            {spec.column} · {spec.unit}
          </strong>{' '}
          · Reference is group {reference + 1}
        </p>
        {rows.map((row, i) => (
          <div key={row.run}>
            Group {i + 1} · {row.label} · mean {fmt(row.estimate)} · {row.spec.included} included,{' '}
            {row.spec.excluded} missing
          </div>
        ))}
        <small>
          After approval, {action.destination} receives your question, the endpoint and units,
          method, visit window when available, numbered group summaries, intervals, differences and
          retrieved abstract passages. A second call to the same model checks proposed claims
          against those passages and aggregates. Solvio omits cohort names, individual rows and chat
          history. Keep those details out of your question and search terms. Use public,
          non-sensitive information only.
        </small>
        <button
          className="primary"
          type="submit"
          disabled={action.disabled || !valid || !question.trim()}
        >
          Review PubMed query
        </button>
      </form>
    </details>
  )
}

export function CohortSource({
  evidence,
  jump,
  inspect,
}: {
  evidence: CohortEvidence
  jump: (id: string) => void
  inspect: (i: number) => void
}) {
  const { data, passages } = evidence
  return (
    <section className="cohort-origin">
      <button className="link" onClick={() => jump(evidence.turn)}>
        ↗ Verified cohort comparison
      </button>
      <p>
        {data.synthetic && 'Synthetic example · '}
        {data.endpoint} ({data.unit}) · Reference group {data.reference}
      </p>
      <details>
        <summary>Aggregates for interpretation</summary>
        <p>
          {data.method}
          {data.windowDays !== undefined && ' · ±' + data.windowDays + ' days'}
        </p>
        {data.cohorts.map((row) => (
          <p key={row.group}>
            Group {row.group} · {row.included} included, {row.excluded} missing · mean{' '}
            {fmt(row.mean)} · 95% interval {interval(row)}
            {row.group !== data.reference && ' · difference ' + fmt(row.difference)}
          </p>
        ))}
      </details>
      {!evidence.discussion && !!passages?.length && (
        <PassageChecks passages={passages} inspect={inspect} />
      )}
    </section>
  )
}

function PassageChecks({
  passages,
  inspect,
}: {
  passages: Assessed[]
  inspect: (i: number) => void
}) {
  const assessed = passages.some((p) => p.verdict)
  const supported = passages.filter((p) => p.verdict === 'support').length
  const conflicts = passages.some(
    (p) => p.verdict === 'conflict' || p.contrasts?.some((c) => c.signal === 'opposite'),
  )
  function quote(p: Passage) {
    return (
      <>
        <button className="link" onClick={() => inspect(p.record - 1)}>
          PubMed {p.record} · passage {p.passage}
        </button>
        <p>{p.quote}</p>
      </>
    )
  }
  return (
    <details>
      <summary>
        {assessed
          ? 'Citation checks · ' +
            supported +
            ' of ' +
            passages.length +
            ' supported' +
            (conflicts ? ' · Possible conflict' : '')
          : 'Check selected passages · ' + passages.length}
      </summary>
      <p>
        Check these model judgments against the full studies. A matching sentence alone cannot
        verify a scientific conclusion.
      </p>
      {passages.map((p) => (
        <blockquote key={p.record}>
          {p.verdict && (
            <>
              <strong>
                {
                  {
                    support: 'Support suggested',
                    conflict: 'Source may contradict claim',
                    unclear: 'Unclear',
                  }[p.verdict]
                }
                {p.verdict !== 'support' && ' · Withheld'}
              </strong>
              <p>Proposed finding · {p.finding}</p>
              <p>Comparison · {p.comparison}</p>
            </>
          )}
          {quote(p)}
          <p>{p.reason}</p>
          {p.flags?.map((flag) => (
            <p key={flag}>{flag}</p>
          ))}
          {p.contrasts?.map((other) => (
            <div className="cohort-contrast" key={other.record + '-' + other.passage}>
              <strong>
                {other.signal === 'opposite' ? 'Possible conflict' : 'Check comparability'} ·{' '}
                {other.proposed ? 'AI selection' : 'Wording check'}
              </strong>
              <p>{other.reason}</p>
              {quote(other)}
            </div>
          ))}
        </blockquote>
      ))}
    </details>
  )
}

export function Discussion({
  evidence,
  inspect,
}: {
  evidence: CohortEvidence
  inspect: (i: number) => void
}) {
  const report = evidence.discussion
  if (!report) return null
  return (
    <section className="cohort-origin" aria-label="Discussion review">
      {!!evidence.passages?.length && (
        <PassageChecks passages={evidence.passages} inspect={inspect} />
      )}
      <div className="discussion-actions">
        <button
          className="link"
          onClick={() => download('solvio-discussion.md', report.markdown, 'text/markdown')}
        >
          Save discussion
        </button>
        <button
          className="link"
          onClick={() => download('solvio-discussion.json', report.replay, 'application/json')}
        >
          Save replay JSON
        </button>
      </div>
      <small>
        Replay includes your question, group summaries, retrieved excerpts and model proposals,
        including withheld claims. Keep the file private.
      </small>
    </section>
  )
}
