import { useMemo, useState } from 'react'
import { ArrowUpRight, ChartNoAxesCombined, MessagesSquare, Search, X } from 'lucide-react'
import type { Focus } from './chatFigures'
import type { SavedResult } from './chartRecall'
import { searchResults } from './resultSearch'
import { useReplayInput, type OpenRun } from './RunReplay'
import { reproduce, type Recalculated } from './chatReplay'
import { selectedValue, volcanoData } from './chatFigures'
import { expressionSummary } from './resultSummary'
import './result-list.css'

type Action = (result: SavedResult, point?: Focus) => void

function FindFeature({
  entry,
  query,
  number,
  localFile,
  open,
}: {
  entry: SavedResult
  query: string
  number: number
  localFile?: File
  open: OpenRun
}) {
  const { source } = entry
  const { fields, input, pending, wait, error, fail } = useReplayInput(source, localFile)
  const [match, setMatch] = useState<Extract<Recalculated, { kind: 'expression' }>>()
  async function find() {
    if (!input) return
    wait(true)
    fail('')
    try {
      const rebuilt = await reproduce(input.table, source)
      if (rebuilt.kind !== 'expression') throw Error('Choose an expression result.')
      const { report, filters } = rebuilt
      const hits = report.genes.filter((g) => g.name.toLowerCase() === query.toLowerCase())
      const gene = hits.length === 1 ? hits[0] : hits.find((g) => g.name === query)
      if (!gene)
        throw Error(
          hits.length
            ? 'Multiple IDs differ only by case. Check the exact spelling in All results CSV.'
            : 'No matching ID among the tested features. Check the ID and exclusions in All results CSV.',
        )
      setMatch({
        ...rebuilt,
        selected: report.genes.indexOf(gene),
        figure: volcanoData(report, filters, gene, rebuilt.figure?.pathways),
        snapshot: expressionSummary(report, filters, gene),
      })
    } catch (e) {
      fail((e as Error).message)
    } finally {
      wait(false)
    }
  }
  const point =
    match?.figure && selectedValue(match.snapshot.chart, match.figure, match.figure.initial)
  return (
    <details className="run-settings run-replay">
      <summary>
        Search full table · Result {number} · {source.chart.axis}
      </summary>
      {point && match && input ? (
        <>
          <p role="status">
            Verified against the saved calculation · <strong>{point.label}</strong> · {point.detail}
          </p>
          <button
            type="button"
            className="subtle"
            onClick={() => {
              const issue = open(input.file, { table: input.table, calculation: match })
              if (issue) fail(issue)
            }}
          >
            Show on full volcano plot
          </button>
        </>
      ) : (
        <>
          {fields}
          <button
            type="button"
            className="subtle"
            disabled={!input || pending}
            onClick={() => void find()}
          >
            Verify and find {query}
          </button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </details>
  )
}

export function ResultList({
  entries,
  initial,
  choices,
  switching,
  show,
  ask,
  replay,
  localInput,
  close,
}: {
  entries: SavedResult[]
  initial: string
  choices?: string[]
  switching: boolean
  show: Action
  ask?: Action
  replay?: (entry: SavedResult) => OpenRun
  localInput?: { hash: string; file: File }
  close: () => void
}) {
  const [query, setQuery] = useState(initial)
  const choosing = !!choices
  const lookup =
    choices && initial && query === initial
      ? entries.filter(({ turn }) => choices.includes(turn.id))
      : []
  const proteinLookup = lookup.length > 0 && lookup.every(({ kind }) => kind === 'proteomics')
  const volcanoLookup = lookup.length > 0 && lookup.every(({ kind }) => kind === 'volcano')
  const compact = lookup.some(
    ({ source }) => source.figure?.kind === 'volcano' && source.figure.overview,
  )
  const results = useMemo(
    () => searchResults(entries, query, choices, proteinLookup || volcanoLookup),
    [entries, query, choices, proteinLookup, volcanoLookup],
  )
  return (
    <section
      className="thread-results line-length"
      id="thread-results"
      aria-label="Results in this chat"
      onKeyDown={(e) => {
        if (e.key === 'Escape') {
          e.preventDefault()
          e.stopPropagation()
          close()
        }
      }}
    >
      <div className="results-search">
        <Search size={17} />
        <input
          autoFocus
          type="search"
          value={query}
          aria-label="Search saved results"
          placeholder="Find a chart, gene, study or group…"
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.nativeEvent.isComposing && results.length === 1) {
              e.preventDefault()
              show(results[0].entry, results[0].point)
            }
          }}
        />
        <small role="status">
          {results.length} of {choices?.length ?? entries.length}
        </small>
        <button type="button" className="icon" aria-label="Close results" onClick={close}>
          <X size={17} />
        </button>
      </div>
      <div className="results-items">
        {choosing && !!results.length && (
          <p>
            {switching
              ? 'Choose a chart to replace the current result in your draft.'
              : 'Choose which saved result to show.'}
          </p>
        )}
        {!results.length && proteinLookup && (
          <p role="status">
            No unique match for <strong>{query}</strong> in the saved protein labels. Check the
            exact ID and capitalization. Excluded rows and tests omitted from a saved plot cannot be
            checked here. Use the original results CSV to check all rows. This does not show that
            the protein was absent.
          </p>
        )}
        {!results.length && volcanoLookup && (
          <p role="status">
            No exact match for <strong>{query}</strong> among the selectable labels.{' '}
            {compact && 'Binned tests have no saved identifiers. '}
            Check the complete CSV or replay with the original table to search all tested features.
          </p>
        )}
        {!results.length &&
          volcanoLookup &&
          replay &&
          lookup
            .slice()
            .reverse()
            .map((entry) => {
              const { figure, run } = entry.source
              if (
                figure?.kind !== 'volcano' ||
                !figure.overview ||
                run?.settings.kind !== 'expression'
              )
                return null
              return (
                <FindFeature
                  key={entry.turn.id}
                  entry={entry}
                  number={entries.indexOf(entry) + 1}
                  query={query}
                  localFile={localInput?.hash === run.input ? localInput.file : undefined}
                  open={replay(entry)}
                />
              )
            })}
        {!results.length && !proteinLookup && !volcanoLookup && (
          <p>
            No matches in these saved results. A summary only includes the displayed values. Try a
            chart title or a shorter label.
          </p>
        )}
        {results.map(({ entry, number, parent, description, point, count }) => {
          const { turn, source } = entry
          return (
            <div className="result-item" key={turn.id}>
              <div className="result-info">
                <small>
                  Result {number}
                  {parent ? ' · Revision of ' + parent : ''}
                  {source.chart.synthetic ? ' · Synthetic' : ''}
                  {source.run ? ' · Replay available' : ''}
                </small>
                <strong>{source.chart.title}</strong>
                <span>{description}</span>
                <span>{source.chart.axis}</span>
                {point ? (
                  <p>
                    <b>{point.label}</b> · {point.detail}
                  </p>
                ) : (
                  count > 1 && <p>{count} matching labels · Refine your search to select one.</p>
                )}
              </div>
              <div className="result-actions">
                <button type="button" className="subtle" onClick={() => show(entry, point)}>
                  <ArrowUpRight size={15} />{' '}
                  {choosing && !source.figure ? 'Restore' : switching ? 'Show and select' : 'Show'}
                </button>
                {ask && (
                  <button type="button" className="subtle" onClick={() => ask(entry, point)}>
                    <MessagesSquare size={15} />{' '}
                    {point ? 'Ask about selection' : 'Ask about result'}
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </div>
      <small className="result-caption">
        {ask
          ? 'Show opens the original. Ask selects context for your next message. Nothing is sent yet.'
          : 'Showing saved results in this chat · No model call'}
      </small>
    </section>
  )
}

export function ResultsButton({
  count,
  open,
  toggle,
}: {
  count: number
  open: boolean
  toggle: () => void
}) {
  return (
    <button
      type="button"
      className="results-toggle"
      aria-label={'Results in this chat · ' + count}
      aria-expanded={open}
      aria-controls={open ? 'thread-results' : undefined}
      title="Results in this chat"
      onClick={toggle}
    >
      <ChartNoAxesCombined size={17} />
      <span>Results</span>
      <b>{count}</b>
    </button>
  )
}
