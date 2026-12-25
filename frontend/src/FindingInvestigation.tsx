import { useState } from 'react'
import { BookOpenCheck } from 'lucide-react'
import { pathwayLimit } from './expressionIntent'
import { conceptError } from './followup'
import type { Turn } from './api'
import type { PathwaySummary } from './expressionPathways'
import type { Focus } from './chatFigures'

export type FindingAction = {
  refit?: () => void
  methods?: () => void
  planned?: boolean
  goal?: string
  anotherCohort?: () => void
  linked?: Turn
  jump: (id: string) => void
  databases: string[]
  service: string
  model: string
  submit: (
    index: number,
    question: string,
    terms: string[],
    review: boolean,
    limit: number,
    genomic: boolean,
    reference: boolean,
    curated: string[],
    mechanism: boolean,
    statistic: boolean,
    pathway: boolean,
    additional: number[],
  ) => Promise<boolean>
}

export function FindingInvestigation({
  action,
  point: selection,
  endpoint,
  statistics,
  pathways,
  variant,
  stored,
}: {
  stored?: boolean
  action: FindingAction
  point: Focus
  endpoint?: string
  statistics?: Focus[]
  pathways?: PathwaySummary
  variant: boolean
}) {
  const [coefficient, chooseCoefficient] = useState(() => {
    const goal = action.goal ?? ''
    if (
      !statistics ||
      !/\bspearman\b/i.test(goal) ||
      /\b(pearson|no|not|without|avoid|exclude|don't)\b/i.test(goal)
    )
      return 0
    return Math.max(
      0,
      statistics.findIndex((s) => s.label === 'Spearman ρ'),
    )
  })
  const eligible = (pathways?.rows ?? []).flatMap((item, i) => {
    const name = publicTopic(item.name)
    return item.q <= 0.05 && name && !/\b(?:pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(name)
      ? [i]
      : []
  })
  const proposed = eligible.slice(0, pathwayLimit(action.goal ?? ''))
  const [additional, add] = useState(proposed.slice(1))
  const [pathway, choosePathway] = useState(proposed.length > 1 ? proposed[0] : pathways ? 0 : -1)
  const row = pathways?.rows[pathway]
  const point = row
    ? {
        index: pathway,
        label: row.name,
        detail:
          row.overlap +
          ' of ' +
          row.size +
          ' matched members passed both cutoffs · BH adjusted p ' +
          +row.q.toPrecision(5) +
          ' · Pooled directions, exploratory only.',
      }
    : (statistics?.[coefficient] ?? selection)
  function publicTopic(name?: string) {
    const label = name?.split(' · ')[1] ?? ''
    return /^[\p{L}\p{N}_ +\-]{1,55}$/u.test(label) && !/\b(and|or|not)\b/i.test(label) ? label : ''
  }
  const id = variant && /^rs[1-9]\d{0,11}$/i.test(point.label) ? point.label : ''
  const [mechanism, compare] = useState(false)
  const [genomic, include] = useState(false)
  const [reference, check] = useState(false)
  const [curated, choose] = useState<string[]>([])
  const available = ['NCBI Gene', 'UniProt'].filter((name) => action.databases.includes(name))
  const [topic, setTopic] = useState(
    stored ? selection.label.replace(/_/g, ' ') : id || publicTopic(row?.name),
  )
  const [trait, setTrait] = useState(stored ? (endpoint?.replace(/_/g, ' ') ?? '') : '')
  const [context, setContext] = useState('')
  const [limit, budget] = useState(3)
  const [review, setReview] = useState(false)
  const terms = [topic.trim(), trait.trim()]
  const batch = additional.length > 0
  const selected = [pathway, ...additional]
  const issue =
    (batch &&
    additional.some((i) => conceptError([publicTopic(pathways?.rows[i].name), terms[1]], []))
      ? 'Enter a distinct condition or tissue for all selected pathways.'
      : '') ||
    (genomic && terms[0] !== id
      ? 'Keep the selected rsID as the fixed topic for a genomic report.'
      : '') ||
    conceptError(terms, []) ||
    (terms.some(
      (t, i) =>
        !/[a-z]/i.test(t) ||
        (/\b(?:pmid|doi|https?|www|nct\d*)\b|\d{6}/i.test(t) && !(i === 0 && t === id)),
    )
      ? 'Use public concepts. Only the selected rsID can contain a long number.'
      : '')
  return (
    <details className="finding-investigation" open={action.planned && !action.linked}>
      <summary>
        <BookOpenCheck size={16} />{' '}
        {endpoint
          ? 'Investigate this estimate in PubMed'
          : action.planned
            ? 'Compare with published evidence'
            : 'Investigate in PubMed'}
      </summary>
      {pathways && (
        <label>
          Expression finding
          <select
            value={pathway}
            onChange={(e) => {
              const next = Number(e.target.value)
              add([])
              choosePathway(next)
              setTopic(publicTopic(pathways.rows[next]?.name))
            }}
          >
            <option value={-1}>Selected gene · {selection.label}</option>
            {pathways.rows.map((item, i) => (
              <option key={item.name} value={i}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}
      {pathways && eligible.length >= 2 && (
        <div className="pathway-options">
          <button
            type="button"
            className="subtle"
            onClick={() => {
              if (batch) return add([])
              choosePathway(eligible[0])
              setTopic(publicTopic(pathways.rows[eligible[0]].name))
              add(eligible.slice(1, 3))
            }}
          >
            {batch ? 'Use selected pathway only' : 'Compare leading pathways'}
          </button>
          <p>Choose up to three saved overlaps with BH adjusted p ≤ 0.05 and a searchable name.</p>
          {eligible.includes(pathway) &&
            eligible
              .filter((i) => i !== pathway)
              .map((i) => (
                <label key={i}>
                  <input
                    type="checkbox"
                    checked={additional.includes(i)}
                    disabled={additional.length === 2 && !additional.includes(i)}
                    onChange={(e) => {
                      setTopic(publicTopic(row?.name))
                      add(e.target.checked ? [...additional, i] : additional.filter((n) => n !== i))
                    }}
                  />{' '}
                  {publicTopic(pathways.rows[i].name)}
                </label>
              ))}
        </div>
      )}
      {statistics && (
        <label>
          Statistic for comparison
          <select
            value={coefficient}
            onChange={(event) => chooseCoefficient(Number(event.target.value))}
          >
            {statistics.map((s, i) => (
              <option key={i} value={i}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
      )}
      <p>
        <b>
          {endpoint && endpoint + ' · '}
          {point.label}
        </b>{' '}
        · {point.detail}
      </p>
      <p>
        {batch ? (
          'Each pathway gets a separate PubMed search with the same condition or tissue. After approval, '
        ) : (
          <>
            {row
              ? 'Review the public pathway term and enter a condition or tissue. Both terms stay in every search.'
              : endpoint
                ? 'Enter the public exposure or population and outcome. Both stay fixed. Solvio can check methods and conflicting results within the limit and prepare a manuscript draft.'
                : statistics
                  ? 'Choose public terms for both variables. Solvio keeps both in every search.'
                  : 'Choose two public search terms.'}{' '}
            Solvio can follow leads in abstracts and look for conflicting evidence. After
            approval,{' '}
          </>
        )}
        {action.model}{' '}
        {stored
          ? 'receives your question, the aggregate estimate, interval, sample counts and diagnostic summary.'
          : 'can use your selections and the analysis title to interpret the papers.'}{' '}
        The table stays out of the search.
      </p>
      {id && (
        <>
          {action.databases.includes('Ensembl') && (
            <>
              <label>
                <input
                  type="checkbox"
                  checked={mechanism}
                  onChange={(e) => {
                    compare(e.target.checked)
                    if (e.target.checked) {
                      include(true)
                      check(true)
                      if (available.includes('UniProt') && !curated.includes('UniProt'))
                        choose([...curated, 'UniProt'])
                    } else {
                      include(false)
                      check(false)
                      choose([])
                    }
                  }}
                />{' '}
                Compare biological hypotheses
              </label>
              <p className="fine">
                Review GWAS Catalog associations through Ensembl and local tissue RNA profiles.{' '}
                {available.includes('UniProt')
                  ? 'Includes UniProt interactions unless you deselect UniProt below.'
                  : 'UniProt interactions are disabled here.'}{' '}
                Grades distinguish evidence for the trait from clues about a mechanism.
              </p>
            </>
          )}
          <label>
            <input
              type="checkbox"
              disabled={mechanism}
              checked={genomic}
              onChange={(e) => {
                include(e.target.checked)
                check(false)
                choose([])
              }}
            />{' '}
            Build a genomic evidence report
          </label>
          <p className="fine">
            Connect this position to installed GENCODE genes and Reactome pathways. The report
            includes this observation. At synthesis the model also receives overlapping symbols and
            up to eight pathway names. Searches stay focused on this rsID.
          </p>
          {genomic &&
            (action.databases.includes('Ensembl') ? (
              <>
                <label>
                  <input
                    type="checkbox"
                    disabled={mechanism}
                    checked={reference}
                    onChange={(e) => {
                      check(e.target.checked)
                      choose([])
                    }}
                  />{' '}
                  Check the position in Ensembl
                </label>
                <p className="fine">
                  Send only {id} to the service for this build. Solvio checks the position and
                  available allele labels before interpreting the overlap.
                </p>
                {reference && available.length > 0 && (
                  <>
                    <p>Investigate unresolved gene function</p>
                    {available.map((name) => (
                      <label key={name}>
                        <input
                          type="checkbox"
                          checked={curated.includes(name)}
                          onChange={(e) =>
                            choose(
                              e.target.checked
                                ? [...curated, name]
                                : curated.filter((v) => v !== name),
                            )
                          }
                        />{' '}
                        {name}
                      </label>
                    ))}
                    <p className="fine">
                      {mechanism
                        ? 'After a successful position check, search by symbol only when one eligible gene overlaps.'
                        : 'Search by symbol only after a successful position check when one gene overlaps and no retained abstract names the variant, gene and pathway together.'}{' '}
                      Database summaries stay out of model prompts.
                    </p>
                  </>
                )}
              </>
            ) : (
              <p>Ensembl reference checks are disabled in this workspace.</p>
            ))}
        </>
      )}
      <div className="finding-fields">
        <label>
          {stored ? 'Public exposure term' : 'Fixed topic'}
          <input
            readOnly={batch}
            value={topic}
            maxLength={55}
            placeholder="Gene, exposure or condition"
            onChange={(e) => setTopic(e.target.value)}
          />
        </label>
        <label>
          {batch
            ? 'Shared condition or tissue'
            : mechanism
              ? 'Initial search term · trait or phenotype'
              : stored
                ? 'Public outcome term'
                : 'Initial search term'}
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
        {batch ? (
          <strong>{selected.length} PubMed searches</strong>
        ) : (
          <label>
            Search limit{' '}
            <select value={limit} onChange={(e) => budget(+e.target.value)}>
              <option>2</option>
              <option>3</option>
            </select>
          </label>
        )}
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
            (batch
              ? 'Compare published findings on ' +
                selected.map((i) => publicTopic(pathways?.rows[i].name)).join(', ') +
                ' in ' +
                terms[1] +
                '. Address each pathway, conflicts and limitations.'
              : endpoint
                ? 'Which studies assess ' +
                  terms[0] +
                  ' and ' +
                  terms[1] +
                  '? Compare study populations, effects, timing, adjustment and conflicting findings with the selected estimate. Identify gaps.'
                : 'What published evidence supports or challenges the relationship between ' +
                  terms[0] +
                  ' and ' +
                  terms[1] +
                  '? Assess comparability with the selected result.') +
              (context.trim()
                ? ' Study context provided by the researcher — ' + context.trim()
                : ''),
            terms,
            review,
            batch ? selected.length : limit,
            genomic,
            reference,
            curated,
            mechanism,
            !!statistics,
            !!row,
            additional,
          )
        }
      >
        Review investigation
      </button>
    </details>
  )
}
