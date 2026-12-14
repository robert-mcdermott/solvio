import { useState, type ReactNode } from 'react'
import { Download } from 'lucide-react'
import { screenLabel, type Turn } from './api'
import { useEvidenceDownload } from './useEvidenceDownload'
import {
  inventoryFor,
  parseReferences,
  referenceCoverage,
  referenceCsv,
  screeningCoverage,
  type Inventory,
  type ScreeningSet,
} from './referenceCoverage'
import './referenceCheck.css'

function ReferenceList({
  children,
  disabled,
}: {
  children: (ids: string[]) => ReactNode
  disabled?: boolean
}) {
  const [text, setText] = useState('')
  const { ids, duplicates, error } = parseReferences(text)
  return (
    <>
      <label>
        Reference PMIDs
        <textarea
          rows={2}
          autoComplete="off"
          spellCheck={false}
          disabled={disabled}
          placeholder="Paste up to 500 known relevant PMIDs, separated by spaces, commas or new lines"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
      </label>
      <small>
        Compared in this tab only. The list stays out of chat history and model requests.
      </small>
      {error && <p role="alert">{error}</p>}
      {!!duplicates && <p>Repeated entries ignored · {duplicates}</p>}
      {ids?.length ? children(ids) : null}
    </>
  )
}

export function ScreeningCheck({ pool, selected }: { pool: ScreeningSet; selected: string[] }) {
  return (
    <details className="reference-check">
      <summary>Check reference PMIDs against screenings</summary>
      <p>
        Trace known relevant papers through the chosen screenings. A paper outside these screenings
        may still be in a search inventory.
      </p>
      <ReferenceList>
        {(ids) => {
          const rows = screeningCoverage(ids, pool, selected)
          const screened = rows.filter((r) => r.status !== 'Outside screenings').length
          return (
            <>
              <p role="status">
                <strong>
                  {screened} of {ids.length} screened
                </strong>{' '}
                · {rows.filter((r) => r.status === 'Selected').length} selected for synthesis
              </p>
              <div className="reference-rows">
                {rows.map((r) => (
                  <div key={r.pmid}>
                    PMID {r.pmid} · {r.status}
                  </div>
                ))}
              </div>
            </>
          )
        }}
      </ReferenceList>
    </details>
  )
}

export function InventoryCheck({ turn, turns }: { turn: Turn; turns: Turn[] }) {
  const [loaded, load] = useState(false)
  if (turn.status !== 'complete' || turn.searches[0]?.bibliography?.countOnly) return null
  return (
    <details
      className="reference-check"
      onToggle={(e) => {
        if (e.currentTarget.open) load(true)
      }}
    >
      <summary>Check reference coverage</summary>
      {loaded && <InventorySelection turn={turn} turns={turns} />}
    </details>
  )
}

function InventorySelection({ turn, turns }: { turn: Turn; turns: Turn[] }) {
  const [selected, select] = useState<string[]>([])
  const { save, exporting, error } = useEvidenceDownload(turn)
  const base = inventoryFor(turn)
  if (!base) return <p>This check requires a complete inventory with reconciled PMID counts.</p>
  const others = turns
    .filter((t) => t.id !== turn.id && (t.project_origin ?? null) === (turn.project_origin ?? null))
    .map(inventoryFor)
    .filter((i): i is Inventory => !!i)
  const chosen = [base, ...others.filter((i) => selected.includes(i.turn.id))]
  return (
    <>
      <p>
        How many papers on a known relevant list did these searches find? Compare up to ten complete
        inventories from this chat. Display filters have no effect.
      </p>
      <div className="reference-rows">
        {[base, ...others].map(({ turn: t }) => {
          const search = t.searches[0]
          const screen = t.plan.bibliography?.screen
          const active = t.id === turn.id || selected.includes(t.id)
          const index = chosen.findIndex((i) => i.turn.id === t.id)
          return (
            <label className="reference-query" key={t.id}>
              <input
                type="checkbox"
                checked={active}
                disabled={exporting || t.id === turn.id || (!active && chosen.length >= 10)}
                onChange={(e) =>
                  select(
                    e.target.checked ? [...selected, t.id] : selected.filter((id) => id !== t.id),
                  )
                }
              />
              <span>
                {active && <b>Search {index + 1} · </b>}
                {search.query}
                <small>
                  {t.id === turn.id ? 'This inventory · ' : ''}
                  {search.time} · {search.count} matches {screen && ' · ' + screenLabel(screen)}
                </small>
              </span>
            </label>
          )
        })}
      </div>
      <ReferenceList disabled={exporting}>
        {(ids) => {
          const result = referenceCoverage(ids, chosen)
          return (
            <>
              <div className="reference-rate" role="status">
                <strong>
                  {result.hits} of {ids.length} found ·{' '}
                  {((100 * result.hits) / ids.length).toFixed(1)}%
                </strong>
                <span>
                  {result.retained} retained at least once · {result.missing.length} absent
                </span>
              </div>
              <small>
                Recall against this list only. A match includes records later excluded by metadata.
                Shared PMIDs count once.
              </small>
              {chosen.length > 1 &&
                chosen.map(({ turn: t }, i) => (
                  <div className="reference-bar" key={t.id}>
                    <span title={t.searches[0].query}>Search {i + 1}</span>
                    <span aria-hidden="true">
                      <i style={{ width: (result.counts[i].hits * 100) / ids.length + '%' }} />
                    </span>
                    <span>
                      {result.counts[i].hits} found · {result.counts[i].unique} only here
                    </span>
                  </div>
                ))}
              {!!result.missing.length && (
                <p className="reference-rows">Absent PMIDs · {result.missing.join(', ')}</p>
              )}
              <details>
                <summary>Inspect each PMID</summary>
                <div className="reference-rows">
                  {result.rows.map((r) => (
                    <div key={r.pmid}>
                      <b>
                        PMID {r.pmid} · {r.status}
                      </b>
                      {r.results.map((value, i) => (
                        <small key={i}>
                          Search {i + 1} · {value}
                        </small>
                      ))}
                    </div>
                  ))}
                </div>
              </details>
              <button
                className="subtle"
                disabled={exporting}
                onClick={() =>
                  save(
                    'solvio-reference-coverage.csv',
                    referenceCsv(ids, chosen),
                    'text/csv',
                    chosen.slice(1).map((i) => i.turn),
                  )
                }
              >
                <Download aria-hidden="true" size={15} />
                {exporting ? 'Checking access…' : 'Download coverage CSV'}
              </button>
              {error && <p role="alert">{error}</p>}
            </>
          )
        }}
      </ReferenceList>
    </>
  )
}
