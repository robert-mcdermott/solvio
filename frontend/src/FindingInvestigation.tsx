import { useState } from 'react'
import { BookOpenCheck } from 'lucide-react'
import { conceptError } from './followup'
import type { Focus } from './chatFigures'

export type FindingAction = {
  service: string
  model: string
  submit: (
    index: number,
    question: string,
    terms: string[],
    review: boolean,
    limit: number,
  ) => Promise<boolean>
}

export function FindingInvestigation({
  action,
  point,
  variant,
}: {
  action: FindingAction
  point: Focus
  variant: boolean
}) {
  const id = variant && /^rs[1-9]\d{0,11}$/i.test(point.label) ? point.label : ''
  const [topic, setTopic] = useState(id)
  const [trait, setTrait] = useState('')
  const [context, setContext] = useState('')
  const [limit, budget] = useState(3)
  const [review, setReview] = useState(false)
  const terms = [topic.trim(), trait.trim()]
  const issue =
    conceptError(terms, []) ||
    (terms.some(
      (t, i) =>
        !/[a-z]/i.test(t) ||
        (/\b(?:pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(t) && !(i === 0 && t === id)),
    )
      ? 'Use public concepts. Only the selected rsID can contain a long number.'
      : '')
  return (
    <details className="finding-investigation">
      <summary>
        <BookOpenCheck size={16} /> Investigate in PubMed
      </summary>
      <p>
        <b>{point.label}</b> · {point.detail}
      </p>
      <p>
        Choose two public search terms. Solvio can follow leads in abstracts and look for
        conflicting evidence. After approval, {action.model} can use this selection and the analysis
        title to interpret the papers. The table stays out of the search.
      </p>
      <div className="finding-fields">
        <label>
          Fixed topic
          <input
            value={topic}
            maxLength={55}
            placeholder="Gene, exposure or condition"
            onChange={(e) => setTopic(e.target.value)}
          />
        </label>
        <label>
          Initial search term
          <input
            value={trait}
            maxLength={55}
            placeholder="Trait or outcome"
            onChange={(e) => setTrait(e.target.value)}
          />
        </label>
      </div>
      <label>
        Study context for the model (optional)
        <input
          value={context}
          maxLength={320}
          placeholder="Population, comparison, endpoint or timing"
          onChange={(e) => setContext(e.target.value)}
        />
      </label>
      <div className="study-actions">
        <label>
          Search limit{' '}
          <select value={limit} onChange={(e) => budget(+e.target.value)}>
            <option>2</option>
            <option>3</option>
          </select>
        </label>
        <label>
          <input type="checkbox" checked={review} onChange={(e) => setReview(e.target.checked)} />{' '}
          Review every follow-up
        </label>
      </div>
      <p>
        {terms.every(Boolean) && issue
          ? issue
          : 'Public data only · PubMed via ' +
            action.service +
            '. Review the query and automatic follow-up scope before anything is sent externally.'}
      </p>
      <button
        className="primary"
        type="button"
        disabled={!!issue}
        onClick={() =>
          void action.submit(
            point.index,
            'What published evidence supports or challenges the relationship between ' +
              terms[0] +
              ' and ' +
              terms[1] +
              '? Assess comparability with the selected result.' +
              (context.trim()
                ? ' Study context provided by the researcher — ' + context.trim()
                : ''),
            terms,
            review,
            limit,
          )
        }
      >
        Review investigation
      </button>
    </details>
  )
}
