import { useState } from 'react'
import { decisions } from './cohortReviews'
import { coordinate, populationView, type Population } from './population'
import './population.css'

type Pair = Population['pairs'][number]
const symbols = { shared: 'S', independent: 'I', uncertain: '?', pending: '○' }
const labels = { ...decisions, pending: 'Unassessed' }

export function PopulationExplorer({
  data,
  current,
  choose,
  disabled = false,
}: {
  data: Population
  current?: string
  choose?: (key: string) => void
  disabled?: boolean
}) {
  const [scope, setScope] = useState('all')
  const [lastCheck, setLastCheck] = useState('')
  if (!data.pairs.length) return null
  const { papers, pairs, cells, checks } = populationView(data, scope)
  const attention = pairs.filter((p) => p.revised || checks.has(p.key))
  const check =
    attention.find((p) => p.key === current) ??
    attention.find((p) => p.key === lastCheck) ??
    attention[0]
  const bridges = check && checks.get(check.key)
  const active = pairs.find((p) => p.key === current)
  const available = new Set(pairs.map((p) => p.decision ?? 'pending'))
  const selected = data.selection && new Set(data.selection)
  const link = (p: Pair) =>
    choose ? (
      <button
        type="button"
        disabled={disabled}
        aria-pressed={p.key === current}
        onClick={() => choose(p.key)}
      >
        {p.left} &amp; {p.right}
      </button>
    ) : (
      <b>
        {p.left} &amp; {p.right}
      </b>
    )
  function changeScope(value: string) {
    setScope(value)
    setLastCheck('')
    const visible = populationView(data, value).pairs
    if (visible.length && !visible.some((p) => p.key === current)) choose?.(visible[0].key)
  }
  return (
    <section className="population" aria-label="Study population explorer">
      <div className="pop-head">
        <strong>Study population explorer</strong>
        <span role={choose ? 'status' : undefined}>
          {papers.length} {papers.length === 1 ? 'paper' : 'papers'} · {pairs.length} flagged{' '}
          {pairs.length === 1 ? 'pair' : 'pairs'}
        </span>
      </div>
      {choose && (data.groups.length > 1 || selected) && (
        <label className="pop-scope">
          Show
          <select value={scope} disabled={disabled} onChange={(e) => changeScope(e.target.value)}>
            <option value="all">All flagged pairs</option>
            {selected && <option value="selection">Selected for synthesis</option>}
            {data.groups.map((g, i) => (
              <option value={i} key={i}>
                {g.signal} · {g.records.join(', ')}
              </option>
            ))}
          </select>
        </label>
      )}
      {(!choose || (!selected && data.groups.length === 1)) && data.groups.length > 0 && (
        <div className="pop-groups">
          {data.groups.map((g, i) => (
            <div key={i}>
              {g.signal} · Records {g.records.join(', ')}
            </div>
          ))}
        </div>
      )}
      {!pairs.length ? (
        <p>No flagged pairs in this selection. This cannot establish independence.</p>
      ) : (
        <>
          <div className="pop-scroll">
            <table aria-label="Direct overlap signals and reviewer assessments">
              <thead>
                <tr>
                  <th scope="col">Publication</th>
                  {papers.map((p) => (
                    <th key={p.number} scope="col" title={p.title}>
                      {p.number}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {papers.map((a, i) => (
                  <tr key={a.number}>
                    <th scope="row" title={a.identifier + ' · ' + a.title}>
                      <div>
                        <b>{a.number}</b>
                        <span>{a.title || a.identifier}</span>
                      </div>
                    </th>
                    {papers.map((b, j) => {
                      if (j >= i) return <td key={b.number} className={j === i ? 'pop-self' : ''} />
                      const pair = cells.get(coordinate(a.number, b.number))
                      if (!pair)
                        return (
                          <td key={b.number}>
                            <span className="pop-empty" title="No direct flag">
                              ·
                            </span>
                          </td>
                        )
                      const status = pair.decision ?? 'pending'
                      const recheck = checks.has(pair.key) || pair.revised
                      const text =
                        b.number +
                        ' and ' +
                        a.number +
                        ' · ' +
                        labels[status] +
                        (recheck ? ' · Recheck' : '')
                      return (
                        <td key={b.number}>
                          {choose ? (
                            <button
                              type="button"
                              className="pop-cell"
                              data-state={status}
                              data-check={recheck || undefined}
                              aria-pressed={pair.key === current}
                              disabled={disabled}
                              title={text + ' · ' + b.identifier + ' and ' + a.identifier}
                              aria-label={'Inspect pair ' + text}
                              onClick={() => {
                                if (recheck) setLastCheck(pair.key)
                                choose(pair.key)
                              }}
                            >
                              {symbols[status]}
                            </button>
                          ) : (
                            <span
                              className="pop-cell"
                              data-state={status}
                              data-check={recheck || undefined}
                              title={text}
                            >
                              {symbols[status]}
                            </span>
                          )}
                        </td>
                      )
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="pop-legend">
            {Object.entries(symbols).map(
              ([state, symbol]) =>
                available.has(state as keyof typeof symbols) && (
                  <span key={state}>
                    <b data-state={state}>{symbol}</b>
                    {labels[state as keyof typeof labels]}
                  </span>
                ),
            )}
            {!!attention.length && <span>! Recheck</span>}
            {pairs.length < (papers.length * (papers.length - 1)) / 2 && (
              <span>· No direct flag</span>
            )}
          </div>
          {choose && (
            <div className="pop-caption">
              {active ? (
                <strong>
                  Pair {active.left} &amp; {active.right} · {labels[active.decision ?? 'pending']}
                </strong>
              ) : (
                'The current pair is outside this view.'
              )}
              {selected &&
                active &&
                (!selected.has(active.left) || !selected.has(active.right)) &&
                ' · Outside selection'}
            </div>
          )}
          {check && (
            <div className="pop-review">
              <strong>
                Recheck assessments · {attention.length} {attention.length === 1 ? 'pair' : 'pairs'}
              </strong>
              {choose ? (
                <>
                  {bridges && (
                    <div>
                      Reviewers marked {link(check)} independent, but recorded shared participants
                      between each report and{' '}
                      {bridges.map((n, i) => (
                        <span key={n}>
                          {i ? ', ' : ''}paper {n} ({link(cells.get(coordinate(n, check.left))!)}{' '}
                          and {link(cells.get(coordinate(n, check.right))!)})
                        </span>
                      ))}
                      . Check for distinct subgroups.
                    </div>
                  )}
                  {check.revised && (
                    <div>
                      The last two assessments for {link(check)} changed between shared and
                      independent. Check the supporting passages.
                    </div>
                  )}
                  {attention.length > 1 && (
                    <button
                      type="button"
                      disabled={disabled}
                      onClick={() => {
                        const next = attention[(attention.indexOf(check) + 1) % attention.length]
                        setLastCheck(next.key)
                        choose(next.key)
                      }}
                    >
                      Next check · {attention.indexOf(check) + 1} of {attention.length}
                    </button>
                  )}
                </>
              ) : (
                <>
                  {attention.map((p) => (
                    <div key={p.key}>
                      Pair {link(p)} was judged independent. Both reports were judged to share
                      participants with{' '}
                      {checks
                        .get(p.key)
                        ?.map((n) => 'paper ' + n)
                        .join(', ')}
                      . Check for distinct subgroups.
                    </div>
                  ))}
                </>
              )}
            </div>
          )}
          <div className="pop-note">
            {choose && 'Select a marked cell to inspect the pair below. '}Numbers identify
            publications. Trial mentions alone cannot confirm overlap. Unflagged papers may still
            share participants.
          </div>
        </>
      )}
    </section>
  )
}
