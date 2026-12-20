import { useMemo, useState } from 'react'
import type { Comparison } from './expressionComparison'
import {
  comparisonBrief,
  contextProblem,
  discussionTopics,
  type DiscussionAction,
} from './expressionDiscussion'

export function ExpressionInvestigation({
  data,
  action,
}: {
  data: Comparison
  action?: DiscussionAction
}) {
  const options = useMemo(() => discussionTopics(data), [data])
  const [context, edit] = useState('')
  const [skip, omit] = useState<string[]>([])
  const [sending, send] = useState(false)
  const [error, warn] = useState(false)
  if (data.design.synthetic)
    return <p>Synthetic comparison. Save observed data to investigate published evidence.</p>
  if (!action)
    return (
      <p>
        A comparison with publications requires an available PubMed connection and model in this
        chat.
      </p>
    )
  if (!options.length)
    return (
      <p>
        No searchable pathway with coverage in all cohorts showed enrichment or mixed signs among
        shared hits. No searches proposed.
      </p>
    )
  const topics = options.filter((o) => !skip.includes(o.name))
  const term = context.trim()
  const issue = contextProblem(topics, term)
  return (
    <section className="expression-investigation" aria-label="Investigate cohort differences">
      <strong>Investigate cohort differences</strong>
      <p>
        Solvio can check these findings against published studies and draft Results and Discussion
        in chat. Choose public topics for PubMed via {action.service}.
      </p>
      {options.map((o) => (
        <label key={o.name}>
          <input
            type="checkbox"
            disabled={sending}
            checked={!skip.includes(o.name)}
            onChange={(e) =>
              omit(e.target.checked ? skip.filter((t) => t !== o.name) : [...skip, o.name])
            }
          />
          {o.name} · {o.reason}
        </label>
      ))}
      <label>
        Public condition or tissue
        <input
          maxLength={55}
          placeholder="e.g. breast cancer"
          value={context}
          disabled={sending}
          onChange={(e) => edit(e.target.value)}
        />
      </label>
      <p>
        {data.cohorts
          .map((row, i) => 'C' + (i + 1) + ' = ' + row.label + ' · ' + row.input?.slice(0, 8))
          .join(' / ')}
      </p>
      <p>
        The plan saves aggregate counts and ties them to these analyses. After approval,{' '}
        {action.model} receives contrast labels, thresholds and aggregate findings. Only public
        terms go to PubMed. Original tables, gene lists and filenames stay out of this request.
      </p>
      {term && issue && <p role="alert">{issue}</p>}
      {error && (
        <p role="alert">
          The plan could not be opened. Check your workspace and selected results before retrying.
        </p>
      )}
      <button
        className="primary"
        type="button"
        disabled={!topics.length || !!issue || sending}
        onClick={async () => {
          send(true)
          warn(false)
          const sent = await action.submit(comparisonBrief(data, topics), [topics[0].name, term])
          warn(!sent)
          send(false)
        }}
      >
        Review cohort investigation
      </button>
    </section>
  )
}
